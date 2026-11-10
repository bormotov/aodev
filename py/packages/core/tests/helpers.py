from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta

from aodev_core.domain import (
    Completion,
    CompletionChunk,
    CompletionRequest,
    Done,
    MemoryRecord,
    Message,
    Session,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import SessionNotFound, ToolNotFound


class FakeClock:
    """A clock that advances by a fixed tick on every read."""

    def __init__(
        self,
        start: datetime | None = None,
        tick: timedelta = timedelta(milliseconds=5),
    ) -> None:
        self._now = start or datetime(2026, 1, 1, tzinfo=UTC)
        self._tick = tick

    def now(self) -> datetime:
        current = self._now
        self._now += self._tick
        return current


class SequentialIds:
    """A deterministic identifier generator."""

    def __init__(self, prefix: str = "id") -> None:
        self._prefix = prefix
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"{self._prefix}-{self._count}"


class ScriptedBackend:
    """Streams chunks derived from scripted completions in order and records requests."""

    def __init__(self, *completions: Completion, error: BaseException | None = None) -> None:
        self._completions = list(completions)
        self._error = error
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        if self._error is not None:
            raise self._error
        if not self._completions:
            raise AssertionError("scripted backend ran out of completions")
        completion = self._completions.pop(0)
        if completion.content is not None:
            yield TextDelta(completion.content)
        for call in completion.tool_calls:
            yield ToolCallChunk(call)
        yield Done(finish_reason=completion.finish_reason, usage=completion.usage)


class BlockingBackend:
    """Blocks inside ``stream`` until the surrounding task is cancelled."""

    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.started.set()
        await asyncio.Event().wait()
        yield Done()


class FakeStore:
    """An in-memory session store used by loop tests."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    async def create(self, session_id: str) -> Session:
        session = Session(id=session_id)
        self._sessions[session_id] = session
        return session

    async def get(self, session_id: str) -> Session:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionNotFound(session_id) from None

    async def append(self, session_id: str, messages: Sequence[Message]) -> Session:
        session = await self.get(session_id)
        updated = Session(id=session.id, messages=session.messages + tuple(messages))
        self._sessions[session_id] = updated
        return updated


class FakeMemory:
    """A memory that records calls and returns fixed records."""

    def __init__(
        self,
        records: Sequence[MemoryRecord] = (),
        error: BaseException | None = None,
    ) -> None:
        self.records = tuple(records)
        self.error = error
        self.recalls: list[tuple[str, int]] = []
        self.remembered: list[MemoryRecord] = []

    async def recall(self, query: str, limit: int) -> Sequence[MemoryRecord]:
        self.recalls.append((query, limit))
        if self.error is not None:
            raise self.error
        return self.records

    async def remember(self, record: MemoryRecord) -> None:
        self.remembered.append(record)


class RecordingTool:
    """A tool that records calls and can be configured to fail."""

    def __init__(self, name: str, error: BaseException | None = None) -> None:
        self.spec = ToolSpec(name=name)
        self.error = error
        self.calls: list[ToolCall] = []

    async def invoke(self, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        if self.error is not None:
            raise self.error
        return ToolResult(tool_call_id=call.id, content=f"result for {call.name}")


class FakeToolRegistry:
    """A registry backed by the tools it is constructed with."""

    def __init__(self, *tools: RecordingTool) -> None:
        self._tools = {tool.spec.name: tool for tool in tools}

    def get(self, name: str) -> RecordingTool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolNotFound(name) from None

    def specs(self) -> Sequence[ToolSpec]:
        return tuple(tool.spec for tool in self._tools.values())
