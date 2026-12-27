import re
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, timedelta

from aodev_core.authors import builtin_tool_author
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Author,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    Message,
    Page,
    Session,
    SessionSummary,
    Skill,
    TextDelta,
    ToolCall,
    ToolMode,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import (
    AmbiguousSessionId,
    SessionConflict,
    SessionNotFound,
    StorageError,
    ToolNotFound,
)
from aodev_core.protocols import (
    BackendHealth,
    Clock,
    IdGenerator,
    InferenceBackend,
    Memory,
    SessionStore,
    SkillStore,
    Tool,
    ToolRegistry,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from helpers import FakeMemory


class FakeBackend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        yield TextDelta("ok")
        yield Done()

    async def aclose(self) -> None: ...


class FakeHealth:
    async def check(self) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")


class FakeStore:
    async def create(self, agent: AgentConfig, title: str | None = None) -> Session:
        return Session(id="session-1", agent=agent, title=title or "")

    async def get(self, session_id: str) -> Session:
        return Session(id=session_id)

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> Sequence[Message]:
        return list(messages)

    async def append_model_step(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        message: AssistantMessage,
        *,
        expected_count: int,
        context_size_bytes: int,
    ) -> AssistantMessage:
        return message

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
    ) -> Page[SessionSummary]:
        return Page(items=(), cursor=None)

    async def list_messages(
        self,
        session_id: str,
        limit: int,
        cursor: str | None = None,
    ) -> Page[Message]:
        return Page(items=(), cursor=None)

    async def set_title(self, session_id: str, title: str) -> None:
        return None

    async def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        project_id: str | None = None,
        update_project: bool = False,
        workspace_id: str | None = None,
        panel=None,
    ) -> None:
        return None

    async def delete(self, session_id: str) -> None:
        return None

    async def resolve_id(self, prefix: str) -> str:
        return prefix

    async def latest_session_feed_event(self, session_id: str, reviewer_id: str) -> int:
        return 0

    async def list_session_feed_events(
        self,
        session_id: str,
        reviewer_id: str,
        *,
        after: int,
        retained_since=None,
        limit: int = 200,
    ):
        return ()

    async def aclose(self) -> None:
        return None


class FakeTool:
    spec = ToolSpec(name="echo")

    async def invoke(self, call: ToolCall) -> ToolResult:
        return ToolResult(tool_call_id=call.id, content="ok")


class FakeRegistry:
    def get(self, name: str) -> Tool:
        return FakeTool()

    def author_for(self, name: str) -> Author:
        return builtin_tool_author(name)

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


def test_session_conflict_carries_expected_and_actual() -> None:
    error = SessionConflict("session-1", expected=2, actual=5)
    assert error.session_id == "session-1"
    assert error.expected == 2
    assert error.actual == 5
    assert "session-1" in str(error)


def test_ambiguous_session_id_carries_prefix_and_count() -> None:
    error = AmbiguousSessionId("sess", count=3)
    assert error.prefix == "sess"
    assert error.count == 3
    assert "sess" in str(error)


def test_storage_error_carries_detail() -> None:
    error = StorageError("database is locked")
    assert error.detail == "database is locked"
    assert "database is locked" in str(error)


def test_skill_store_is_structural() -> None:
    class FakeSkillStore:
        async def create_skill(self, skill: Skill) -> Skill:
            return skill

        async def get_skill(self, skill_id: str) -> Skill:
            raise NotImplementedError

        async def list_skills(self) -> tuple[Skill, ...]:
            return ()

        async def update_skill(self, skill: Skill) -> Skill:
            return skill

        async def replace_imported_skill(self, skill: Skill) -> Skill:
            return skill

        async def delete_skill(self, skill_id: str) -> None:
            pass

    assert isinstance(FakeSkillStore(), SkillStore)
    assert not isinstance(FakeStore(), SkillStore)
