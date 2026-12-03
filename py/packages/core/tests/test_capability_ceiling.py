"""A plan-created Agent's stored capability ceiling bounds every turn."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

from aodev_core.domain import (
    Agent,
    AgentConfig,
    Capabilities,
    Completion,
    CompletionChunk,
    CompletionRequest,
    Done,
    Skill,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.events import ToolReturned, TurnFailed, TurnFinished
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


def build_loop(backend, *, tools=None, store=None) -> AgentLoop:
    return AgentLoop(
        backend=backend,
        sessions=store or FakeStore(),
        memory=FakeMemory(),
        tools=tools or FakeToolRegistry(),
        clock=FakeClock(),
        ids=SequentialIds(),
    )


class _NativeBackend:
    capabilities = Capabilities(tool_mode=ToolMode.native, stateful=False, reports_usage=False)

    def __init__(self, *chunks: CompletionChunk) -> None:
        self._chunks = chunks
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        self.requests.append(request)
        for chunk in self._chunks:
            yield chunk


async def test_empty_ceiling_hides_every_tool_in_client_mode() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("hello"),)))
    echo = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(echo))
    agent = AgentConfig(id="agent-1", name="aodev", capability_ceiling=())
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="hi")]

    assert backend.requests[0].tools == ()
    assert echo.calls == []
    assert isinstance(events[-1], TurnFinished)


async def test_empty_ceiling_rejects_a_dispatched_tool_call() -> None:
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "x"})
    backend = ScriptedBackend(Completion(tool_calls=(call,)))
    echo = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(echo))
    agent = AgentConfig(id="agent-1", name="aodev", capability_ceiling=())
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert echo.calls == []
    assert isinstance(events[-1], TurnFailed)


async def test_ceiling_advertises_and_runs_only_permitted_tools() -> None:
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "x"})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("done"),)),
    )
    echo = RecordingTool("echo")
    other = RecordingTool("other")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(echo, other))
    agent = AgentConfig(id="agent-1", name="aodev", capability_ceiling=("echo",))
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    advertised = {spec.name for spec in backend.requests[0].tools}
    assert advertised == {"echo"}
    assert [called.id for called in echo.calls] == ["call-1"]
    assert other.calls == []
    assert isinstance(events[-1], TurnFinished)


async def test_native_ceiling_filters_advertised_tools() -> None:
    backend = _NativeBackend(Done())
    echo = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(echo))
    agent = AgentConfig(id="agent-1", name="aodev", capability_ceiling=())
    session_id = (await store.create(agent)).id

    [event async for event in loop.run(agent, session_id, user_input="go")]

    assert backend.requests[0].tools == ()


async def test_native_ceiling_rejects_an_unlisted_call() -> None:
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "x"})
    backend = _NativeBackend(ToolCallChunk(call), Done())
    echo = RecordingTool("echo")
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry(echo))
    agent = AgentConfig(id="agent-1", name="aodev", capability_ceiling=())
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert echo.calls == []
    assert any(isinstance(event, ToolReturned) for event in events)
    session = await store.get(session_id)
    tool_messages = [message for message in session.messages if message.role == "tool"]
    assert tool_messages and "error" in tool_messages[0].text.lower()


async def test_ceiling_survives_restart_and_still_applies(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent = await store.create_agent(
        Agent("agent", "Agent", backend_id="stub", capability_ceiling=())
    )
    session = await store.create_for_agent(agent.id)

    reopened = SqliteSessionStore(tmp_path / "sessions.db")
    resolved = (await reopened.get(session.id)).agent
    assert resolved is not None and resolved.capability_ceiling == ()

    backend = ScriptedBackend(Completion(content=(TextPart("hi"),)))
    echo = RecordingTool("echo")
    loop = build_loop(backend, store=reopened, tools=FakeToolRegistry(echo))
    [event async for event in loop.run(resolved, session.id, user_input="go")]
    assert backend.requests[0].tools == ()
    assert echo.calls == []


async def test_ceiling_can_load_an_attached_skill() -> None:
    body = "Use this skill carefully."
    call = ToolCall(id="call-1", name="load_skill", arguments={"skill_id": "skill-1"})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)),
        Completion(content=(TextPart("done"),)),
    )
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry())
    agent = AgentConfig(
        id="agent-1",
        name="aodev",
        capability_ceiling=("load_skill",),
        skills=(Skill("skill-1", "guide", "a guide", body),),
        skill_origins=("global",),
    )
    session_id = (await store.create(agent)).id

    events = [event async for event in loop.run(agent, session_id, user_input="go")]

    assert {spec.name for spec in backend.requests[0].tools} == {"load_skill"}
    returned = [event for event in events if isinstance(event, ToolReturned)]
    assert returned and returned[0].result.content == body
    assert isinstance(events[-1], TurnFinished)


async def test_ceiling_without_load_skill_does_not_advertise_skills() -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("hi"),)))
    store = FakeStore()
    loop = build_loop(backend, store=store, tools=FakeToolRegistry())
    agent = AgentConfig(
        id="agent-1",
        name="aodev",
        capability_ceiling=(),
        skills=(Skill("skill-1", "guide", "a guide", "body"),),
        skill_origins=("global",),
    )
    session_id = (await store.create(agent)).id

    [event async for event in loop.run(agent, session_id, user_input="go")]

    assert backend.requests[0].tools == ()
