from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from aodev_core.authors import builtin_tool_author, memory_author
from aodev_core.domain import (
    DEFAULT_MEMORY_QUERY,
    AgentConfig,
    Author,
    Capabilities,
    Completion,
    CompletionChunk,
    CompletionRequest,
    DocumentationManifest,
    Done,
    MemoryAudience,
    MemoryInput,
    MemoryPatch,
    MemoryQuery,
    MemoryRecord,
    Message,
    Page,
    ReasoningDelta,
    ReasoningPart,
    Session,
    SessionParticipant,
    SessionSummary,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMode,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import (
    AmbiguousSessionId,
    MemoryNotFound,
    SessionConflict,
    SessionNotFound,
    ToolNotFound,
)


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

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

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
        for part in completion.content:
            if isinstance(part, TextPart):
                yield TextDelta(part.text)
            elif isinstance(part, ReasoningPart):
                yield ReasoningDelta(part.text)
        for call in completion.tool_calls:
            yield ToolCallChunk(call)
        yield Done(
            finish_reason=completion.finish_reason, usage=completion.usage, model=completion.model
        )


class BlockingBackend:
    """Blocks inside ``stream`` until the surrounding task is cancelled."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.started.set()
        await asyncio.Event().wait()
        yield Done()


class FakeStore:
    """An in-memory session store used by loop tests."""

    def __init__(self) -> None:
        self._ids = SequentialIds(prefix="session")
        self._sessions: dict[str, Session] = {}

    async def create(
        self, agent: AgentConfig, title: str | None = None, *, project_id: str | None = None
    ) -> Session:
        session_id = self._ids.new_id()
        session = Session(
            id=session_id,
            agent=agent,
            title=title or "",
            project_id=project_id,
            participants=(
                SessionParticipant(id=self._ids.new_id(), kind="user"),
                SessionParticipant(id=self._ids.new_id(), kind="agent", agent_id=agent.id),
            ),
        )
        self._sessions[session_id] = session
        return session

    async def get(self, session_id: str) -> Session:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionNotFound(session_id) from None

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> Sequence[Message]:
        session = await self.get(session_id)
        if expected_count is not None and len(session.messages) != expected_count:
            raise SessionConflict(session_id, expected_count, len(session.messages))
        stored = list(messages)
        updated = replace(session, messages=session.messages + tuple(stored))
        self._sessions[session_id] = updated
        return stored

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
    ) -> Page[SessionSummary]:
        return Page(items=(), cursor=None)

    async def set_title(self, session_id: str, title: str) -> None:
        session = await self.get(session_id)
        self._sessions[session_id] = replace(session, title=title)

    async def delete(self, session_id: str) -> None:
        await self.get(session_id)
        del self._sessions[session_id]

    async def resolve_id(self, prefix: str) -> str:
        matches = [sid for sid in self._sessions if sid.startswith(prefix)]
        if not matches:
            raise SessionNotFound(prefix)
        if len(matches) > 1:
            raise AmbiguousSessionId(prefix, len(matches))
        return matches[0]

    async def aclose(self) -> None:
        return None


class FakeMemory:
    """A memory that records calls and returns fixed records."""

    author = memory_author("fake-memory")

    def __init__(
        self,
        records: Sequence[MemoryRecord] = (),
        error: BaseException | None = None,
    ) -> None:
        self.records = tuple(records)
        self.error = error
        self.recalls: list[tuple[str, int, MemoryQuery]] = []
        self.list_calls: list[tuple[int, str | None, MemoryQuery]] = []
        self.remembered: list[MemoryInput] = []

    async def add(self, entry: MemoryInput) -> MemoryRecord:
        self.remembered.append(entry)
        timestamp = FakeClock().now().isoformat()
        return MemoryRecord(
            str(len(self.remembered)),
            entry.text,
            timestamp,
            timestamp,
            scope=entry.scope,
            source=entry.source,
            metadata=entry.metadata,
        )

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord:
        raise AssertionError("unexpected memory get")

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Sequence[MemoryRecord]:
        self.recalls.append((text, limit, query))
        if self.error is not None:
            raise self.error
        return self.records[:limit]

    async def update(self, memory_id: str, patch: MemoryPatch) -> MemoryRecord:
        raise AssertionError("unexpected memory update")

    async def delete(self, memory_id: str) -> None:
        raise AssertionError("unexpected memory delete")

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]:
        self.list_calls.append((limit, cursor, query))
        if self.error is not None:
            raise self.error
        return Page(items=self.records[:limit])


class FakeDocumentation:
    """A documentation source that records queries over fixed built-in records."""

    author = memory_author("fake-documentation")

    def __init__(self, records: Sequence[MemoryRecord] = ()) -> None:
        self.records = tuple(records)
        self.get_calls: list[str] = []
        self.list_calls: list[tuple[int, str | None, MemoryQuery]] = []
        self.search_calls: list[tuple[str, int, MemoryQuery]] = []
        self.manifest = DocumentationManifest(
            format_version=1,
            source_revision="test",
            source_timestamp="2026-01-01T00:00:00+00:00",
            content_hash="test",
            chunk_count=len(self.records),
            chunk_counts={
                audience.value: sum(1 for record in self.records if audience in record.audiences)
                for audience in MemoryAudience
            },
            document_count=len({record.document for record in self.records}),
        )

    def _matching(self, query: MemoryQuery) -> tuple[MemoryRecord, ...]:
        if query.audience is None:
            return self.records
        return tuple(record for record in self.records if query.audience in record.audiences)

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord:
        self.get_calls.append(memory_id)
        for record in self.records:
            if record.id == memory_id:
                return record
        raise MemoryNotFound(memory_id)

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Sequence[MemoryRecord]:
        self.search_calls.append((text, limit, query))
        return self._matching(query)[:limit]

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]:
        self.list_calls.append((limit, cursor, query))
        return Page(items=self._matching(query)[:limit])

    def counts_by_audience(self) -> dict[str, int]:
        return dict(self.manifest.chunk_counts)

    def statistics(self) -> dict[str, object]:
        return {
            "available": True,
            "total_chunks": len(self.records),
            "by_audience": dict(self.manifest.chunk_counts),
        }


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

    def author_for(self, name: str) -> Author:
        return builtin_tool_author(name)

    def specs(self) -> Sequence[ToolSpec]:
        return tuple(tool.spec for tool in self._tools.values())
