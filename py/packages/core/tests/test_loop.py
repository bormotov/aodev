import asyncio
import threading
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace

import pytest
from aodev_core.authors import (
    agent_author,
    builtin_tool_author,
    client_executor_author,
    local_human_author,
    native_executor_author,
    runtime_author,
    tool_author_id,
)
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Author,
    Capabilities,
    Completion,
    CompletionChunk,
    CompletionRequest,
    Done,
    Interruption,
    MemoryAddResult,
    MemoryContext,
    MemoryInput,
    MemoryQuery,
    MemoryRecord,
    MemorySource,
    Message,
    Page,
    ReasoningDelta,
    ReasoningPart,
    Session,
    SessionParticipant,
    SessionSummary,
    Skill,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolMode,
    ToolResult,
    Usage,
    UserMessage,
)
from aodev_core.errors import (
    BackendError,
    BackendErrorKind,
    SessionConflict,
    StorageError,
    ToolExecutionError,
)
from aodev_core.events import (
    MemoryRecalled,
    ModelDelta,
    ModelInterrupted,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFailed,
    TurnFailureReason,
    TurnFinished,
    TurnStarted,
    TurnSuspended,
)
from aodev_core.logging import setup_logging
from aodev_core.loop import AgentLoop
from aodev_core.memory import (
    DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    MemoryPromptMessage,
    MemoryService,
    render_memory,
)
from aodev_core.protocols import InferenceBackend, SessionStore, ToolApprovalHandler
from aodev_core.protocols import ToolRegistry as ToolRegistryProtocol
from aodev_core.tools import StubTool, ToolRegistry
from aodev_core.user_input import ASK_USER_TOOL_NAME, TextAnswer, UserInputAnswer
from aodev_store import InMemorySessionStore
from helpers import (
    BlockingBackend,
    FakeClock,
    FakeMemory,
    FakeStore,
    FakeToolRegistry,
    RecordingTool,
    ScriptedBackend,
    SequentialIds,
)


def build_loop(
    backend: InferenceBackend,
    *,
    store: SessionStore | None = None,
    memory: FakeMemory | None = None,
    tools: ToolRegistryProtocol | None = None,
    clock: FakeClock | None = None,
    ids: SequentialIds | None = None,
    memory_digest_budget_bytes: int = DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    memory_tools_service: MemoryService | None = None,
    workspace_id: str | None = None,
    repetition_min_fragment_length: int | None = None,
    repetition_repeat_count: int | None = None,
    tool_approval_handler: ToolApprovalHandler | None = None,
) -> AgentLoop:
    thresholds: dict = {}
    if repetition_min_fragment_length is not None:
        thresholds["repetition_min_fragment_length"] = repetition_min_fragment_length
    if repetition_repeat_count is not None:
        thresholds["repetition_repeat_count"] = repetition_repeat_count
    return AgentLoop(
        backend=backend,
        sessions=store or FakeStore(),
        memory=memory or FakeMemory(),
        tools=tools or FakeToolRegistry(),
        clock=clock or FakeClock(),
        ids=ids or SequentialIds(),
        memory_digest_budget_bytes=memory_digest_budget_bytes,
        memory_tools_service=memory_tools_service,
        workspace_id=workspace_id,
        tool_approval_handler=tool_approval_handler,
        **thresholds,
    )


class ChunkBackend:
    """Streams an explicit chunk sequence and records requests."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, *chunks: CompletionChunk) -> None:
        self._chunks = chunks
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        for chunk in self._chunks:
            yield chunk


async def test_isolated_completion_uses_only_explicit_context() -> None:
    backend = ChunkBackend(TextDelta("private answer"), Done())
    loop = build_loop(backend)
    context = (UserMessage("private-input", (TextPart("private prompt"),)),)

    completion = await loop.complete_isolated(
        AgentConfig(id="agent-private", name="Private agent"),
        context,
        participant_id="membership-private",
    )

    assert "".join(part.text for part in completion.content if isinstance(part, TextPart)) == (
        "private answer"
    )
    request = backend.requests[0]
    assert request.messages == context
    assert request.tools == ()
    assert request.conversation_id is None
    assert request.participant_id == "membership-private"


class SlowBackend:
    """Emits one delta, then blocks until its stream is closed."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.closed = False

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        try:
            yield TextDelta("partial")
            self.started.set()
            await asyncio.Event().wait()
        finally:
            self.closed = True


