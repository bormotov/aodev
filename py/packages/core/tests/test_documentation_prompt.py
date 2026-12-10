from __future__ import annotations

from aodev_core.domain import (
    AgentConfig,
    Completion,
    MemoryAudience,
    MemoryOrigin,
    MemoryRecord,
    Skill,
    TextPart,
    ToolCall,
)
from aodev_core.loop import AgentLoop
from aodev_core.memory import MemoryService
from helpers import (
    FakeClock,
    FakeDocumentation,
    FakeMemory,
    FakeStore,
    FakeToolRegistry,
    RecordingTool,
    ScriptedBackend,
    SequentialIds,
)


def builtin(memory_id: str, *, text: str) -> MemoryRecord:
    return MemoryRecord(
        id=memory_id,
        text=text,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
        origin=MemoryOrigin.built_in,
        audiences=(MemoryAudience.user,),
        document="README.md",
        heading="README",
    )


def loop_for(backend, store, memory, tools=None):
    return AgentLoop(
        backend=backend,
        sessions=store,
        memory=memory,
        tools=tools or FakeToolRegistry(RecordingTool("echo")),
        clock=FakeClock(),
        ids=SequentialIds(),
        memory_tools_service=memory,
    )


async def test_catalog_appears_after_skills_and_before_the_stored_digest() -> None:
    stored = MemoryRecord("stored", "stored fact", "created", "updated")
    docs = FakeDocumentation((builtin("doc_one", text="documentation body"),))
    service = MemoryService(FakeMemory([stored]), documentation=docs)
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    agent = AgentConfig(
        id="agent",
        name="agent",
        system_prompt="Be helpful.",
        skills=(Skill("skill", "python", "Python help", "body"),),
    )
    session = await store.create(agent)

    events = [
        event
        async for event in loop_for(backend, store, service).run(agent, session.id, user_input="go")
    ]
    assert type(events[-1]).__name__ == "TurnFinished"
    messages = backend.requests[0].messages
    system = messages[0].text
    assert system.startswith("Be helpful.")
    assert "Available skills" in system
    assert system.index("Available skills") < system.index("Built-in documentation")
    assert "documentation body" not in system
    assert "- user: 1 chunks" in system
    digest_index = next(
        index for index, message in enumerate(messages) if "stored fact" in message.text
    )
    assert messages.index(messages[0]) < digest_index
    assert docs.list_calls == [] and docs.search_calls == []


async def test_catalog_is_stable_across_model_requests_in_one_turn() -> None:
    docs = FakeDocumentation((builtin("doc_one", text="documentation body"),))
    service = MemoryService(FakeMemory(), documentation=docs)
    call = ToolCall(id="call-1", name="echo", arguments={"text": "hi"})
    backend = ScriptedBackend(
        Completion(tool_calls=(call,)), Completion(content=(TextPart("done"),))
    )
    store = FakeStore()
    agent = AgentConfig(id="agent", name="agent", system_prompt="Be helpful.")
    session = await store.create(agent)
    loop = loop_for(backend, store, service)

    [event async for event in loop.run(agent, session.id, user_input="go")]
    assert len(backend.requests) == 2
    first, second = (request.messages[0].text for request in backend.requests)
    assert first == second
    assert "- user: 1 chunks" in first


async def test_no_catalog_without_documentation() -> None:
    stored = MemoryRecord("stored", "stored fact", "created", "updated")
    service = MemoryService(FakeMemory([stored]))
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    agent = AgentConfig(id="agent", name="agent", system_prompt="Be helpful.")
    session = await store.create(agent)

    [
        event
        async for event in loop_for(backend, store, service).run(agent, session.id, user_input="go")
    ]
    messages = backend.requests[0].messages
    assert "Built-in documentation" not in "".join(message.text for message in messages)
    assert [message.role for message in messages] == ["system", "system", "user"]
