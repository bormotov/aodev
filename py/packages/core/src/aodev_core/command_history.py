"""Durable harness action outcomes, separate from the model transcript."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from aodev_core.change_plans import ChangePlanEvent
from aodev_core.domain import CommandSource, Page, Turn, UserMessage
from aodev_core.openspec import OpenSpecSessionEvent
from aodev_core.session_panel import BoardSessionEvent


@dataclass(frozen=True, slots=True)
class CommandResult:
    code: str
    detail: str
    data: Mapping[str, Any] = field(default_factory=dict)
    resource: str | None = None


@dataclass(frozen=True, slots=True)
class CommandEvent:
    id: str
    session_id: str
    name: str
    created_at: str
    result: CommandResult
    origin: Literal["system"] = field(default="system", init=False)


@dataclass(frozen=True, slots=True)
class CommandInvocation:
    id: str
    session_id: str
    name: str
    source: CommandSource
    created_at: str
    turn_id: str | None = None
    user_message_id: str | None = None
    status: Literal["running", "done", "failed"] | None = None
    result: CommandResult | None = None
    participant_id: str | None = None


@dataclass(frozen=True, slots=True)
class CommandSessionEvent:
    sequence: int
    type: Literal["command.invoked", "command.completed", "command.failed"]
    invocation: CommandInvocation


type SessionFeedEvent = (
    ChangePlanEvent | CommandSessionEvent | BoardSessionEvent | OpenSpecSessionEvent
)


@runtime_checkable
class TurnAdmissionStore(Protocol):
    async def admit_turn(
        self, turn: Turn, message: UserMessage, *, expected_count: int
    ) -> None: ...


@runtime_checkable
class CommandInvocationStore(Protocol):
    async def begin_command_invocation(self, invocation: CommandInvocation, owner: str) -> None: ...

    async def complete_command_invocation(
        self, event: CommandEvent, owner: str, *, finished_at: str
    ) -> bool: ...

    async def running_command_invocations(self) -> tuple[tuple[CommandInvocation, str], ...]: ...


def command_status(result: CommandResult) -> Literal["done", "failed"]:
    return "done" if result.code in {"ok", "empty", "noop"} else "failed"


def historical_invocation(event: CommandEvent) -> CommandInvocation:
    return CommandInvocation(
        event.id,
        event.session_id,
        event.name,
        event.origin,
        event.created_at,
        status=command_status(event.result),
        result=event.result,
    )


@runtime_checkable
class CommandHistoryStore(Protocol):
    async def append_command_event(self, event: CommandEvent) -> None: ...

    async def list_command_events(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandEvent]: ...

    async def list_command_invocations(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandInvocation]: ...