class NoneModeBackend:
    """A backend that declares tool mode none but cannot serve tool requests."""

    capabilities = Capabilities(tool_mode=ToolMode.none, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.requests: list = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        yield Done()

    async def aclose(self) -> None: ...


class ConflictStore:
    """A store whose append always raises SessionConflict."""

    async def create(self, agent: AgentConfig, title: str | None = None) -> Session:
        return Session(
            id="session-1",
            agent=agent,
            title=title or "",
            participants=(
                SessionParticipant(id="user-1", kind="user"),
                SessionParticipant(id="agent-1", kind="agent", agent_id=agent.id),
            ),
        )

    async def get(self, session_id: str) -> Session:
        return Session(
            id=session_id,
            agent_id="agent-1",
            participants=(
                SessionParticipant(id="user-1", kind="user"),
                SessionParticipant(id="agent-1", kind="agent", agent_id="agent-1"),
            ),
        )

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> None:
        raise SessionConflict(session_id, expected_count or 0, 0)

    async def list(
        self, limit: int, cursor: str | None = None, agent_id: str | None = None
    ) -> Page[SessionSummary]:
        return Page(items=(), cursor=None)

    async def set_title(self, session_id: str, title: str) -> None:
        return None

    async def delete(self, session_id: str) -> None:
        return None

    async def resolve_id(self, prefix: str) -> str:
        return prefix

    async def aclose(self) -> None:
        return None


class StorageErrorStore:
    """A store whose append always raises StorageError."""

    async def create(self, agent: AgentConfig, title: str | None = None) -> Session:
        return Session(id="session-1", agent=agent, title=title or "")

    async def get(self, session_id: str) -> Session:
        return Session(id=session_id, messages=())

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> None:
        raise StorageError("database is locked")

    async def list(
        self, limit: int, cursor: str | None = None, agent_id: str | None = None
    ) -> Page[SessionSummary]:
        return Page(items=(), cursor=None)

    async def set_title(self, session_id: str, title: str) -> None:
        return None

    async def delete(self, session_id: str) -> None:
        return None

    async def resolve_id(self, prefix: str) -> str:
        return prefix

    async def aclose(self) -> None:
        return None


async def test_successful_turn_emits_events_and_composes_the_prompt() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("hello back"),)))
    store = FakeStore()
    memory = FakeMemory(
        records=(
            MemoryRecord(
                id="memory-1",
                text="likes tea",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
        )
    )
    loop = build_loop(backend, store=store, memory=memory)
    agent = AgentConfig(id="agent-1", name="aodev", system_prompt="Be nice.")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert [type(event) for event in events] == [
        TurnStarted,
        MemoryRecalled,
        ModelRequested,
        ModelDelta,
        ModelResponded,
        TurnFinished,
    ]
    [(limit, cursor, query)] = memory.list_calls
    assert limit > 0 and cursor is None
    assert query == MemoryQuery(MemoryContext(agent_id=agent.id, user_id="local-human"))
    assert memory.recalls == []
    recalled = next(event for event in events if isinstance(event, MemoryRecalled))
    assert recalled.author == memory.author

    request = backend.requests[0]
    assert [message.role for message in request.messages] == ["system", "system", "user"]
    assert request.messages[0].text == "Be nice."
    assert isinstance(request.messages[1], MemoryPromptMessage)
    assert request.messages[1].text == render_memory(memory.records)
    assert request.messages[2].text == "hello"

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == ["user", "assistant"]
    assert session.messages[-1].text == "hello back"


async def test_digest_recall_event_reports_exact_included_entries_across_pages() -> None:
    class PagedMemory(FakeMemory):
        async def list(self, limit, cursor=None, *, query):
            self.list_calls.append((limit, cursor, query))
            start = int(cursor) if cursor is not None else 0
            end = min(len(self.records), start + 1)
            return Page(
                items=self.records[start:end],
                cursor=str(end) if end < len(self.records) else None,
            )

    huge_one = MemoryRecord("huge-1", "x" * 5000, "created", "updated")
    small_one = MemoryRecord("small-1", "short one", "created", "updated")
    huge_two = MemoryRecord("huge-2", "y" * 5000, "created", "updated")
    small_two = MemoryRecord("small-2", "short two", "created", "updated")
    memory = PagedMemory([huge_one, small_one, huge_two, small_two])
    expected = render_memory([small_one, small_two])
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=len(expected.encode("utf-8")),
    )
    agent = AgentConfig(id="agent-1", name="aodev")
    session = await store.create(agent)

    events = [event async for event in loop.run(agent, session.id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    recalled = next(event for event in events if isinstance(event, MemoryRecalled))
    assert recalled.records == (small_one, small_two)
    assert any(
        isinstance(message, MemoryPromptMessage) and message.text == expected
        for message in backend.requests[0].messages
    )


@pytest.mark.parametrize("project_id", ["project-a", None])
async def test_turn_digest_uses_stored_session_context(
    project_id: str | None,
) -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    memory = FakeMemory()
    loop = build_loop(backend, store=store, memory=memory, workspace_id="workspace-a")
    agent = AgentConfig(id="agent-1", name="aodev")
    session = await store.create(agent, project_id=project_id)
    user = UserMessage(id="m1", content=(TextPart("fact"),), author=Author("human", "user-a"))

    events = [event async for event in loop.run(agent, session.id, user)]

    assert isinstance(events[-1], TurnFinished)
    workspace_id = "workspace-a" if project_id is None else None
    [(_, _, query)] = memory.list_calls
    assert query == MemoryQuery(MemoryContext(workspace_id, project_id, agent.id, "user-a"))
    recalled = next(event for event in events if isinstance(event, MemoryRecalled))
    assert recalled.author == memory.author
    assert recalled.records == ()
    assert [message.role for message in backend.requests[0].messages] == ["user"]
    assert memory.remembered == []


@pytest.mark.parametrize(
    ("selected", "expected_tools"),
    [
        ((), set()),
        (("memory_add",), {"memory_add"}),
        (("memory_update",), {"memory_update"}),
        (("memory_delete",), {"memory_delete"}),
    ],
)
async def test_disabled_read_permission_keeps_digest_and_mutation_tools(
    selected: tuple[str, ...], expected_tools: set[str]
) -> None:
    class ReadableMemory(FakeMemory):
        async def add_if_absent(self, entry, *, timestamp):
            raise AssertionError("unexpected memory write")

    record = MemoryRecord("digest", "always recalled fact", "created", "updated")
    memory = ReadableMemory([record])
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
        memory_tools_service=MemoryService(memory),
    )
    agent = AgentConfig(id="agent", name="aodev", memory_tools=selected)
    session = await store.create(agent)

    events = [event async for event in loop.run(agent, session.id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    assert memory.list_calls == [
        (
            memory.list_calls[0][0],
            None,
            MemoryQuery(MemoryContext(agent_id=agent.id, user_id="local-human")),
        )
    ]
    recalled = next(event for event in events if isinstance(event, MemoryRecalled))
    assert recalled.records == (record,)
    assert any(
        isinstance(message, MemoryPromptMessage) and message.text == render_memory([record])
        for message in backend.requests[0].messages
    )
    names = {tool.name for tool in backend.requests[0].tools}
    assert {"memory_list", "memory_search", "memory_read"}.isdisjoint(names)
    assert names == expected_tools


@pytest.mark.parametrize("digest_enabled", [True, False])
async def test_memory_tool_write_only_refreshes_digest_on_next_turn(digest_enabled: bool) -> None:
    class WritableMemory(FakeMemory):
        async def add_if_absent(self, entry: MemoryInput, *, timestamp: str) -> MemoryAddResult:
            record = await self.add(entry)
            record = replace(record, created_at=timestamp, updated_at=timestamp)
            self.records = (record, *self.records)
            return MemoryAddResult(record, created=True)

    initial = MemoryRecord("first", "existing fact", "created", "updated")
    memory = WritableMemory([initial])
    backend = ScriptedBackend(
        Completion(
            tool_calls=(ToolCall("call", "memory_add", {"text": "new fact"}),),
        ),
        Completion(content=(TextPart("first reply"),)),
        Completion(content=(TextPart("second reply"),)),
    )
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=DEFAULT_MEMORY_DIGEST_BUDGET_BYTES if digest_enabled else 0,
        memory_tools_service=MemoryService(memory),
    )
    agent = AgentConfig(id="agent", name="aodev", memory_tools=("memory_add",))
    session = await store.create(agent)
    first = [event async for event in loop.run(agent, session.id, user_input="hello")]
    second = [event async for event in loop.run(agent, session.id, user_input="again")]

    assert isinstance(first[-1], TurnFinished)
    assert isinstance(second[-1], TurnFinished)
    assert any(isinstance(event, ToolReturned) for event in first)
    assert [entry.text for entry in memory.remembered] == ["new fact"]
    prompts = [
        [message.text for message in request.messages if isinstance(message, MemoryPromptMessage)]
        for request in backend.requests
    ]
    if digest_enabled:
        assert len(memory.list_calls) == 2
        assert prompts == [
            [render_memory([initial])],
            [render_memory([initial])],
            [render_memory(memory.records)],
        ]
    else:
        assert memory.list_calls == []
        assert prompts == [[], [], []]
        assert not any(isinstance(event, MemoryRecalled) for event in first + second)


class ProvenanceBackend:
    """Streams one memory write then a closing reply in the selected tool mode."""

    def __init__(self, mode: ToolMode, done_model: str | None) -> None:
        self.capabilities = Capabilities(tool_mode=mode, stateful=False, reports_usage=False)
        self.done_model = done_model
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        if len(self.requests) == 1:
            yield ToolCallChunk(
                ToolCall("call-1", "memory_add", {"text": "durable provenance fact"})
            )
            yield Done(model=self.done_model)
            return
        yield TextDelta("saved")
        yield Done(model=self.done_model)


@pytest.mark.parametrize(
    ("mode", "reported_model", "expected_model"),
    [
        (ToolMode.client, "reported-model", "reported-model"),
        (ToolMode.client, None, "requested-model"),
        (ToolMode.native, "reported-model", "requested-model"),
        (ToolMode.native, None, "requested-model"),
    ],
)
async def test_memory_tool_provenance_uses_generation_known_at_write_time(
    mode: ToolMode, reported_model: str | None, expected_model: str
) -> None:
    class WritableMemory(FakeMemory):
        async def add_if_absent(self, entry: MemoryInput, *, timestamp: str) -> MemoryAddResult:
            return MemoryAddResult(await self.add(entry), created=True)

    memory = WritableMemory()
    store = FakeStore()
    backend = ProvenanceBackend(mode, reported_model)
    loop = build_loop(
        backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=0,
        memory_tools_service=MemoryService(memory),
        workspace_id="workspace-a",
    )
    stored_agent = AgentConfig(
        id="agent",
        name="aodev",
        backend_id="stored-backend",
        model="stored-model",
        memory_tools=("memory_add",),
    )
    turn_agent = replace(stored_agent, backend_id="turn-backend", model="requested-model")
    session = await store.create(stored_agent)
    user = UserMessage(id="m1", content=(TextPart("keep this"),), author=Author("human", "user-a"))

    events = [event async for event in loop.run(turn_agent, session.id, user, turn_id="fixed-turn")]

    assert isinstance(events[-1], TurnFinished)
    [entry] = memory.remembered
    assert entry.source == MemorySource(
        "agent",
        session.id,
        "workspace-a",
        None,
        "user-a",
        turn_id="fixed-turn",
        backend_id="turn-backend",
        model=expected_model,
        method="tool",
    )


async def test_second_turn_prompt_contains_the_first_exchange() -> None:
    backend = ScriptedBackend(
        Completion(content=(TextPart("first reply"),)),
        Completion(content=(TextPart("second reply"),)),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    first_events = [event async for event in loop.run(agent, session_id, user_input="first input")]
    second_events = [
        event async for event in loop.run(agent, session_id, user_input="second input")
    ]

    assert (
        next(e for e in first_events if isinstance(e, MemoryRecalled)).author
        == next(e for e in second_events if isinstance(e, MemoryRecalled)).author
    )

    second_request = backend.requests[1]
    assert [(message.role, message.text) for message in second_request.messages] == [
        ("user", "first input"),
        ("assistant", "first reply"),
        ("user", "second input"),
    ]


async def test_tool_step_executes_calls_sequentially_and_requests_again() -> None:
    first_call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    second_call = ToolCall(id="call-2", name="echo", arguments={"raw": "b"})
    backend = ScriptedBackend(
        Completion(tool_calls=(first_call, second_call)),
        Completion(content=(TextPart("done"),)),
    )
    tool = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert [type(event) for event in events] == [
        TurnStarted,
        MemoryRecalled,
        ModelRequested,
        ModelResponded,
        ToolCalled,
        ToolReturned,
        ToolCalled,
        ToolReturned,
        ModelRequested,
        ModelDelta,
        ModelResponded,
        TurnFinished,
    ]
    assert [call.id for call in tool.calls] == ["call-1", "call-2"]

    second_request = backend.requests[1]
    assert [message.role for message in second_request.messages[-3:]] == [
        "assistant",
        "tool",
        "tool",
    ]

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == [
        "user",
        "assistant",
        "tool",
        "tool",
        "assistant",
    ]
    replies = [message for message in session.messages if message.role == "assistant"]
    assert len(replies) == 2
    assert all(message.generation.backend_id == agent.backend_id for message in replies)
    assert all(event.message is not None for event in events if isinstance(event, ToolReturned))


async def test_max_steps_exceeded_ends_the_turn() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(tool_calls=(call,)),
    )
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        tools=FakeToolRegistry(RecordingTool("echo")),
    )
    agent = AgentConfig(id="agent-1", name="aodev", max_steps=1)
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.MAX_STEPS_EXCEEDED
    assert events[-1].source == agent_author(agent.id)
    assert [type(event) for event in events].count(TurnFailed) == 1
    assert len(backend.requests) == 1


async def test_unknown_session_fails_without_calling_the_backend() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("unused"),)))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")

    events = [event async for event in loop.run(agent, "missing", user_input="hello")]

    assert [type(event) for event in events] == [TurnStarted, TurnFailed]
    assert events[-1].reason == TurnFailureReason.SESSION_NOT_FOUND
    assert events[-1].source == runtime_author("session-store")
    assert backend.requests == []


async def test_backend_error_keeps_the_appended_user_message() -> None:
    backend = ScriptedBackend(error=RuntimeError("boom"))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert "boom" in events[-1].detail

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == ["user"]
    assert session.messages[0].text == "hello"


async def test_tool_error_records_result_and_continues() -> None:
    call = ToolCall(id="call-1", name="broken")
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("recovered"),)),
    )
    tool = RecordingTool("broken", error=RuntimeError("secret=tool boom"))
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert not any(isinstance(event, TurnFailed) for event in events)
    assert isinstance(events[-1], TurnFinished)
    called = next(event for event in events if isinstance(event, ToolCalled))
    assert called.author == agent_author(agent.id)
    assert called.tool_author == builtin_tool_author("broken")
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert returned.author == client_executor_author()
    assert returned.message.tool_call_id == call.id
    assert (
        returned.message.text
        == "[tool error] An internal error prevented the tool from completing."
    )
    assert "secret=tool boom" not in returned.message.text
    assert returned.result.content == returned.message.text
    assert len(backend.requests) == 2
    assert returned.result.content in backend.requests[1].messages[-1].text

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert returned.message == session.messages[2]
    assert session.messages[-1].text == "recovered"


async def test_client_tool_lookup_miss_records_registry_diagnostic_and_continues() -> None:
    call = ToolCall(id="call-1", name="missing")
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("recovered"),)),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    called = next(event for event in events if isinstance(event, ToolCalled))
    assert called.author == agent_author(agent.id)
    assert called.tool_author is None
    assert not any(isinstance(event, TurnFailed) for event in events)
    assert isinstance(events[-1], TurnFinished)
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert returned.author == client_executor_author()
    assert returned.message.tool_call_id == call.id
    assert returned.result.content == "[tool error] The requested tool is unknown."
    session = await store.get(session_id)
    assert returned.message == session.messages[2]
    assert session.messages[-1].text == "recovered"
    assert len(backend.requests) == 2


