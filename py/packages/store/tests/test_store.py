from dataclasses import replace

import pytest
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    MemoryContext,
    MemoryInput,
    MemoryMode,
    MemoryQuery,
    Skill,
    TextPart,
    UserMessage,
)
from aodev_core.errors import SessionConflict, SessionNotFound
from aodev_store import InMemorySessionStore, StubMemory


@pytest.fixture
def agent() -> AgentConfig:
    return AgentConfig(id="agent-1", name="aodev", system_prompt="Be nice.")


async def test_create_get_round_trip(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    created = await store.create(agent, title="My Session")

    assert created.id
    assert created.agent == agent
    assert created.title == "My Session"
    assert (await store.get(created.id)) == created


async def test_existing_session_resolves_current_agent_and_skill() -> None:
    store = InMemorySessionStore()
    skill = Skill(
        id="skill-1",
        name="Instructions",
        description="Initial instructions",
        body="Initial body",
    )
    await store.create_skill(skill)
    await store.create_agent(
        Agent(
            id="agent-live",
            name="Live agent",
            system_prompt="Initial prompt",
            skill_ids=(skill.id,),
        )
    )
    session = await store.create_for_agent("agent-live")

    await store.patch_agent(
        "agent-live", lambda current: replace(current, system_prompt="Updated prompt")
    )
    await store.patch_skill(skill.id, lambda current: replace(current, body="Updated body"))

    resolved = await store.get(session.id)
    assert resolved.agent_id == "agent-live"
    assert resolved.agent is not None
    assert resolved.agent.system_prompt == "Updated prompt"
    assert resolved.agent.skills[0].body == "Updated body"


async def test_appends_keep_messages_in_order(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    session = await store.create(agent)
    first = UserMessage(id="message-1", content=(TextPart("one"),))
    second = AssistantMessage(id="message-2", content=(TextPart("two"),))

    await store.append(session.id, [first], expected_count=0)
    await store.append(session.id, [second], expected_count=1)

    stored = await store.get(session.id)
    assert [m.id for m in stored.messages] == ["message-1", "message-2"]
    assert [m.role for m in stored.messages] == ["user", "assistant"]
    assert [m.text for m in stored.messages] == ["one", "two"]
    # Timestamps are stamped on append.
    assert all(m.created_at is not None for m in stored.messages)


async def test_append_rejects_stale_expected_count(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    session = await store.create(agent)

    with pytest.raises(SessionConflict):
        await store.append(
            session.id,
            [UserMessage(id="m", content=(TextPart("x"),))],
            expected_count=99,
        )


async def test_unknown_session_raises_session_not_found(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    await store.create(agent)

    with pytest.raises(SessionNotFound):
        await store.get("missing")


async def test_append_to_unknown_session_raises_session_not_found(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    await store.create(agent)

    with pytest.raises(SessionNotFound):
        await store.append(
            "missing",
            [UserMessage(id="m", content=(TextPart("x"),))],
        )


async def test_recall_echoes_query_and_limit() -> None:
    memory = StubMemory()

    records = await memory.search("hello", 3)

    assert len(records) == 1
    assert "hello" in records[0].text
    assert "3" in records[0].text
    assert records == await memory.search("hello", 3)
    assert records == await memory.search(
        "hello", 3, query=MemoryQuery(MemoryContext(project_id="project"), MemoryMode.all)
    )


async def test_remember_writes_nothing() -> None:
    memory = StubMemory()
    before = await memory.search("hello", 3)

    await memory.add(MemoryInput("a fact"))

    assert await memory.search("hello", 3) == before
