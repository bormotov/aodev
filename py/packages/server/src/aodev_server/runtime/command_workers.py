"""Detached system actions tied to durable, recoverable invocations."""

from __future__ import annotations

import asyncio
import fcntl
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from uuid import UUID, uuid4

from aodev_core.command_history import (
    CommandEvent,
    CommandInvocation,
    CommandInvocationStore,
    CommandResult,
)
from aodev_core.error_reporting import report_server_error, server_error_context
from aodev_core.protocols import Clock

_ACTIVE_OWNERS: set[str] = set()


class CommandWorkers:
    def __init__(self, store: CommandInvocationStore, clock: Clock, db_path: Path | None) -> None:
        self._store = store
        self._clock = clock
        self._db_path = db_path
        self._owner = uuid4().hex
        self._owner_fd: int | None = None
        self._admitting = asyncio.Lock()
        self._jobs: set[asyncio.Task[None]] = set()
        self._closed = False

    def _owner_path(self, owner: str) -> Path | None:
        if self._db_path is None:
            return None
        try:
            identity = UUID(owner).hex
        except ValueError:
            return None
        return self._db_path.with_name(f".{self._db_path.name}.commands-{identity}")

    def _hold_owner(self) -> None:
        if self._owner in _ACTIVE_OWNERS:
            return
        path = self._owner_path(self._owner)
        if path is not None:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                path.unlink(missing_ok=True)
                raise
            self._owner_fd = fd
        _ACTIVE_OWNERS.add(self._owner)

    def _owner_alive(self, owner: str) -> bool:
        if owner in _ACTIVE_OWNERS:
            return True
        path = self._owner_path(owner)
        if path is None:
            return False
        try:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        except FileNotFoundError:
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        finally:
            os.close(fd)
        path.unlink(missing_ok=True)
        return False

    async def recover(self) -> None:
        abandoned: dict[str, bool] = {}
        for invocation, owner in await self._store.running_command_invocations():
            if owner not in abandoned:
                abandoned[owner] = not await asyncio.to_thread(self._owner_alive, owner)
            if abandoned[owner]:
                await self._finish(
                    invocation,
                    owner,
                    CommandResult("server_restarted", "The server restarted during this command."),
                )
        self._closed = False

    async def submit(
        self,
        invocation: CommandInvocation,
        execute: Callable[[], Awaitable[CommandResult | CommandEvent]],
    ) -> None:
        # The request can disconnect between the durable commit and worker launch.
        admission = asyncio.create_task(self._admit(invocation, execute))
        try:
            await asyncio.shield(admission)
        except asyncio.CancelledError:
            await asyncio.gather(admission, return_exceptions=True)
            raise

    async def _admit(
        self,
        invocation: CommandInvocation,
        execute: Callable[[], Awaitable[CommandResult | CommandEvent]],
    ) -> None:
        async with self._admitting:
            if self._closed:
                raise RuntimeError("server is shutting down")
            await asyncio.to_thread(self._hold_owner)
            await self._store.begin_command_invocation(invocation, self._owner)
            job = asyncio.create_task(self._run(invocation, execute))
            self._jobs.add(job)
            job.add_done_callback(self._jobs.discard)

    async def _run(
        self,
        invocation: CommandInvocation,
        execute: Callable[[], Awaitable[CommandResult | CommandEvent]],
    ) -> None:
        with server_error_context(session_id=invocation.session_id):
            try:
                result = await execute()
                if isinstance(result, CommandEvent):
                    # The compaction result was committed with its boundary.
                    return
            except asyncio.CancelledError:
                result = CommandResult("failed", "The server stopped during this command.")
            except Exception as exc:
                report_server_error("runtime", "execute_session_command", error=exc)
                result = CommandResult("failed", "The command could not complete.")
            try:
                await self._finish(invocation, self._owner, result)
            except Exception as exc:
                report_server_error("runtime", "finish_session_command", error=exc)

    async def _finish(
        self, invocation: CommandInvocation, owner: str, result: CommandResult
    ) -> None:
        event = CommandEvent(
            invocation.id, invocation.session_id, invocation.name, invocation.created_at, result
        )
        await self._store.complete_command_invocation(
            event, owner, finished_at=self._clock.now().isoformat()
        )

    async def shutdown(self) -> None:
        async with self._admitting:
            self._closed = True
        jobs = tuple(self._jobs)
        for job in jobs:
            job.cancel()
        try:
            await asyncio.gather(*jobs, return_exceptions=True)
            if self._owner in _ACTIVE_OWNERS:
                for invocation, owner in await self._store.running_command_invocations():
                    if owner == self._owner:
                        await self._finish(
                            invocation,
                            owner,
                            CommandResult("failed", "The server stopped during this command."),
                        )
        finally:
            _ACTIVE_OWNERS.discard(self._owner)
            if self._owner_fd is not None:
                os.close(self._owner_fd)
                self._owner_fd = None
                path = self._owner_path(self._owner)
                if path is not None:
                    path.unlink(missing_ok=True)
