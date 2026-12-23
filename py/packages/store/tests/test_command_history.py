"""Durable command events preserve session transcript semantics."""

import sqlite3
from contextlib import closing

import pytest
from aodev_core.command_history import CommandEvent, CommandResult
from aodev_core.domain import AgentConfig, TextPart, UserMessage
from aodev_core.errors import SessionNotFound
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store


async def test_command_history_migrates_replays_and_is_deleted_with_session(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 19)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 19)
        )
        store = SqliteSessionStore(path)
        session = await store.create(AgentConfig("agent", "Agent"))
        await store.append(session.id, [UserMessage("original", (TextPart("Original"),))])
        transcript = await store.list_messages(session.id, 5)
        await store.aclose()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await store.list_command_events(session.id, 1)).items == ()
    events = (
        CommandEvent("z-event", session.id, "help", "2026-12-05", CommandResult("ok", "Commands")),
        CommandEvent(
            "a-event", session.id, "search", "2026-12-05", CommandResult("empty", "No matches")
        ),
    )
    for event in events:
        await store.append_command_event(event)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    page = await reopened.list_command_events(session.id, 1)
    assert page.items == events[:1]
    assert page.cursor is not None
    replay = await reopened.list_command_events(session.id, 1, page.cursor)
    assert replay.items == events[1:]
    assert replay.cursor is None
    assert await reopened.list_messages(session.id, 5) == transcript
    with closing(sqlite3.connect(f"{path}.bak-19")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (19,)

    await reopened.delete(session.id)
    with pytest.raises(SessionNotFound):
        await reopened.list_command_events(session.id, 5)
    with pytest.raises(SessionNotFound):
        await reopened.append_command_event(events[0])
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM command_events").fetchone() == (0,)
