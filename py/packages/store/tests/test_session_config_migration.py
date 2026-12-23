"""Removing the session configuration copy preserves durable session data."""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.domain import Agent, TextPart, Turn, UserMessage
from aodev_core.errors import StorageError
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store


async def _create_v7_database(path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    with monkeypatch.context() as v7:
        v7.setattr(sqlite_store, "SCHEMA_VERSION", 7)
        v7.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 7)
        )
        store = SqliteSessionStore(path)
        agent = await store.create_agent(
            Agent(id="agent-v7", name="Legacy", system_prompt="Current agent")
        )
        session_id = "v7-session"
        async with store._connect() as conn:
            await conn.execute(
                """
                INSERT INTO sessions
                    (id, agent_id, agent, title, created_at, updated_at, agent_ref)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    agent.id,
                    sqlite_store._agent_to_json(agent),
                    "Migrated session",
                    "2026-01-01T00:00:00+00:00",
                    "2026-01-01T00:00:00+00:00",
                    agent.id,
                ),
            )
            await conn.commit()
        await store.append(
            session_id,
            [UserMessage(id="message-1", content=(TextPart("hello"),))],
            expected_count=0,
        )
        await store.create_turn(Turn(id="turn-1", session_id=session_id, status="finished"))
        await store.aclose()
    return session_id


async def test_v8_drops_session_copy_and_preserves_references_and_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    session_id = await _create_v7_database(path, monkeypatch)

    assert await SqliteSessionStore(path).schema_version() == sqlite_store.SCHEMA_VERSION
    with closing(sqlite3.connect(path)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
        assert "agent" not in columns
        assert {"agent_id", "agent_ref", "title", "created_at", "updated_at"} <= columns
        row = db.execute(
            "SELECT agent_id, agent_ref, title FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        assert row == ("agent-v7", "agent-v7", "Migrated session")
        assert db.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session_id,)
        ).fetchone() == (1,)
        assert db.execute(
            "SELECT COUNT(*) FROM turns WHERE session_id = ?", (session_id,)
        ).fetchone() == (1,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    with closing(sqlite3.connect(f"{path}.bak-7")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (7,)
        assert backup.execute(
            "SELECT agent_ref FROM sessions WHERE id = ?", (session_id,)
        ).fetchone() == ("agent-v7",)
        assert backup.execute("SELECT agent FROM sessions WHERE id = ?", (session_id,)).fetchone()


async def test_migrated_session_reads_current_agent_and_keeps_message_author(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    session_id = await _create_v7_database(path, monkeypatch)
    store = SqliteSessionStore(path)
    before = await store.get(session_id)
    original_author = before.messages[0].author
    assert before.agent is not None and before.agent.system_prompt == "Current agent"

    current = await store.get_agent("agent-v7")
    await store.update_agent(replace(current, system_prompt="Edited after migration", max_steps=23))

    after = await store.get(session_id)
    assert after.agent is not None
    assert after.agent.system_prompt == "Edited after migration"
    assert after.agent.max_steps == 23
    assert after.messages[0].author == original_author
    assert after.messages[0].text == "hello"


@pytest.mark.parametrize("failure", ["existing backup", "migration"])
async def test_v8_migration_failure_preserves_v7_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    path = tmp_path / "sessions.db"
    session_id = await _create_v7_database(path, monkeypatch)
    backup = Path(f"{path}.bak-7")
    if failure == "existing backup":
        await asyncio.to_thread(backup.write_text, "preserve me")
    else:
        monkeypatch.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                (version, sql + " INVALID SQL;" if version == 8 else sql)
                for version, sql in sqlite_store.MIGRATIONS
            ),
        )

    expected_error = StorageError if failure == "existing backup" else sqlite3.OperationalError
    with pytest.raises(expected_error):
        await SqliteSessionStore(path).schema_version()

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (7,)
        columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
        assert "agent" in columns
        assert db.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session_id,)
        ).fetchone() == (1,)
        assert db.execute(
            "SELECT COUNT(*) FROM turns WHERE session_id = ?", (session_id,)
        ).fetchone() == (1,)
    if failure == "existing backup":
        assert await asyncio.to_thread(backup.read_text) == "preserve me"
    else:
        with closing(sqlite3.connect(backup)) as old:
            assert old.execute("PRAGMA user_version").fetchone() == (7,)