async def test_failed_tool_batch_runs_siblings_and_continues() -> None:
    calls = tuple(ToolCall(id=f"call-{name}", name=name) for name in ("broken", "echo", "skipped"))
    backend = ScriptedBackend(
        Completion(tool_calls=calls),
        Completion(content=(TextPart("first done"),)),
        Completion(content=(TextPart("second done"),)),
    )
    store = FakeStore()
    echo = RecordingTool("echo")
    broken = RecordingTool("broken", error=ToolExecutionError("The target was not found."))
    skipped = RecordingTool("skipped")
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(echo, broken, skipped))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    first_turn = [event async for event in loop.run(agent, session_id, user_input="go")]
    assert isinstance(first_turn[-1], TurnFinished)
    participant_id = (await store.get(session_id)).agent_participant.id
    attributed_calls = [replace(call, participant_id=participant_id) for call in calls]
    assert [event.call for event in first_turn if isinstance(event, ToolCalled)] == attributed_calls
    assert [call.id for call in echo.calls] == ["call-echo"]
    assert [call.id for call in broken.calls] == ["call-broken"]
    assert [call.id for call in skipped.calls] == ["call-skipped"]
    assert len(backend.requests) == 2
    history = (await store.get(session_id)).messages
    assert [message.role for message in history] == [
        "user",
        "assistant",
        "tool",
        "tool",
        "tool",
        "assistant",
    ]
    assert [message.author for message in history[2:-1]] == [
        client_executor_author(),
        builtin_tool_author("echo"),
        builtin_tool_author("skipped"),
    ]
    assert history[2].text == "[tool error] The target was not found."
    assert history[3].text == "result for echo"
    assert history[4].text == "result for skipped"
    assert [message.tool_call_id for message in history[2:-1]] == [call.id for call in calls]

    second_turn = [event async for event in loop.run(agent, session_id, user_input="continue")]
    assert isinstance(second_turn[-1], TurnFinished)
    prompt = backend.requests[-1].messages
    tool_calls = [
        call for message in prompt for call in (getattr(message, "tool_calls", None) or ())
    ]
    assert tool_calls == list(calls)
    prompt_tools = [message for message in prompt if message.role == "tool"]
    assert [message.tool_call_id for message in prompt_tools] == [call.id for call in calls]
    assert [message.text for message in prompt_tools] == [message.text for message in history[2:-1]]


async def test_cancellation_propagates_instead_of_becoming_an_event() -> None:
    backend = BlockingBackend()
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    async def consume() -> None:
        async for _ in loop.run(agent, session_id, user_input="hello"):
            pass

    task = asyncio.create_task(consume())
    await backend.started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task


async def test_memory_recall_failure_is_attributed_and_stops_generation() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("should not run"),)))
    memory = FakeMemory(error=RuntimeError("recall failed"))
    store = FakeStore()
    loop = build_loop(backend, store=store, memory=memory)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="keep this")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.STORAGE_ERROR
    assert events[-1].source == memory.author
    assert sum(isinstance(event, TurnFailed) for event in events) == 1
    assert not any(isinstance(event, MemoryRecalled | ModelRequested) for event in events)
    assert backend.requests == []
    history = await store.get(session_id)
    assert [message.text for message in history.messages] == ["keep this"]


async def test_memory_backend_error_keeps_backend_classification() -> None:
    memory = FakeMemory(error=BackendError(BackendErrorKind.TIMEOUT, "recall timed out"))
    store = FakeStore()
    loop = build_loop(ScriptedBackend(), store=store, memory=memory)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="query")]

    failed = events[-1]
    assert isinstance(failed, TurnFailed)
    assert failed.reason == TurnFailureReason.BACKEND_ERROR
    assert failed.error_kind == BackendErrorKind.TIMEOUT
    assert failed.detail == "BackendError: recall timed out"
    assert failed.source == memory.author


async def test_memory_recall_cancellation_propagates() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("should not run"),)))
    memory = FakeMemory(error=asyncio.CancelledError())
    store = FakeStore()
    loop = build_loop(backend, store=store, memory=memory)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    with pytest.raises(asyncio.CancelledError):
        _ = [event async for event in loop.run(agent, session_id, user_input="cancel")]

    assert backend.requests == []
    history = await store.get(session_id)
    assert [message.text for message in history.messages] == ["cancel"]


async def test_successful_turn_never_writes_to_memory() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    memory = FakeMemory()
    store = FakeStore()
    loop = build_loop(backend, store=store, memory=memory)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    async for _ in loop.run(agent, session_id, user_input="hello"):
        pass

    assert len(memory.list_calls) == 1
    assert memory.remembered == []


async def test_tool_turn_logs_steps_without_prompt_or_tool_content(tmp_path) -> None:
    log_path = tmp_path / "aodev.log"
    setup_logging(log_path, level="INFO")

    call = ToolCall(id="call-1", name="echo", arguments={"raw": "SECRET_ARGUMENT"})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("done"),)),
    )
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        tools=FakeToolRegistry(RecordingTool("echo")),
    )
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    async for _ in loop.run(agent, session_id, user_input="SECRET_PROMPT"):
        pass

    content = log_path.read_text(encoding="utf-8")
    assert "step=1" in content
    assert "step=2" in content
    assert "duration_ms=" in content
    assert "echo" in content
    assert "turn finished" in content
    assert "SECRET_PROMPT" not in content
    assert "SECRET_ARGUMENT" not in content


