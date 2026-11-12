import pytest
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    GenerationInfo,
    ReasoningPart,
    SystemMessage,
    TextPart,
    ToolMessage,
    UnknownPart,
    Usage,
    UserMessage,
)
from aodev_store import InMemorySessionStore, SqliteSessionStore


@pytest.mark.parametrize("memory", [True, False])
async def test_stores_round_trip_parts_metadata_and_unknown(tmp_path, memory):
    store = InMemorySessionStore() if memory else SqliteSessionStore(tmp_path / "data.db")
    session = await store.create(AgentConfig(id="a", name="agent"))
    unknown = UnknownPart("future", {"type": "future", "nested": {"x": [1, 2]}})
    messages = [
        UserMessage("u", (TextPart("hi"),)),
        AssistantMessage(
            "a",
            (ReasoningPart("secret"), TextPart("hello"), unknown),
            generation=GenerationInfo("backend", usage=Usage(2, 3)),
            allow_unknown=True,
        ),
        ToolMessage("t", "call", (TextPart("result"),)),
    ]
    stored = await store.append(session.id, messages)
    assert (await store.get(session.id)).messages == tuple(stored)
    assert (await store.list_messages(session.id, 10)).items == tuple(stored)
    await store.aclose()
    if not memory:
        reopened = SqliteSessionStore(tmp_path / "data.db")
        assert (await reopened.get(session.id)).messages == tuple(stored)


@pytest.mark.parametrize("memory", [True, False])
async def test_stores_reject_system_messages(tmp_path, memory):
    store = InMemorySessionStore() if memory else SqliteSessionStore(tmp_path / "data.db")
    session = await store.create(AgentConfig(id="a", name="agent"))
    with pytest.raises(ValueError):
        await store.append(session.id, [SystemMessage("s", (TextPart("system"),))])
    assert (await store.get(session.id)).messages == ()
