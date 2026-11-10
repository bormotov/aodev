import pytest
from aodev_core.domain import MemoryRecord, Message
from aodev_core.errors import SessionNotFound
from aodev_store import InMemorySessionStore, StubMemory


async def test_create_get_round_trip() -> None:
    store = InMemorySessionStore()

    created = await store.create("session-1")

    assert created.id == "session-1"
    assert await store.get("session-1") == created


async def test_appends_keep_messages_in_order() -> None:
    store = InMemorySessionStore()
    await store.create("session-1")
    first = Message(id="message-1", role="user", content="one")
    second = Message(id="message-2", role="assistant", content="two")

    await store.append("session-1", [first])
    updated = await store.append("session-1", [second])

    assert updated.messages == (first, second)
    assert (await store.get("session-1")).messages == (first, second)


async def test_unknown_session_raises_session_not_found() -> None:
    store = InMemorySessionStore()

    with pytest.raises(SessionNotFound):
        await store.get("missing")


async def test_recall_echoes_query_and_limit() -> None:
    memory = StubMemory()

    records = await memory.recall("hello", 3)

    assert len(records) == 1
    assert "hello" in records[0].text
    assert "3" in records[0].text
    assert records == await memory.recall("hello", 3)


async def test_remember_writes_nothing() -> None:
    memory = StubMemory()
    before = await memory.recall("hello", 3)

    await memory.remember(MemoryRecord(id="memory-1", text="a fact"))

    assert await memory.recall("hello", 3) == before