async def test_streamed_step_logs_finish_reason_and_usage_without_delta_records(
    tmp_path,
) -> None:
    log_path = tmp_path / "aodev.log"
    setup_logging(log_path, level="INFO")

    usage = Usage(prompt_tokens=4, completion_tokens=7)
    backend = ChunkBackend(
        TextDelta("SECRET_"),
        TextDelta("RESPONSE"),
        Done(finish_reason="length", usage=usage),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    async for _ in loop.run(agent, session_id, user_input="SECRET_PROMPT"):
        pass

    content = log_path.read_text(encoding="utf-8")
    assert "finish_reason=length" in content
    assert "prompt_tokens=4" in content
    assert "completion_tokens=7" in content
    assert content.count("model requested") == 1
    assert content.count("model responded") == 1
    assert "SECRET_PROMPT" not in content
    assert "SECRET_" not in content
    assert "RESPONSE" not in content


async def test_fixed_clock_and_ids_produce_identical_runs() -> None:
    async def run_once():
        backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
        store = FakeStore()
        memory = FakeMemory(
            records=(
                MemoryRecord(
                    id="memory-1",
                    text="fact",
                    created_at="2026-01-01T00:00:00+00:00",
                    updated_at="2026-01-01T00:00:00+00:00",
                ),
            )
        )
        loop = build_loop(
            backend,
            store=store,
            memory=memory,
            clock=FakeClock(),
            ids=SequentialIds(),
        )
        agent = AgentConfig(id="agent-1", name="aodev", system_prompt="Be nice.")
        session_id = (await store.create(agent)).id
        events = [event async for event in loop.run(agent, session_id, user_input="hello")]
        session = await store.get(session_id)
        return events, session

    first_events, first_session = await run_once()
    second_events, second_session = await run_once()

    assert first_events == second_events
    assert first_session == second_session
    assert [message.id for message in first_session.messages] == [
        message.id for message in second_session.messages
    ]


async def test_deltas_are_emitted_in_order_between_request_and_response() -> None:
    backend = ChunkBackend(
        TextDelta("a"),
        TextDelta("b"),
        TextDelta("c"),
        Done(),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert [type(event) for event in events] == [
        TurnStarted,
        MemoryRecalled,
        ModelRequested,
        ModelDelta,
        ModelDelta,
        ModelDelta,
        ModelResponded,
        TurnFinished,
    ]
    assert [event.text for event in events if isinstance(event, ModelDelta)] == [
        "a",
        "b",
        "c",
    ]
    assert events[-2].completion.text == "abc"


async def test_backend_error_carries_its_kind_on_turn_failed() -> None:
    backend = ScriptedBackend(error=BackendError(BackendErrorKind.TIMEOUT, "read timeout"))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.TIMEOUT
    request = next(event for event in events if isinstance(event, ModelRequested))
    assert events[-1].source == request.author


async def test_stream_without_done_fails_as_bad_response() -> None:
    backend = ChunkBackend(TextDelta("partial"))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.BAD_RESPONSE
    request = next(event for event in events if isinstance(event, ModelRequested))
    assert events[-1].source == request.author

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == ["user"]
    assert session.messages[0].text == "hello"


async def test_closing_the_event_iterator_cancels_the_backend_without_partial_history() -> None:
    backend = SlowBackend()
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = loop.run(agent, session_id, user_input="hello")
    seen = []
    async for event in events:
        seen.append(event)
        if isinstance(event, ModelDelta):
            break

    await events.aclose()

    assert [type(event) for event in seen] == [
        TurnStarted,
        MemoryRecalled,
        ModelRequested,
        ModelDelta,
    ]
    assert backend.closed is True

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == ["user"]
    assert session.messages[0].text == "hello"


async def test_session_conflict_ends_the_turn() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = ConflictStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")

    events = [event async for event in loop.run(agent, "session-1", user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.SESSION_CONFLICT
    assert events[-1].source == runtime_author("session-store")
    assert [type(event) for event in events].count(TurnFailed) == 1


async def test_storage_error_ends_the_turn() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = StorageErrorStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")

    events = [event async for event in loop.run(agent, "session-1", user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.STORAGE_ERROR
    assert events[-1].source == runtime_author("session-store")
    assert [type(event) for event in events].count(TurnFailed) == 1


async def test_none_mode_backend_is_rejected_before_generation() -> None:
    backend = NoneModeBackend()
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        tools=FakeToolRegistry(RecordingTool("echo")),
    )
    agent = AgentConfig(id="agent-1", name="aodev", max_steps=8)
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.REJECTED
    assert [type(event) for event in events].count(TurnFailed) == 1
    assert backend.requests == []  # type: ignore[attr-defined]


async def test_conversation_id_is_passed_to_backend() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFinished)
    request = backend.requests[0]
    assert request.conversation_id == session_id


async def test_budget_check_before_tool_call_prevents_execution() -> None:
    call = ToolCall(id="call-1", name="echo")
    tool = RecordingTool("echo")
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
    )
    store = FakeStore()
    loop = build_loop(
        backend,
        store=store,
        tools=FakeToolRegistry(tool),
    )
    agent = AgentConfig(id="agent-1", name="aodev", max_steps=1)
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.MAX_STEPS_EXCEEDED
    assert events[-1].source == agent_author(agent.id)
    assert [type(event) for event in events].count(TurnFailed) == 1
    assert len(backend.requests) == 1
    assert tool.calls == []  # tool call was not executed due to budget


async def test_refused_error_kind_propagates_through_turn_failed() -> None:
    backend = ScriptedBackend(
        error=BackendError(BackendErrorKind.REFUSED, "safety refusal"),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.REFUSED
    assert "safety refusal" in events[-1].detail


async def test_rate_limited_error_kind_propagates_through_turn_failed() -> None:
    backend = ScriptedBackend(
        error=BackendError(BackendErrorKind.RATE_LIMITED, "too many requests"),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.RATE_LIMITED


async def test_unsupported_language_error_kind_propagates_through_turn_failed() -> None:
    backend = ScriptedBackend(
        error=BackendError(BackendErrorKind.UNSUPPORTED_LANGUAGE, "language not supported"),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.UNSUPPORTED_LANGUAGE


# -- native tool mode ------------------------------------------------------


class NativeChunkBackend:
    """Streams an explicit chunk sequence in native tool mode."""

    capabilities = Capabilities(tool_mode=ToolMode.native, stateful=False, reports_usage=False)

    def __init__(self, *chunks: CompletionChunk) -> None:
        self._chunks = chunks
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        for chunk in self._chunks:
            yield chunk


class SubmittingNativeBackend:
    """Submits each call from a worker thread before surfacing it.

    Mirrors an SDK tool callback: the worker thread blocks in ``submit`` while
    the stream surfaces the call and receives the real result before streaming
    continues.
    """

    capabilities = Capabilities(tool_mode=ToolMode.native, stateful=False, reports_usage=False)

    def __init__(self, *calls: ToolCall) -> None:
        self._calls = calls
        self.results: list[ToolResult] = []
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        executor = request.tool_executor
        assert executor is not None
        for index, call in enumerate(self._calls):
            yield TextDelta(f"before {index}")
            thread = threading.Thread(target=lambda c=call: self.results.append(executor.submit(c)))
            thread.start()
            yield ToolCallChunk(call)
            await asyncio.to_thread(thread.join)
            yield TextDelta(f"after {index}")
        yield Done()


@pytest.mark.parametrize("mode", [ToolMode.client, ToolMode.native])
async def test_direct_call_to_disabled_memory_tool_is_rejected(mode: ToolMode) -> None:
    class ReadableMemory(FakeMemory):
        async def add_if_absent(self, entry, *, timestamp):
            raise AssertionError("unexpected memory write")

    memory = ReadableMemory()
    store = FakeStore()
    call = ToolCall("disabled-call", "memory_search", {"query": "private query"})
    backend = (
        ScriptedBackend(
            Completion(tool_calls=(call,)),
            Completion(content=(TextPart("done"),)),
        )
        if mode is ToolMode.client
        else NativeChunkBackend(ToolCallChunk(call), Done())
    )
    loop = build_loop(
        backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=0,
        memory_tools_service=MemoryService(memory),
    )
    agent = AgentConfig(id="agent", name="aodev", memory_tools=("memory_add",))
    session = await store.create(agent)

    events = [event async for event in loop.run(agent, session.id, user_input="search")]

    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert returned.result.content == "[tool error] The requested tool is unknown."
    assert isinstance(events[-1], TurnFinished)
    assert memory.recalls == [] and memory.remembered == []


async def test_native_turn_interleaves_text_calls_and_results() -> None:
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = NativeChunkBackend(
        TextDelta("Let me check."),
        ToolCallChunk(call),
        TextDelta("It is 22C."),
        Done(model="model-1"),
    )
    tool = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="weather?")]

    assert [type(event) for event in events] == [
        TurnStarted,
        MemoryRecalled,
        ModelRequested,
        ModelDelta,
        ModelResponded,
        ToolCalled,
        ToolReturned,
        ModelDelta,
        ModelResponded,
        TurnFinished,
    ]
    assert [called.id for called in tool.calls] == ["call-1"]
    assert backend.requests[0].tool_executor is not None

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    first, tool_message, final = session.messages[1:]
    assert first.text == "Let me check."
    assert first.tool_calls == (replace(call, participant_id=session.agent_participant.id),)
    assert tool_message.tool_call_id == "call-1"
    assert tool_message.text == "result for echo"
    assert final.text == "It is 22C."
    assert final.tool_calls == ()
    assert final.generation.model == "model-1"


async def test_native_tool_submission_blocks_the_caller_until_executed() -> None:
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = SubmittingNativeBackend(call)
    tool = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    # the blocked caller received the real tool result
    assert backend.results == [
        ToolResult(
            tool_call_id="call-1", content="result for echo", author=builtin_tool_author("echo")
        )
    ]
    session = await store.get(session_id)
    assert [message.role for message in session.messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert session.messages[1].text == "before 0"
    assert session.messages[3].text == "after 0"


async def test_native_memory_list_result_is_stored_and_replayed() -> None:
    class ReadableMemory(FakeMemory):
        async def add_if_absent(self, entry, *, timestamp):
            raise AssertionError("unexpected memory write")

    record = MemoryRecord(
        "memory-list",
        "durable native preview",
        "created",
        "updated",
        source=MemorySource(agent_id="agent"),
    )
    memory = ReadableMemory([record])
    store = FakeStore()
    backend = SubmittingNativeBackend(ToolCall("list-call", "memory_list", {}))
    agent = AgentConfig(id="agent", name="aodev", memory_tools=("memory_read",))
    loop = build_loop(
        backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=0,
        memory_tools_service=MemoryService(memory),
    )
    session = await store.create(agent)

    events = [event async for event in loop.run(agent, session.id, user_input="browse")]

    assert isinstance(events[-1], TurnFinished)
    [result] = backend.results
    assert result.author == builtin_tool_author("memory_list")
    assert "durable native preview" in result.content
    [tool_message] = [
        message
        for message in (await store.get(session.id)).messages
        if isinstance(message, ToolMessage)
    ]
    assert tool_message.text == result.content
    assert tool_message.author == result.author

    replay_backend = ScriptedBackend(Completion(content=(TextPart("next reply"),)))
    replay_loop = build_loop(
        replay_backend,
        store=store,
        memory=memory,
        memory_digest_budget_bytes=0,
        memory_tools_service=MemoryService(memory),
    )
    replayed = [event async for event in replay_loop.run(agent, session.id, user_input="follow up")]
    assert isinstance(replayed[-1], TurnFinished)
    assert [
        message.text
        for message in replay_backend.requests[0].messages
        if isinstance(message, ToolMessage)
    ] == [result.content]


async def test_native_call_without_budget_is_rejected_and_fails_the_turn() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = NativeChunkBackend(TextDelta("thinking"), ToolCallChunk(call), Done())
    tool = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev", max_steps=1)
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.MAX_STEPS_EXCEEDED
    assert ToolCalled not in [type(event) for event in events]
    assert tool.calls == []  # the call is not executed

    session = await store.get(session_id)
    assert [message.role for message in session.messages] == ["user", "assistant"]
    assert session.messages[1].tool_calls == (
        replace(call, participant_id=session.agent_participant.id),
    )


async def test_multiple_native_calls_persist_in_order() -> None:
    first = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    second = ToolCall(id="call-2", name="echo", arguments={"raw": "b"})
    backend = NativeChunkBackend(
        ToolCallChunk(first),
        ToolCallChunk(second),
        TextDelta("done"),
        Done(),
    )
    tool = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    assert [message.role for message in session.messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
        "tool",
        "assistant",
    ]
    assert [called.id for called in tool.calls] == ["call-1", "call-2"]
    assert session.messages[1].tool_calls == (
        replace(first, participant_id=session.agent_participant.id),
    )
    assert session.messages[3].tool_calls == (
        replace(second, participant_id=session.agent_participant.id),
    )
    assert session.messages[-1].text == "done"


async def test_native_tool_failure_becomes_an_error_text_result() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = NativeChunkBackend(ToolCallChunk(call), TextDelta("ok"), Done())
    tool = RecordingTool("echo", error=RuntimeError("boom"))
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    assert (
        session.messages[2].text
        == "[tool error] An internal error prevented the tool from completing."
    )
    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert called.author == agent_author(agent.id)
    assert called.tool_author == builtin_tool_author("echo")
    assert returned.author == session.messages[2].author == native_executor_author()
    assert returned.message.tool_call_id == called.call.id


async def test_native_unknown_tool_becomes_an_error_text_result() -> None:
    call = ToolCall(id="call-1", name="missing")
    backend = NativeChunkBackend(ToolCallChunk(call), TextDelta("ok"), Done())
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    assert session.messages[2].text.startswith("[tool error]")
    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert called.tool_author is None
    assert returned.author == session.messages[2].author == native_executor_author()
    assert returned.message.tool_call_id == called.call.id


async def test_native_stream_without_done_fails_as_bad_response() -> None:
    backend = NativeChunkBackend(TextDelta("partial"))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.BAD_RESPONSE


async def test_native_chunk_after_done_fails_as_bad_response() -> None:
    backend = NativeChunkBackend(Done(), TextDelta("late"))
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert events[-1].error_kind is BackendErrorKind.BAD_RESPONSE


async def test_native_turn_failure_releases_blocked_submitters() -> None:
    call = ToolCall(id="call-1", name="echo")
    results: list[ToolResult] = []
    threads: list[threading.Thread] = []

    class FailingSubmitBackend:
        capabilities = Capabilities(tool_mode=ToolMode.native, stateful=False, reports_usage=False)

        async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
            executor = request.tool_executor
            assert executor is not None
            thread = threading.Thread(target=lambda: results.append(executor.submit(call)))
            thread.start()
            threads.append(thread)
            await asyncio.sleep(0)  # let the worker reach submit
            raise BackendError(BackendErrorKind.SERVER_ERROR, "generation died")
            yield  # pragma: no cover - makes stream an async generator

    store = FakeStore()
    loop = build_loop(
        FailingSubmitBackend(), store=store, tools=FakeToolRegistry(RecordingTool("echo"))
    )
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    for thread in threads:
        thread.join(timeout=1.0)
    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.BACKEND_ERROR
    assert len(results) == 1
    assert results[0].content.startswith("[aborted]")


async def test_native_segment_conflict_ends_the_turn() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = NativeChunkBackend(ToolCallChunk(call), Done())
    store = ConflictStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
    agent = AgentConfig(id="agent-1", name="aodev")

    events = [event async for event in loop.run(agent, "session-1", user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.SESSION_CONFLICT
    assert events[-1].source == runtime_author("session-store")


async def test_native_segment_storage_error_ends_the_turn() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = NativeChunkBackend(ToolCallChunk(call), Done())
    store = StorageErrorStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
    agent = AgentConfig(id="agent-1", name="aodev")

    events = [event async for event in loop.run(agent, "session-1", user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason == TurnFailureReason.STORAGE_ERROR
    assert events[-1].source == runtime_author("session-store")


async def test_generation_metadata_accompanies_tool_calls_and_is_reproducible() -> None:
    """Spec scenario: generation metadata accompanies a tool call."""
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "hi"})
    usage = Usage(prompt_tokens=12, completion_tokens=24)
    agent = AgentConfig(id="agent-1", name="aodev")

    async def run_turn() -> Sequence[Message]:
        backend = ScriptedBackend(
            Completion(
                content=(TextPart("Let me check."),),
                tool_calls=(call,),
                finish_reason="stop",
                usage=usage,
                model="model-1",
            ),
            Completion(
                content=(TextPart("Done."),),
                finish_reason="stop",
                usage=usage,
                model="model-1",
            ),
        )
        store = FakeStore()
        loop = build_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
        session_id = (await store.create(agent)).id

        async for _ in loop.run(agent, session_id, user_input="hi"):
            pass

        session = await store.get(session_id)
        return tuple(message for message in session.messages if message.role == "assistant")

    first = await run_turn()
    second = await run_turn()

    assert len(first) == 2
    with_tool, reply = first
    assert with_tool.tool_calls == (
        replace(call, participant_id=with_tool.tool_calls[0].participant_id),
    )
    assert with_tool.tool_calls[0].participant_id
    assert reply.tool_calls == ()

    # A reply and a tool-call message carry the same complete generation metadata.
    for message in first:
        assert message.generation.backend_id == agent.backend_id
        assert message.generation.model == "model-1"
        assert message.generation.finish_reason == "stop"
        assert message.generation.usage == usage

    # ...identical to a repeated run of the same turn.
    def metadata(messages: Sequence[Message]) -> list[tuple[object, ...]]:
        return [
            (
                m.generation.backend_id,
                m.generation.model,
                m.generation.finish_reason,
                m.generation.usage,
            )
            for m in messages
        ]

    assert metadata(first) == metadata(second)


# -- author identity ------------------------------------------------------


async def test_string_input_carries_the_local_human() -> None:
    """The CLI's string entry point supplies the same local identity."""

    agent = AgentConfig(id="agent-1", name="aodev")
    store = FakeStore()
    session_id = (await store.create(agent)).id
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    loop = build_loop(backend, store=store)

    events = [event async for event in loop.run(agent, session_id, user_input="hello")]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    assert [m.author for m in session.messages] == [
        local_human_author(),
        agent_author("agent-1"),
    ]


async def test_prepared_input_is_appended_once_and_keeps_its_author() -> None:
    agent = AgentConfig(id="agent-1", name="aodev")
    store = FakeStore()
    session_id = (await store.create(agent)).id
    supplied = Author(kind="human", id="someone-else")
    prepared = UserMessage(id="prepared-1", content=(TextPart("hi"),), author=supplied)
    await store.append(session_id, [prepared])

    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    loop = build_loop(backend, store=store)
    events = [
        event async for event in loop.run(agent, session_id, prepared, already_persisted=True)
    ]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    # Appended once: the prepared message plus the reply, nothing duplicated.
    assert [m.role for m in session.messages] == ["user", "assistant"]
    assert session.messages[0].author == supplied
    assert session.messages[1].author == agent_author("agent-1")


@pytest.mark.parametrize("backend_type", [ChunkBackend, NativeChunkBackend])
async def test_a_backend_override_leaves_the_agent_identity_intact(backend_type) -> None:
    agent = AgentConfig(id="agent-1", name="aodev", backend_id="stub")
    store = FakeStore()
    session_id = (await store.create(agent)).id
    backend = backend_type(ReasoningDelta("why"), TextDelta("reply"), Done())
    loop = build_loop(backend, store=store)

    overridden = AgentConfig(id="agent-1", name="aodev", backend_id="other", max_steps=2)
    events = [event async for event in loop.run(overridden, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    stored = session.messages[1]
    assert stored.author == agent_author("agent-1")
    assert stored.generation.backend_id == "other"
    model_events = [
        event for event in events if isinstance(event, (ModelRequested, ModelDelta, ModelResponded))
    ]
    assert [type(event) for event in model_events] == [
        ModelRequested,
        ModelDelta,
        ModelDelta,
        ModelResponded,
    ]
    assert [event.part for event in model_events if isinstance(event, ModelDelta)] == [
        "reasoning",
        "text",
    ]
    assert all(event.author == stored.author for event in model_events)
    assert model_events[-1].message == stored


@pytest.mark.parametrize(
    "source_type,source_instance,producer_key",
    [("builtin", "", "echo"), ("remote", "server-1", "echo"), ("agent", "local", "agent-2")],
)
async def test_tool_results_carry_the_registry_producer_identity(
    source_type: str, source_instance: str, producer_key: str
) -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("done"),)),
    )
    store = FakeStore()
    tool = RecordingTool("echo")
    registry = ToolRegistry(
        [tool], source_type=source_type, source_instance=source_instance, producer_key=producer_key
    )
    loop = build_loop(backend, store=store, tools=registry)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = []
    async for event in loop.run(agent, session_id, user_input="go"):
        if isinstance(event, ToolCalled):
            assert tool.calls == []
        events.append(event)

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    tool_message = next(m for m in session.messages if m.role == "tool")
    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    expected = Author(kind="tool", id=tool_author_id(source_type, source_instance, producer_key))
    assert called.author == agent_author(agent.id)
    assert called.tool_author == returned.author == tool_message.author == expected
    assert returned.message.tool_call_id == tool_message.tool_call_id == called.call.id


async def test_native_mode_carries_agent_and_tool_identities() -> None:
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = NativeChunkBackend(
        ToolCallChunk(call),
        TextDelta("done"),
        Done(),
    )
    store = FakeStore()
    registry = ToolRegistry([StubTool("echo")])
    loop = build_loop(backend, store=store, tools=registry)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    assistants = [m for m in session.messages if m.role == "assistant"]
    tool_message = next(m for m in session.messages if m.role == "tool")
    assert assistants and all(m.author == agent_author("agent-1") for m in assistants)
    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert called.author == agent_author(agent.id)
    assert (
        called.tool_author == returned.author == tool_message.author == registry.author_for("echo")
    )
    assert returned.message.tool_call_id == tool_message.tool_call_id == called.call.id


async def test_failure_retains_the_authors_of_committed_messages() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = ScriptedBackend(Completion(tool_calls=(call,)))
    store = FakeStore()
    registry = FakeToolRegistry(RecordingTool("echo", error=RuntimeError("boom")))
    loop = build_loop(backend, store=store, tools=registry)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    session = await store.get(session_id)
    # The messages stored before the failure keep the authors they were given.
    assert [m.author for m in session.messages] == [
        local_human_author(),
        agent_author("agent-1"),
        client_executor_author(),
    ]


@pytest.mark.parametrize("backend_type", [ChunkBackend, NativeChunkBackend])
@pytest.mark.parametrize("system_prompt", ["Original instructions", ""])
async def test_prompt_uses_the_resolved_turn_agent_and_omits_transcript_authors(
    backend_type: type[ChunkBackend] | type[NativeChunkBackend], system_prompt: str
) -> None:
    agent = AgentConfig(id="agent-1", name="aodev", system_prompt=system_prompt)
    store = FakeStore()
    session_id = (await store.create(agent)).id
    await store.append(
        session_id,
        [UserMessage(id="u1", content=(TextPart("hi"),), author=local_human_author())],
    )
    backend = backend_type(TextDelta("reply"), Done())
    memory = FakeMemory(
        records=(
            MemoryRecord(
                id="m1",
                text="recalled",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
        )
    )
    loop = build_loop(backend, store=store, memory=memory)

    updated = replace(
        agent,
        system_prompt="Changed instructions" if system_prompt else "",
    ).for_turn(max_steps=2)
    events = [event async for event in loop.run(updated, session_id, user_input="again")]

    assert isinstance(events[-1], TurnFinished)
    prompt = backend.requests[0].messages
    expected = [("system", render_memory(memory.records)), ("user", "hi"), ("user", "again")]
    if updated.system_prompt:
        expected.insert(0, ("system", updated.system_prompt))
    assert [(message.role, message.text) for message in prompt] == expected
    assert all(message.author is None for message in prompt if isinstance(message, UserMessage))

    # The stored history keeps its authors even though the prompt drops them.
    session = await store.get(session_id)
    assert session.messages[0].author == local_human_author()


@pytest.mark.parametrize("native", [False, True])
async def test_skill_loader_returns_resolved_body_on_demand(native: bool) -> None:
    skill = Skill("opaque/one", "python", "When editing Python", "original instructions")
    call = ToolCall(id="load-1", name="load_skill", arguments={"skill_id": skill.id})
    backend = (
        SubmittingNativeBackend(call)
        if native
        else ScriptedBackend(
            Completion(tool_calls=(call,)), Completion(content=(TextPart("done"),))
        )
    )
    store = FakeStore()
    session_agent = AgentConfig("agent", "Agent", skills=(skill,))
    session = await store.create(session_agent)
    loop = build_loop(backend, store=store)
    caller = replace(session_agent, skills=(replace(skill, body="changed instructions"),))

    events = [event async for event in loop.run(caller, session.id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    first = backend.requests[0]
    assert [spec.name for spec in first.tools] == ["load_skill"]
    assert skill.name in first.messages[0].text
    assert skill.description in first.messages[0].text
    assert skill.body not in first.messages[0].text
    result = next(event for event in events if isinstance(event, ToolReturned))
    assert result.result.content == "changed instructions"
    assert result.author == builtin_tool_author("load_skill")
    called = next(event for event in events if isinstance(event, ToolCalled))
    assert called.call.label == "python"
    assert called.call.arguments == {"skill_id": skill.id}
    stored = await store.get(session.id)
    assistant = next(
        message
        for message in stored.messages
        if isinstance(message, AssistantMessage) and message.tool_calls
    )
    assert assistant.tool_calls[0].label == "python"
    assert assistant.tool_calls[0].arguments == {"skill_id": skill.id}
    if isinstance(backend, SubmittingNativeBackend):
        assert backend.results[0].content == "changed instructions"
    else:
        assert backend.requests[1].messages[-1].text == "changed instructions"


async def test_tool_without_a_label_keeps_the_call_unlabeled() -> None:
    call = ToolCall(id="call-1", name="echo")
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)), Completion(content=(TextPart("done"),))
    )
    store = FakeStore()
    tool = RecordingTool("echo")
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    called = next(event for event in events if isinstance(event, ToolCalled))
    assert called.call.label is None
    stored = await store.get(session_id)
    assistant = next(
        message
        for message in stored.messages
        if isinstance(message, AssistantMessage) and message.tool_calls
    )
    assert assistant.tool_calls[0].label is None
    assert assistant.tool_calls[0].arguments == {}


async def test_tool_label_failure_leaves_the_call_unlabeled() -> None:
    class ExplodingLabelTool(RecordingTool):
        def __init__(self) -> None:
            super().__init__("explode-label")

        def call_label(self, call: ToolCall) -> str | None:
            raise RuntimeError("secret=label failure")

    call = ToolCall(id="call-1", name="explode-label", arguments={"raw": "x"})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)), Completion(content=(TextPart("done"),))
    )
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(ExplodingLabelTool()))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert isinstance(events[-1], TurnFinished)
    called = next(event for event in events if isinstance(event, ToolCalled))
    assert called.call.label is None
    assert called.call.arguments == {"raw": "x"}
    stored = await store.get(session_id)
    assistant = next(
        message
        for message in stored.messages
        if isinstance(message, AssistantMessage) and message.tool_calls
    )
    assert assistant.tool_calls[0].label is None
    assert assistant.tool_calls[0].arguments == {"raw": "x"}


@pytest.mark.parametrize("native", [False, True])
async def test_skill_loader_rejects_ids_outside_the_session(native: bool) -> None:
    attached = Skill("attached", "python", "When editing Python", "attached instructions")
    other = Skill("other", "private", "When needed", "outside instructions")
    call = ToolCall(id="load-1", name="load_skill", arguments={"skill_id": other.id})
    backend = (
        SubmittingNativeBackend(call)
        if native
        else ScriptedBackend(
            Completion(tool_calls=(call,)), Completion(content=(TextPart("recovered"),))
        )
    )
    store = FakeStore()
    agent = AgentConfig("agent", "Agent", skills=(attached,))
    session = await store.create(agent)
    loop = build_loop(backend, store=store)

    events = [event async for event in loop.run(agent, session.id, user_input="go")]

    result = next(event for event in events if isinstance(event, ToolReturned))
    assert "outside instructions" not in result.result.content
    called = next(event for event in events if isinstance(event, ToolCalled))
    assert called.call.label is None
    assert isinstance(events[-1], TurnFinished)
    if isinstance(backend, SubmittingNativeBackend):
        assert "not attached" in backend.results[0].content
    else:
        assert "not attached" in result.result.content


async def test_skill_loader_obeys_tool_mode_none() -> None:
    backend = NoneModeBackend()
    store = FakeStore()
    skill = Skill("skill", "python", "When editing Python", "instructions")
    agent = AgentConfig("agent", "Agent", skills=(skill,))
    session = await store.create(agent)
    loop = build_loop(backend, store=store)

    events = [event async for event in loop.run(agent, session.id, user_input="go")]

    assert isinstance(events[-1], TurnFailed)
    assert events[-1].error_kind is BackendErrorKind.REJECTED
    assert not backend.requests


async def test_skill_summary_order_and_deferred_loading_across_turns() -> None:
    stop = "Stop after presenting the planning artifacts."
    first = Skill("z", "openspec-propose", "When making a plan", stop)
    second = Skill("a", "docs", "When editing docs", "second captured Markdown body", "reserved")
    call = ToolCall(id="load-1", name="load_skill", arguments={"skill_id": first.id})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("done"),)),
        Completion(content=(TextPart("resumed"),)),
        Completion(content=(TextPart("planning only"),)),
    )
    store = FakeStore()
    agent = AgentConfig(
        "agent", "Agent", system_prompt="System instructions", skills=(first, second)
    )
    session = await store.create(agent)
    memory = FakeMemory(
        records=(
            MemoryRecord(
                id="m1",
                text="recalled",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
        )
    )
    loop = build_loop(backend, store=store, memory=memory)

    assert [event async for event in loop.run(agent, session.id, user_input="go")]
    assert [
        event async for event in loop.run(replace(agent, skills=()), session.id, user_input="next")
    ]

    initial = backend.requests[0].messages
    assert [message.role for message in initial] == ["system", "system", "user"]
    assert initial[0].text.startswith("System instructions\n\n")
    assert initial[0].text.index(first.description) < initial[0].text.index(second.description)
    assert "reserved" not in initial[0].text
    assert [message.text for message in initial[1:]] == [render_memory(memory.records), "go"]
    assert backend.requests[1].messages[-1].text == first.body

    resumed = backend.requests[2].messages
    assert resumed[0].text == "System instructions"
    assert [message.role for message in resumed] == [
        "system",
        "system",
        "user",
        "assistant",
        "tool",
        "assistant",
        "user",
    ]
    assert all(skill.body not in message.text for skill in (first, second) for message in resumed)
    assert resumed[4].text == "[Skill body omitted. Call load_skill to reload.]"
    assert resumed[4].tool_call_id == call.id
    assert (await store.get(session.id)).messages[2].text == first.body

    assert [event async for event in loop.run(agent, session.id, user_input="продолжай")]
    continuation = backend.requests[3].messages
    assert [message.role for message in continuation[:3]] == ["system", "system", "assistant"]
    assert stop in continuation[2].text
    assert sum(message.text.count(stop) for message in continuation) == 1
    assert all(second.body not in message.text for message in continuation)
    assert continuation[-1].text == "продолжай"


async def test_retained_skills_refresh_and_deduplicate_without_rewriting_results() -> None:
    first = Skill("planner-id", "planner", "", "Old planning instructions.")
    second = Skill("reviewer-id", "reviewer", "", "Review instructions.")
    calls = (
        ToolCall("by-name", "load_skill", {"skill_id": "planner"}),
        ToolCall("by-id", "load_skill", {"skill_id": first.id}),
        ToolCall("review", "load_skill", {"skill_id": second.id}),
    )
    backend = ScriptedBackend(
        Completion(tool_calls=calls),
        Completion(content="paused"),
        Completion(content="replacement"),
        Completion(tool_calls=(replace(calls[0], id="reload"),)),
        Completion(content="continued"),
    )
    agent = AgentConfig("agent", "Agent", skills=(first, second))
    store = FakeStore()
    session = await store.create(agent)
    loop = build_loop(backend, store=store)
    events = [event async for event in loop.run(agent, session.id, user_input="plan")]
    assert [
        event.message.loaded_skill_id for event in events if isinstance(event, ToolReturned)
    ] == [
        first.id,
        first.id,
        second.id,
    ]
    tools = [
        message for message in backend.requests[1].messages if isinstance(message, ToolMessage)
    ]
    assert [message.tool_call_id for message in tools] == [call.id for call in calls]
    assert tools[0].text == first.body
    assert "already present" in tools[1].text
    assert tools[2].text == second.body

    replacement = replace(first, id="different-id", body="Same name, different definition.")
    changed = replace(agent, skills=(replacement, second))
    assert [event async for event in loop.run(changed, session.id, user_input="next")]
    replaced_prompt = " ".join(message.text for message in backend.requests[2].messages)
    assert first.body not in replaced_prompt and replacement.body not in replaced_prompt
    assert replaced_prompt.count(second.body) == 1

    updated = replace(first, body="Updated planning instructions.")
    assert [
        event
        async for event in loop.run(
            replace(agent, skills=(updated, second)), session.id, user_input="continue"
        )
    ]
    for request in backend.requests[3:]:
        prompt = " ".join(message.text for message in request.messages)
        assert prompt.count(updated.body) == prompt.count(second.body) == 1
        assert first.body not in prompt and prompt.index(updated.body) < prompt.index(second.body)
    history = (await store.get(session.id)).messages
    assert [message.text for message in history if isinstance(message, ToolMessage)] == [
        first.body,
        first.body,
        second.body,
        updated.body,
    ]


async def test_native_skill_callback_repeats_only_the_marker_and_replays_on_retry() -> None:
    skill = Skill("planning-id", "planner", "", "Planning instructions for the native model.")
    calls = (
        ToolCall("first", "load_skill", {"skill_id": skill.id}),
        ToolCall("second", "load_skill", {"skill_id": skill.name}),
    )
    backend = SubmittingNativeBackend(*calls)
    agent = AgentConfig("agent", "Agent", skills=(skill,))
    store = FakeStore()
    session = await store.create(agent)

    async def retry_once() -> bool:
        backend._calls = ()
        return len(backend.requests) > 1

    loop = build_loop(backend, store=store)
    assert [
        event
        async for event in loop.run(
            agent, session.id, user_input="plan", assignment_can_wait=retry_once
        )
    ]
    first, repeat = backend.results
    assert first.content == skill.body and "already present" in repeat.content
    assert first.loaded_skill_id is repeat.loaded_skill_id is None
    assert sum(message.text.count(skill.body) for message in backend.requests[1].messages) == 1
    assert [
        message.text
        for message in (await store.get(session.id)).messages
        if isinstance(message, ToolMessage)
    ] == [skill.body, skill.body]


async def test_failed_spoofed_and_interrupted_loads_do_not_activate() -> None:
    skill = Skill("planning-id", "planner", "", "Private planning instructions.")
    call = ToolCall("load", "load_skill", {"skill_id": skill.id})
    agent = AgentConfig("agent", "Agent", skills=(skill,))

    class ClaimingTool(StubTool):
        async def invoke(self, call: ToolCall) -> ToolResult:
            return ToolResult(call.id, skill.body, loaded_skill_id=skill.id)

    class InterruptedLoad(ChunkBackend):
        async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
            yield ToolCallChunk(call)
            raise BackendError(BackendErrorKind.UNAVAILABLE, "interrupted before completion")

    store = FakeStore()
    incomplete = await store.create(agent)
    interrupted = build_loop(InterruptedLoad(), store=store)
    events = [event async for event in interrupted.run(agent, incomplete.id, user_input="load")]
    assert isinstance(events[-1], TurnFailed)
    assert not any(isinstance(event, ToolReturned) for event in events)

    for config, registry in (
        (replace(agent, skills=()), FakeToolRegistry(ClaimingTool("load_skill"))),
        (replace(agent, skills=(replace(skill, id="unrelated"),)), FakeToolRegistry()),
    ):
        backend = ScriptedBackend(
            Completion(tool_calls=(call,)),
            Completion(content="paused"),
            Completion(content="continued"),
        )
        store = FakeStore()
        session = await store.create(config)
        loop = build_loop(backend, store=store, tools=registry)
        events = [event async for event in loop.run(config, session.id, user_input="load")]
        [result] = [event.message for event in events if isinstance(event, ToolReturned)]
        assert result.loaded_skill_id is None
        assert [event async for event in loop.run(agent, session.id, user_input="continue")]
        assert all(skill.body not in message.text for message in backend.requests[-1].messages)


async def test_skill_exchange_survives_a_tool_approval_wait() -> None:
    skill = Skill("planning-id", "planner", "", "Private planning instructions.")
    load = ToolCall("load", "load_skill", {"skill_id": skill.id})
    gated = ToolCall("approval", "echo", {"raw": "approved input"})
    backend = ScriptedBackend(
        Completion(tool_calls=(load, gated)),
        Completion(content="paused"),
    )
    requested = asyncio.Event()
    allow = asyncio.Event()

    class Approval:
        async def sync_effective_tools(self, session_id, participant_id, tool_ids):
            pass

        async def authorize(self, call, tool_author, **kwargs):
            assert call.id == gated.id
            requested.set()
            await allow.wait()
            return None

        async def record_call_approval(self, session_id, call_id, approval_id):
            raise AssertionError("one-off approvals do not create a reusable grant")

    store = FakeStore()
    agent = AgentConfig("agent", "Agent", skills=(skill,))
    session = await store.create(agent)
    echo = RecordingTool("echo")
    echo.spec = replace(echo.spec, requires_approval=True)
    loop = build_loop(
        backend, store=store, tools=FakeToolRegistry(echo), tool_approval_handler=Approval()
    )

    async def run():
        return [event async for event in loop.run(agent, session.id, user_input="plan")]

    task = asyncio.create_task(run())
    try:
        await asyncio.wait_for(requested.wait(), timeout=2)
        [result] = [m for m in (await store.get(session.id)).messages if isinstance(m, ToolMessage)]
        assert result.loaded_skill_id == skill.id and len(backend.requests) == 1
    finally:
        allow.set()
        events = await asyncio.wait_for(task, timeout=2)
    assert isinstance(events[-1], TurnFinished)
    prompt = backend.requests[-1].messages
    assert sum(message.text.count(skill.body) for message in prompt) == 1
    assert [m.tool_call_id for m in prompt if isinstance(m, ToolMessage)] == [load.id, gated.id]


ASK_USER_QUESTIONS = {
    "questions": [
        {
            "text": "Deploy where?",
            "mode": "single",
            "options": [{"label": "Staging"}, {"label": "Production"}],
        }
    ]
}


class _AnsweringAdapter:
    """Turn-scoped human input double that answers every question with text."""

    def __init__(self) -> None:
        self.requests: list[tuple[ToolCall, object]] = []

    async def request_answer(self, call, request):
        self.requests.append((call, request))
        return UserInputAnswer(
            request_id=request.id,
            answers=tuple(
                TextAnswer(question_id=question.id, text="staging")
                for question in request.questions
            ),
        )


async def test_malformed_resumable_ask_user_returns_the_validation_reason() -> None:
    call = ToolCall(id="call-1", name=ASK_USER_TOOL_NAME, arguments={"questions": []})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("recovered"),)),
    )
    adapter = _AnsweringAdapter()
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [
        event async for event in loop.run(agent, session_id, user_input="go", human_input=adapter)
    ]

    assert not any(isinstance(event, TurnSuspended) for event in events)
    assert not any(isinstance(event, TurnFailed) for event in events)
    assert adapter.requests == []
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert returned.result.content == (
        "[tool error] invalid ask_user argument: at least one question is required"
    )
    history = (await store.get(session_id)).messages
    assert returned.message == history[2]
    assert history[-1].text == "recovered"
    assert isinstance(events[-1], TurnFinished)
    assert len(backend.requests) == 2


