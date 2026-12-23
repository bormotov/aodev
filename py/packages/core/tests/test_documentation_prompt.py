from __future__ import annotations

import pytest
from aodev_core.domain import (
    AgentConfig,
    Completion,
    MemoryAudience,
    MemoryOrigin,
    MemoryRecord,
    MemoryToolName,
    Skill,
    TextPart,
    ToolCall,
)
from aodev_core.loop import AgentLoop
from aodev_core.memory import MemoryPromptMessage, MemoryService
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


def builtin(
    memory_id: str,
    *,
    text: str,
    audiences: tuple[MemoryAudience, ...] = (MemoryAudience.user,),
) -> MemoryRecord:
    return MemoryRecord(
        id=memory_id,
        text=text,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
        origin=MemoryOrigin.built_in,
        audiences=audiences,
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


class ToolMemory(FakeMemory):
    """A fake memory store that supports agent memory tools without writes."""

    async def add_if_absent(self, entry, *, timestamp):
        raise AssertionError("unexpected memory write")


@pytest.mark.parametrize(
    ("selected", "expected"),
    [
        ((), set()),
        (("memory_add",), {"memory_add"}),
        (("memory_read",), {"memory_list", "memory_search", "memory_read"}),
    ],
)
async def test_documentation_catalog_and_digest_do_not_depend_on_read_permission(
    selected: tuple[str, ...], expected: set[str]
) -> None:
    stored = MemoryRecord("stored", "stored digest fact", "created", "updated")
    docs = FakeDocumentation(
        (
            builtin("doc_user", text="user documentation body"),
            builtin(
                "doc_developer",
                text="developer documentation body",
                audiences=(MemoryAudience.developer,),
            ),
        )
    )
    service = MemoryService(ToolMemory([stored]), documentation=docs)
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    agent = AgentConfig(
        id="agent",
        name="agent",
        system_prompt="Be helpful.",
        memory_tools=selected,
    )
    session = await store.create(agent)

    events = [
        event
        async for event in loop_for(backend, store, service).run(agent, session.id, user_input="go")
    ]

    assert type(events[-1]).__name__ == "TurnFinished"
    messages = backend.requests[0].messages
    system = messages[0].text
    assert "- user: 1 chunks" in system
    assert "- developer: 1 chunks" in system
    assert "documentation body" not in system
    digest = next(message.text for message in messages if isinstance(message, MemoryPromptMessage))
    assert "stored digest fact" in digest
    assert "documentation body" not in digest
    assert docs.list_calls == [] and docs.search_calls == []
    memory_names = {tool.name for tool in backend.requests[0].tools} & {
        name.value for name in MemoryToolName
    }
    assert memory_names == expected


@pytest.mark.parametrize("grants", [(), ("/alpha", "/beta")])
async def test_session_skill_grants_identify_source_and_precedence(
    grants: tuple[str, ...],
) -> None:
    backend = ScriptedBackend(Completion(content=(TextPart("reply"),)))
    store = FakeStore()
    agent = AgentConfig(
        id="agent",
        name="agent",
        system_prompt="Be helpful.",
        skills=(
            Skill("skill-a", "alpha", "Alpha help", "body"),
            Skill("skill-b", "beta", "Beta help", "body"),
        ),
        session_skill_grants=grants,
    )
    session = await store.create(agent)

    [
        event
        async for event in loop_for(backend, store, MemoryService(FakeMemory())).run(
            agent, session.id, user_input="go"
        )
    ]
    system = backend.requests[0].messages[0].text
    if not grants:
        assert "Session role guidance" not in system
        return
    assert "Session role guidance" in system
    assert "/alpha, /beta" in system
    assert "take precedence over conflicting agent-role Skill guidance" in system
    assert "do not change system constraints" in system
