import re
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, timedelta

from aodev_core.domain import (
    BackendStatus,
    CompletionChunk,
    CompletionRequest,
    Done,
    MemoryRecord,
    Message,
    Session,
    TextDelta,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import SessionNotFound, ToolNotFound
from aodev_core.protocols import (
    BackendHealth,
    Clock,
    IdGenerator,
    InferenceBackend,
    Memory,
    SessionStore,
    Tool,
    ToolRegistry,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator


class FakeBackend:
    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        yield TextDelta("ok")
        yield Done()

    async def aclose(self) -> None: ...


class FakeHealth:
    async def check(self) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")


class FakeStore:
    async def create(self, session_id: str) -> Session:
        return Session(id=session_id)

    async def get(self, session_id: str) -> Session:
        return Session(id=session_id)

    async def append(self, session_id: str, messages: Sequence[Message]) -> Session:
        return Session(id=session_id, messages=tuple(messages))


class FakeMemory:
    async def recall(self, query: str, limit: int) -> Sequence[MemoryRecord]:
        return ()

    async def remember(self, record: MemoryRecord) -> None:
        return None


class FakeTool:
    spec = ToolSpec(name="echo")

    async def invoke(self, call: ToolCall) -> ToolResult:
        return ToolResult(tool_call_id=call.id, content="ok")


class FakeRegistry:
    def get(self, name: str) -> Tool:
        return FakeTool()

    def specs(self) -> Sequence[ToolSpec]:
        return (ToolSpec(name="echo"),)


def test_default_id_generator_returns_32_hex_characters() -> None:
    generator = Uuid4IdGenerator()
    first = generator.new_id()
    assert re.fullmatch(r"[0-9a-f]{32}", first)
    assert generator.new_id() != first


def test_system_clock_is_timezone_aware_utc() -> None:
    now = SystemClock().now()
    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)


def test_fakes_satisfy_protocols() -> None:
    assert isinstance(FakeBackend(), InferenceBackend)
    assert isinstance(FakeHealth(), BackendHealth)
    assert isinstance(FakeStore(), SessionStore)
    assert isinstance(FakeMemory(), Memory)
    assert isinstance(FakeTool(), Tool)
    assert isinstance(FakeRegistry(), ToolRegistry)
    assert isinstance(SystemClock(), Clock)
    assert isinstance(Uuid4IdGenerator(), IdGenerator)


def test_errors_carry_the_identifier() -> None:
    session_error = SessionNotFound("session-1")
    tool_error = ToolNotFound("echo")
    assert session_error.session_id == "session-1"
    assert "session-1" in str(session_error)
    assert tool_error.name == "echo"
    assert "echo" in str(tool_error)