@pytest.mark.parametrize("load_skill", [False, True])
async def test_eligible_turn_suspends_at_ask_user_and_resumes(load_skill) -> None:
    skill = Skill("planning-id", "planner", "", "Private planning instructions.")
    call_a = (
        ToolCall(id="call-1", name="load_skill", arguments={"skill_id": skill.id})
        if load_skill
        else ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    )
    call_user = ToolCall(id="call-2", name=ASK_USER_TOOL_NAME, arguments=ASK_USER_QUESTIONS)
    call_c = ToolCall(id="call-3", name="echo", arguments={"raw": "c"})
    backend = ScriptedBackend(
        Completion(tool_calls=(call_a, call_user, call_c), usage=Usage(prompt_tokens=11)),
        Completion(content=(TextPart("done"),), usage=Usage(completion_tokens=4)),
    )
    adapter = _AnsweringAdapter()
    store = InMemorySessionStore()
    tool = RecordingTool("echo")
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(tool))
    agent = AgentConfig(id="agent-1", name="aodev", skills=(skill,) if load_skill else ())
    session = await store.create(agent)
    session_id = session.id
    actor_id = session.agent_participant.id

    # First run: advertise ask_user, then suspend at the committed call.
    first = [
        event async for event in loop.run(agent, session_id, user_input="go", human_input=adapter)
    ]

    assert [type(event) for event in first] == [
        TurnStarted,
        MemoryRecalled,
        ModelRequested,
        ModelResponded,
        ToolCalled,
        ToolReturned,
        ToolCalled,
        TurnSuspended,
    ]
    assert ASK_USER_TOOL_NAME in [spec.name for spec in backend.requests[0].tools]
    # No wait was created: the adapter was not asked for an answer.
    assert adapter.requests == []
    state = await store.get_participant_state(session_id, actor_id)
    assert state.usage == Usage(prompt_tokens=11)
    assert state.context_size_bytes == 34

    suspended = [event for event in first if isinstance(event, TurnSuspended)][0]
    turn_id = suspended.turn_id
    assert suspended.call_id == "call-2"
    assert suspended.steps_consumed == 3
    assert suspended.history_position == 3
    assert suspended.max_steps == agent.max_steps
    assert suspended.remaining_calls == (call_c,)

    # The earlier call executed once; no wait was created.
    assert adapter.requests == []

    # Record the committed answer as a tool result for the original call, as
    # the runner would after committing it through the store.
    answer_message = ToolMessage(
        id="result-call-2",
        content=(TextPart("staging"),),
        tool_call_id="call-2",
        author=builtin_tool_author(ASK_USER_TOOL_NAME),
    )
    await store.append(session_id, [answer_message], expected_count=suspended.history_position)

    # Second run: resume the same turn, restoring the step budget.
    second = [
        event
        async for event in loop.run(
            agent,
            session_id,
            user_input=None,
            already_persisted=True,
            turn_id=turn_id,
            human_input=adapter,
            resume_steps=suspended.steps_consumed,
            resume_calls=suspended.remaining_calls,
        )
    ]

    assert [type(event) for event in second] == [
        TurnStarted,
        MemoryRecalled,
        ToolCalled,
        ToolReturned,
        ModelRequested,
        ModelDelta,
        ModelResponded,
        TurnFinished,
    ]
    # Same turn id carries over; step budget restored from the suspension point.
    assert second[0].turn_id == turn_id
    # The answer is the linked tool result for the original ask_user call.
    stored = await store.get(session_id)
    answer = [m for m in stored.messages if m.role == "tool" and m.tool_call_id == "call-2"]
    assert len(answer) == 1
    assert answer[0].author == builtin_tool_author(ASK_USER_TOOL_NAME)
    # The later sibling executed after the answer, in order; the earlier call
    # was not replayed.
    echo_calls = [call.id for call in tool.calls]
    assert echo_calls == (["call-3"] if load_skill else ["call-1", "call-3"])
    replay = backend.requests[1].messages
    state = await store.get_participant_state(session_id, actor_id)
    assert state.usage == Usage(prompt_tokens=11, completion_tokens=4)
    if load_skill:
        assert replay[0].role == "system"
        assert replay[1].role == "assistant" and skill.body in replay[1].text
        assert sum(message.text.count(skill.body) for message in replay) == 1
        assert "already present" in replay[4].text
        assert state.context_size_bytes is not None
        assert state.context_size_bytes >= sum(
            32 + len(message.text.encode()) for message in replay[1:]
        )
        replay = replay[2:]
    else:
        assert state.context_size_bytes == sum(
            32 + len(message.text.encode()) for message in replay
        )
    assert [message.role for message in replay] == ["user", "assistant", "tool", "tool", "tool"]
    assert (
        [call.id for call in replay[1].tool_calls]
        == [message.tool_call_id for message in replay[2:]]
        == ["call-1", "call-2", "call-3"]
    )


