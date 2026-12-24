"""Membership attribution produced by the core turn loop."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from aodev_core.authors import (
    agent_author,
    builtin_tool_author,
    client_executor_author,
    local_human_author,
)
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Capabilities,
    Completion,
    CompletionChunk,
    CompletionRequest,
    Done,
    ReasoningDelta,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolMode,
    Usage,
    UserMessage,
)
from aodev_core.events import (
    ModelDelta,
    ModelInterrupted,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFinished,
)
from aodev_core.loop import AgentLoop
from aodev_store import SqliteSessionStore
from helpers import (
    FakeClock,
    FakeMemory,
    FakeStore,
    FakeToolRegistry,
    RecordingTool,
    ScriptedBackend,
    SequentialIds,
)

AGENT = AgentConfig(id="agent-1", name="aodev", backend_id="stub")


class NativeChunkBackend:
    capabilities = Capabilities(tool_mode=ToolMode.native, stateful=False, reports_usage=False)

    def __init__(self, *chunks: CompletionChunk) -> None:
        self._chunks = chunks
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        for chunk in self._chunks:
            yield chunk


class RepetitionBackend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, unit: str) -> None:
        self._unit = unit
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        yield ReasoningDelta(self._unit, incremental=True)
        yield ReasoningDelta(self._unit * 2 + "tail", incremental=True)
        yield Done()


def _loop(
    backend,
    store: SqliteSessionStore | FakeStore,
    *,
    tools: FakeToolRegistry | None = None,
    repeat_count: int | None = None,
) -> AgentLoop:
    options = {}
    if repeat_count is not None:
        options = {
            "repetition_min_fragment_length": 8,
            "repetition_repeat_count": repeat_count,
        }
    return AgentLoop(
        backend=backend,
        sessions=store,
        memory=FakeMemory(),
        tools=tools or FakeToolRegistry(),
        clock=FakeClock(),
        ids=SequentialIds("loop"),
        **options,
    )


def _members(session) -> tuple[str, str]:
    assert session.user_participant is not None and session.agent_participant is not None
    return session.user_participant.id, session.agent_participant.id


def _assert_prompt_strips_attribution(request: CompletionRequest) -> None:
    for message in request.messages:
        assert getattr(message, "participant_id", None) is None
        if isinstance(message, AssistantMessage):
            assert all(call.participant_id is None for call in message.tool_calls)


async def test_direct_input_model_and_tool_round_trip_carry_memberships(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=FakeClock())
    session = await store.create(AGENT)
    user_id, agent_id = _members(session)
    tool = RecordingTool("echo")
    backend = ScriptedBackend(
        Completion(
            content=(TextPart("checking"),),
            tool_calls=(ToolCall("call-1", "echo", {"text": "hello"}),),
        ),
        Completion(content=(TextPart("done"),)),
    )
    loop = _loop(backend, store, tools=FakeToolRegistry(tool))

    events = [event async for event in loop.run(AGENT, session.id, user_input="go")]

    stored = await store.get(session.id)
    assert [message.role for message in stored.messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    user, assistant, result, final = stored.messages
    assert isinstance(user, UserMessage) and user.participant_id == user_id
    assert isinstance(assistant, AssistantMessage)
    assert assistant.participant_id == agent_id
    assert [call.participant_id for call in assistant.tool_calls] == [agent_id]
    assert isinstance(result, ToolMessage)
    assert result.participant_id == agent_id
    assert result.author == builtin_tool_author("echo")
    assert result.tool_call_id == "call-1"
    assert isinstance(final, AssistantMessage) and final.participant_id == agent_id

    requested = [event for event in events if isinstance(event, ModelRequested)]
    deltas = [event for event in events if isinstance(event, ModelDelta)]
    responded = [event for event in events if isinstance(event, ModelResponded)]
    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert [event.participant_id for event in requested] == [agent_id, agent_id]
    assert [event.participant_id for event in deltas] == [agent_id, agent_id]
    assert [event.participant_id for event in responded] == [agent_id, agent_id]
    assert called.participant_id == called.call.participant_id == agent_id
    assert returned.participant_id == returned.message.participant_id == agent_id
    assert returned.author == builtin_tool_author("echo")
    assert isinstance(events[-1], TurnFinished)
    # Attribution never reaches the backend, including nested calls.
    for request in backend.requests:
        _assert_prompt_strips_attribution(request)


async def test_failed_tool_call_keeps_producer_but_attributes_invoking_agent(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=FakeClock())
    session = await store.create(AGENT)
    _, agent_id = _members(session)
    tool = RecordingTool("fail", error=RuntimeError("boom"))
    backend = ScriptedBackend(Completion(tool_calls=(ToolCall("call-1", "fail"),)))
    loop = _loop(backend, store, tools=FakeToolRegistry(tool))

    events = [event async for event in loop.run(AGENT, session.id, user_input="go")]

    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert called.participant_id == called.call.participant_id == agent_id
    assert called.tool_author == builtin_tool_author("fail")
    assert returned.participant_id == returned.message.participant_id == agent_id
    assert returned.author == returned.message.author == client_executor_author()
    stored = await store.get(session.id)
    assert stored.messages[-1].author == client_executor_author()
    assert stored.messages[-1].participant_id == agent_id


async def test_native_tool_round_trip_carries_agent_membership(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=FakeClock())
    session = await store.create(AGENT)
    _, agent_id = _members(session)
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})
    backend = NativeChunkBackend(
        TextDelta("checking"),
        ToolCallChunk(call),
        TextDelta("finished"),
        Done(model="model-1"),
    )
    tool = RecordingTool("echo")
    loop = _loop(backend, store, tools=FakeToolRegistry(tool))

    events = [event async for event in loop.run(AGENT, session.id, user_input="go")]

    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert called.participant_id == called.call.participant_id == agent_id
    assert returned.participant_id == returned.message.participant_id == agent_id
    stored = await store.get(session.id)
    assert [message.participant_id for message in stored.messages] == [
        session.user_participant.id,
        agent_id,
        agent_id,
        agent_id,
    ]
    assert stored.messages[1].tool_calls[0].participant_id == agent_id
    _assert_prompt_strips_attribution(backend.requests[0])


async def test_native_retry_reloads_the_completed_exchange_once(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=FakeClock())
    session = await store.create(AGENT)
    call = ToolCall("call-1", "echo")
    backend = NativeChunkBackend(
        TextDelta("checking"), ToolCallChunk(call), TextDelta("done"), Done()
    )
    loop = _loop(backend, store, tools=FakeToolRegistry(RecordingTool("echo")))
    waiting = iter((False, True))

    async def can_wait() -> bool:
        return next(waiting)

    events = [
        event
        async for event in loop.run(
            AGENT, session.id, user_input="go", assignment_can_wait=can_wait
        )
    ]

    assert isinstance(events[-1], TurnFinished)
    first, retry = backend.requests
    assert first.conversation_id == retry.conversation_id == session.id
    assert "still needs an explicit disposition" in retry.messages[0].text
    assert [message.role for message in retry.messages[1:]] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert retry.messages[2].tool_calls == (call,)
    assert retry.messages[3].tool_call_id == call.id
    assert retry.messages[3].text == "result for echo"
    _assert_prompt_strips_attribution(retry)


@pytest.mark.parametrize(
    "usage", [Usage(prompt_tokens=97, completion_tokens=3), Usage(completion_tokens=3), None]
)
async def test_request_accounting_uses_the_view_and_preserves_provider_usage(usage) -> None:
    store = FakeStore()
    session = await store.create(AGENT)
    await store.append(
        session.id,
        [
            UserMessage("u", (TextPart("start"),), author=local_human_author()),
            AssistantMessage(
                "foreign",
                (TextPart("visible"),),
                tool_calls=(ToolCall("private-call", "private-tool", {"secret": "private args"}),),
                author=agent_author("other"),
                participant_id="other-member",
            ),
            ToolMessage(
                "private-result",
                "private-call",
                (TextPart("private result"),),
                participant_id="other-member",
            ),
        ],
    )
    backend = ScriptedBackend(Completion(content=(TextPart("done"),), usage=usage))
    loop = _loop(backend, store)
    events = [event async for event in loop.run(AGENT, session.id, user_input="continue")]

    [request] = backend.requests
    [message] = request.messages
    assert message.role == "user"
    assert message.text.splitlines() == [
        r'{"kind":"human","id":"local\u002dhuman"} start',
        '{"kind":"agent","id":"other"} visible',
        r'{"kind":"human","id":"local\u002dhuman"} continue',
    ]
    assert next(event for event in events if isinstance(event, ModelRequested)).message_count == 1
    response = next(event for event in events if isinstance(event, ModelResponded))
    assert response.completion.usage == usage
    stored = await store.get(session.id)
    assert stored.messages[-1].generation.usage == usage
    assert len(stored.messages) == 5


async def test_interruption_attributes_partial_message_and_deltas(tmp_path) -> None:
    unit = "abcdefgh"
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=FakeClock())
    session = await store.create(AGENT)
    _, agent_id = _members(session)
    backend = RepetitionBackend(unit)
    loop = _loop(backend, store, repeat_count=2)

    events = [event async for event in loop.run(AGENT, session.id, user_input="go")]

    deltas = [event for event in events if isinstance(event, ModelDelta)]
    assert deltas and all(event.participant_id == agent_id for event in deltas)
    interrupted = next(event for event in events if isinstance(event, ModelInterrupted))
    assert interrupted.participant_id == interrupted.message.participant_id == agent_id
    assert interrupted.message.author.id == AGENT.id
    assert interrupted.message.tool_calls == ()


async def test_resumed_calls_are_attributed_and_previous_history_is_unchanged(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=FakeClock())
    session = await store.create(AGENT)
    user_id, agent_id = _members(session)
    await store.append(
        session.id,
        [
            UserMessage(
                "user-1",
                (TextPart("go"),),
                author=local_human_author(),
                participant_id=user_id,
            ),
            AssistantMessage(
                "assistant-1",
                (TextPart("waiting"),),
                tool_calls=(ToolCall("call-1", "ask_user", participant_id=agent_id),),
                author=agent_author(AGENT.id),
                participant_id=agent_id,
            ),
        ],
    )
    tool = RecordingTool("echo")
    backend = ScriptedBackend(Completion(content=(TextPart("done"),)))
    loop = _loop(backend, store, tools=FakeToolRegistry(tool))

    events = [
        event
        async for event in loop.run(
            AGENT,
            session.id,
            already_persisted=True,
            resume_steps=1,
            resume_calls=(ToolCall("call-2", "echo", {"raw": "after"}),),
        )
    ]

    called = next(event for event in events if isinstance(event, ToolCalled))
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert called.participant_id == called.call.participant_id == agent_id
    assert returned.participant_id == returned.message.participant_id == agent_id
    stored = await store.get(session.id)
    assert [message.participant_id for message in stored.messages] == [
        user_id,
        agent_id,
        agent_id,
        agent_id,
    ]
    assert stored.messages[0].author == local_human_author()
    assert stored.messages[1].tool_calls[0].participant_id == agent_id
    assert stored.messages[2].tool_call_id == "call-2"
    _assert_prompt_strips_attribution(backend.requests[0])
