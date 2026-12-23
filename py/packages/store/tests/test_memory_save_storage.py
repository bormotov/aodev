import asyncio
import sqlite3
from dataclasses import replace

import pytest
from aodev_core.domain import Agent, TextPart, UserMessage
from aodev_store import sqlite as sqlite_store
from aodev_store.sessions import InMemorySessionStore
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


async def test_memory_save_migration(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    agent = Agent("agent", "Agent")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 14)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] < 15),
        )
        store = SqliteSessionStore(path)
        await store.create_agent(agent)
        session = await store.create_for_agent(agent.id)
        await store.aclose()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await store.get_agent(agent.id)).memory_save_on_events is None
    assert (await store.get(session.id)).agent.memory_save_on_events is None
    await store.update_agent(replace(agent, memory_save_on_events=False))
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert (await reopened.get_agent(agent.id)).memory_save_on_events is False
    assert (await reopened.get(session.id)).agent.memory_save_on_events is False
    await reopened.aclose()
    with sqlite3.connect(tmp_path / "sessions.db.bak-14") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (14,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT id FROM sessions").fetchone() == (session.id,)


@pytest.mark.parametrize("persistent", [False, True])
async def test_existing_agent_keeps_override_on_inline_session_creation(tmp_path, persistent):
    store = SqliteSessionStore(tmp_path / "sessions.db") if persistent else InMemorySessionStore()
    agent = Agent("agent", "Agent", memory_save_on_events=True)
    await store.create_agent(agent)
    session = await store.create(replace(agent.snapshot(), memory_save_on_events=None))
    assert session.agent.memory_save_on_events is True
    await store.update_agent(replace(agent, memory_save_on_events=None))
    assert (await store.get(session.id)).agent.memory_save_on_events is None
    if persistent:
        await store.aclose()


@pytest.mark.parametrize("persistent", [False, True])
async def test_memory_save_claim_is_bounded_and_only_succeeds_once(tmp_path, persistent):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path) if persistent else InMemorySessionStore()
    agent = await store.create_agent(Agent("agent", "Agent"))
    session = await store.create_for_agent(agent.id)
    messages = [
        UserMessage(id=message_id, content=(TextPart(message_id),))
        for message_id in ("first", "second", "boundary", "later")
    ]
    await store.append(session.id, messages)
    assert await store.claim_memory_save_activity(session.id, "unknown", limit=2) is None

    other = SqliteSessionStore(path) if persistent else store
    outcomes = await asyncio.gather(
        store.claim_memory_save_activity(session.id, "boundary", limit=2),
        other.claim_memory_save_activity(session.id, "boundary", limit=2),
    )
    [claim] = [result for result in outcomes if result is not None]
    assert [message.id for message in claim.messages] == ["second", "boundary"]
    assert claim.truncated
    assert await store.claim_memory_save_activity(session.id, "first", limit=2) is None
    if persistent:
        await store.aclose()
        await other.aclose()
        store = SqliteSessionStore(path)
    assert await store.claim_memory_save_activity(session.id, "boundary", limit=2) is None
    claim = await store.claim_memory_save_activity(session.id, "later", limit=2)
    assert [message.id for message in claim.messages] == ["later"]
    assert not claim.truncated
    if persistent:
        await store.aclose()