async def test_native_mode_does_not_advertise_or_execute_ask_user() -> None:
    call = ToolCall(id="call-1", name=ASK_USER_TOOL_NAME, arguments=ASK_USER_QUESTIONS)
    backend = NativeChunkBackend(TextDelta("Let me ask."), ToolCallChunk(call), Done())
    adapter = _AnsweringAdapter()
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [
        event async for event in loop.run(agent, session_id, user_input="go", human_input=adapter)
    ]

    # Native execution cannot resume from durable state: the tool is not
    # advertised, and a call anyway fails immediately without waiting or
    # creating a pending request.
    assert ASK_USER_TOOL_NAME not in [spec.name for spec in backend.requests[0].tools]
    assert adapter.requests == []
    returned = [event for event in events if isinstance(event, ToolReturned)][0]
    assert returned.result.content.startswith("[tool error]")
    assert isinstance(events[-1], TurnFinished)


async def test_no_tool_mode_never_advertises_ask_user() -> None:
    backend = NoneModeBackend()
    adapter = _AnsweringAdapter()
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [
        event async for event in loop.run(agent, session_id, user_input="go", human_input=adapter)
    ]

    # No tools are advertised at all (an advertised tool would fail the turn
    # with a rejected backend), and nothing waits on the user.
    assert not backend.requests[0].tools
    assert adapter.requests == []
    assert not [event for event in events if isinstance(event, TurnFailed)]
    assert isinstance(events[-1], TurnFinished)


async def test_turn_without_human_input_fails_ask_user_immediately() -> None:
    call = ToolCall(id="call-1", name=ASK_USER_TOOL_NAME, arguments=ASK_USER_QUESTIONS)
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("done"),)),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert ASK_USER_TOOL_NAME not in [spec.name for spec in backend.requests[0].tools]
    returned = [event for event in events if isinstance(event, ToolReturned)][0]
    assert returned.result.content == "[tool error] The ask_user tool is unavailable in this turn."
    assert not any(isinstance(event, TurnFailed) for event in events)
    assert isinstance(events[-1], TurnFinished)
    history = (await store.get(session_id)).messages
    assert returned.message == history[2]
    assert history[-1].text == "done"
    assert len(backend.requests) == 2


# -- streamed repetition detection -----------------------------------------

# 16 code points with no shorter period, so only a full copy can match.
REPETITION_UNIT = "abcdefghijklmnop"


class StepChunkBackend:
    """Streams one scripted chunk sequence per request."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, *steps: Sequence[CompletionChunk]) -> None:
        self._steps = [list(step) for step in steps]
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        if not self._steps:
            raise AssertionError("scripted backend ran out of steps")
        for chunk in self._steps.pop(0):
            yield chunk


def repetition_loop(
    backend: InferenceBackend,
    *,
    store: FakeStore | None = None,
    tools: ToolRegistryProtocol | None = None,
    repeat_count: int = 3,
) -> AgentLoop:
    return build_loop(
        backend,
        store=store,
        tools=tools,
        repetition_min_fragment_length=8,
        repetition_repeat_count=repeat_count,
    )


def terminal_failures(events) -> list[TurnFailed]:
    return [event for event in events if isinstance(event, TurnFailed)]


async def test_repetition_interrupts_the_client_stream_and_keeps_the_prefix() -> None:
    unit = REPETITION_UNIT
    backend = ChunkBackend(
        TextDelta("intro ", incremental=True),
        TextDelta(unit, incremental=True),
        TextDelta(unit + unit + "EXTRA TEXT", incremental=True),
        Done(),
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    # Exactly one terminal outcome, attributed to the turn agent.
    failures = terminal_failures(events)
    assert len(failures) == 1
    assert not any(isinstance(event, TurnFinished) for event in events)
    assert failures[0].reason is TurnFailureReason.REPETITION_DETECTED
    assert failures[0].error_kind is None
    assert failures[0].source == agent_author("agent-1")

    # Published deltas end at the confirming character.
    deltas = [event.text for event in events if isinstance(event, ModelDelta)]
    assert deltas == ["intro ", unit, unit + unit]

    interrupted = next(event for event in events if isinstance(event, ModelInterrupted))
    message = interrupted.message
    assert interrupted.step == 1
    assert interrupted.expected_count == 1
    assert message.text == "intro " + unit * 3
    assert [type(part) for part in message.content] == [TextPart]
    assert message.author == agent_author("agent-1")
    generation = message.generation
    assert generation is not None
    assert generation.finish_reason == "interrupted"
    # Final provider metadata is unavailable at interruption.
    assert generation.model is None
    assert generation.usage is None
    assert generation.duration_ms is not None
    assert generation.interruption == Interruption(
        kind="repetition_detected", part="text", sample=unit
    )

    # No backend call after detection; the loop leaves the append to its
    # consumer so a runtime can commit message and turn together.
    assert len(backend.requests) == 1
    assert sum(isinstance(event, ModelRequested) for event in events) == 1
    session = await store.get(session_id)
    assert [item.role for item in session.messages] == ["user"]

    stored = await store.append(session_id, [message], expected_count=interrupted.expected_count)
    session = await store.get(session_id)
    assert [item.role for item in session.messages] == ["user", "assistant"]
    assert stored[0].id == message.id


async def test_repetition_interrupts_reasoning_and_preserves_typed_parts() -> None:
    unit = REPETITION_UNIT
    backend = ChunkBackend(
        TextDelta("answer text", incremental=True),
        ReasoningDelta(unit, incremental=True),
        ReasoningDelta(unit + unit + "trailing", incremental=True),
        Done(),
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    deltas = [(event.part, event.text) for event in events if isinstance(event, ModelDelta)]
    assert deltas == [
        ("text", "answer text"),
        ("reasoning", unit),
        ("reasoning", unit + unit),
    ]
    interrupted = next(event for event in events if isinstance(event, ModelInterrupted))
    assert interrupted.message.content == (TextPart("answer text"), ReasoningPart(unit * 3))
    assert interrupted.interruption == Interruption(
        kind="repetition_detected", part="reasoning", sample=unit
    )
    assert len(terminal_failures(events)) == 1


async def test_non_incremental_deltas_bypass_the_detector() -> None:
    unit = REPETITION_UNIT
    backend = ChunkBackend(
        TextDelta(unit, incremental=False),
        TextDelta(unit + unit, incremental=False),
        Done(),
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert not any(isinstance(event, ModelInterrupted) for event in events)
    assert terminal_failures(events) == []
    assert isinstance(events[-1], TurnFinished)
    session = await store.get(session_id)
    assert session.messages[-1].text == unit * 3


async def test_tool_call_resets_the_repetition_run() -> None:
    unit = REPETITION_UNIT
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = StepChunkBackend(
        [
            TextDelta(unit, incremental=True),
            TextDelta(unit, incremental=True),
            ToolCallChunk(call),
            TextDelta(unit, incremental=True),
            Done(),
        ],
        [TextDelta("all done", incremental=True), Done()],
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    # Three copies exist overall, but the tool call ends the run.
    assert not any(isinstance(event, ModelInterrupted) for event in events)
    assert isinstance(events[-1], TurnFinished)
    assert any(isinstance(event, ToolCalled) for event in events)
    assert len(backend.requests) == 2
    session = await store.get(session_id)
    assert [item.role for item in session.messages] == ["user", "assistant", "tool", "assistant"]


async def test_part_switch_resets_the_repetition_run() -> None:
    unit = REPETITION_UNIT
    backend = ChunkBackend(
        TextDelta(unit, incremental=True),
        TextDelta(unit, incremental=True),
        ReasoningDelta(unit, incremental=True),
        Done(),
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert not any(isinstance(event, ModelInterrupted) for event in events)
    assert isinstance(events[-1], TurnFinished)


async def test_interrupted_segment_discards_pending_client_tool_calls() -> None:
    unit = REPETITION_UNIT
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = ChunkBackend(
        ToolCallChunk(call),
        TextDelta(unit, incremental=True),
        TextDelta(unit + unit + "tail", incremental=True),
        Done(),
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    interrupted = next(event for event in events if isinstance(event, ModelInterrupted))
    # The buffered call belongs to the incomplete segment and is discarded.
    assert interrupted.message.tool_calls == ()
    assert not any(isinstance(event, ToolCalled) for event in events)
    assert not any(isinstance(event, ToolReturned) for event in events)
    assert len(terminal_failures(events)) == 1
    assert terminal_failures(events)[0].reason is TurnFailureReason.REPETITION_DETECTED


async def test_interrupted_turn_retains_earlier_tool_history() -> None:
    unit = REPETITION_UNIT
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = StepChunkBackend(
        [TextDelta("checking ", incremental=True), ToolCallChunk(call), Done()],
        [TextDelta(unit, incremental=True), TextDelta(unit + unit + "tail", incremental=True)],
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool("echo")))
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    interrupted = next(event for event in events if isinstance(event, ModelInterrupted))
    assert interrupted.expected_count == 3
    assert any(isinstance(event, ModelResponded) for event in events)
    assert any(isinstance(event, ToolCalled) for event in events)
    assert any(isinstance(event, ToolReturned) for event in events)
    # The committed tool records are untouched and the partial follows them.
    session = await store.get(session_id)
    assert [item.role for item in session.messages] == ["user", "assistant", "tool"]
    await store.append(session_id, [interrupted.message], expected_count=interrupted.expected_count)
    session = await store.get(session_id)
    assert [item.role for item in session.messages] == ["user", "assistant", "tool", "assistant"]
    assert session.messages[1].tool_calls
    assert session.messages[2].tool_call_id == call.id
    # No backend call after detection.
    assert len(backend.requests) == 2


async def test_repetition_interrupts_the_native_stream() -> None:
    unit = REPETITION_UNIT
    backend = NativeChunkBackend(
        TextDelta("thinking ", incremental=True),
        ReasoningDelta(unit, incremental=True),
        ReasoningDelta(unit + unit + "extra", incremental=True),
        Done(),
    )
    store = FakeStore()
    loop = repetition_loop(backend, store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    interrupted = next(event for event in events if isinstance(event, ModelInterrupted))
    # The native path keeps its segment entries in order, truncated at the
    # confirming character.
    assert interrupted.message.content == (
        TextPart("thinking "),
        ReasoningPart(unit),
        ReasoningPart(unit + unit),
    )
    assert interrupted.interruption == Interruption(
        kind="repetition_detected", part="reasoning", sample=unit
    )
    assert interrupted.message.generation is not None
    assert interrupted.message.generation.finish_reason == "interrupted"
    assert interrupted.message.generation.model is None
    failures = terminal_failures(events)
    assert len(failures) == 1
    assert failures[0].reason is TurnFailureReason.REPETITION_DETECTED
    assert failures[0].source == agent_author("agent-1")
    assert len(backend.requests) == 1
    session = await store.get(session_id)
    assert [item.role for item in session.messages] == ["user"]


async def test_native_interruption_releases_blocked_callbacks() -> None:
    unit = REPETITION_UNIT
    call = ToolCall(id="call-1", name="echo")
    results: list[ToolResult] = []
    threads: list[threading.Thread] = []

    class BlockingSubmitBackend:
        capabilities = Capabilities(tool_mode=ToolMode.native, stateful=False, reports_usage=False)

        async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
            executor = request.tool_executor
            assert executor is not None
            thread = threading.Thread(target=lambda: results.append(executor.submit(call)))
            thread.start()
            threads.append(thread)
            await asyncio.sleep(0)  # let the worker reach submit
            yield TextDelta(unit, incremental=True)
            yield TextDelta(unit + unit + "x", incremental=True)
            yield Done()

    store = FakeStore()
    loop = repetition_loop(BlockingSubmitBackend(), store=store)
    agent = AgentConfig(id="agent-1", name="aodev")
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    for thread in threads:
        thread.join(timeout=1.0)
    assert isinstance(events[-1], TurnFailed)
    assert events[-1].reason is TurnFailureReason.REPETITION_DETECTED
    # The blocked callback is released instead of being executed.
    assert len(results) == 1
    assert results[0].content.startswith("[aborted]")
    assert not any(isinstance(event, ToolCalled) for event in events)


@pytest.mark.parametrize(
    "tool_name", ["system_list", "system_list_models", "system_get_config", "system_memory_stats"]
)
async def test_historical_system_information_results_are_replaced_in_prompts(tool_name) -> None:
    from aodev_core.participant_context import SYSTEM_INFORMATION_PLACEHOLDER

    call = ToolCall(id="call-1", name=tool_name)
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("reply"),)),
        Completion(content=(TextPart("later"),)),
    )
    store = FakeStore()
    agent = AgentConfig(id="agent-1", name="aodev")
    session = await store.create(agent)
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(RecordingTool(tool_name)))

    assert [event async for event in loop.run(agent, session.id, user_input="inspect")]
    assert [event async for event in loop.run(agent, session.id, user_input="next")]
    fresh = [
        message for message in backend.requests[1].messages if isinstance(message, ToolMessage)
    ]
    replay = [
        message for message in backend.requests[2].messages if isinstance(message, ToolMessage)
    ]
    assert [(message.tool_call_id, message.text) for message in fresh] == [
        (call.id, f"result for {tool_name}")
    ]
    assert [(message.tool_call_id, message.text) for message in replay] == [
        (call.id, SYSTEM_INFORMATION_PLACEHOLDER)
    ]
    assert (await store.get(session.id)).messages[2].text == f"result for {tool_name}"
