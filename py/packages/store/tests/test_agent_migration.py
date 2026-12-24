"""Agent references are backfilled without rewriting saved session data."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import aiosqlite
import pytest
from aodev_core.authors import agent_author
from aodev_core.domain import Agent, AgentConfig, Turn
from aodev_core.errors import AgentConflict, StorageError
from aodev_store import SqliteSessionStore
from aodev_store.sqlite import MIGRATIONS, SCHEMA_VERSION

TIMESTAMP = "2026-01-01T00:00:00Z"
EARLY = AgentConfig(id="agent-1", name="Original", system_prompt="First", backend_id="one")
LATE = AgentConfig(
    id="agent-1", name="Later", system_prompt="Second", max_steps=2, backend_id="two"
)


def _snapshot(agent: AgentConfig) -> str:
    return json.dumps(
        {
            "id": agent.id,
            "name": agent.name,
            "system_prompt": agent.system_prompt,
            "max_steps": agent.max_steps,
            "backend_id": agent.backend_id,
        }
    )


def _create_v5(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        for version, sql in MIGRATIONS:
            if version == 6:
                break
            db.executescript(sql)
            db.execute(f"PRAGMA user_version = {version}")
        # Equal timestamps make the ID the deciding factor. Insert in reverse order.
        db.executemany(
            "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("z", LATE.id, _snapshot(LATE), "Later session", TIMESTAMP, TIMESTAMP),
                ("a", EARLY.id, _snapshot(EARLY), "First session", TIMESTAMP, TIMESTAMP),
                ("unknown", "", "{}", "", TIMESTAMP, TIMESTAMP),
            ],
        )
        db.execute(
            """
            INSERT INTO messages
                (session_id, seq, role, content_json, tool_calls, created_at, id, author_json)
            VALUES ('z', 1, 'assistant', ?, '[]', ?, 'reply', ?)
            """,
            (
                '[{"type":"text","text":"Hello"}]',
                TIMESTAMP,
                '{"kind":"agent","id":"agent-1"}',
            ),
        )
        db.execute("INSERT INTO turns (id, session_id, status) VALUES ('turn', 'z', 'finished')")


async def test_v5_agent_migration_preserves_snapshots_authors_and_turns(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    _create_v5(path)
    store = SqliteSessionStore(path)
    assert await store.schema_version() == SCHEMA_VERSION
    await store.aclose()

    reopened = SqliteSessionStore(path)
    first = await reopened.get("a")
    later = await reopened.get("z")
    unknown = await reopened.get("unknown")
    assert (first.agent_id, first.agent, first.title) == (EARLY.id, EARLY, "First session")
    assert (later.agent_id, later.agent, later.title) == (EARLY.id, EARLY, "Later session")
    assert (later.created_at, later.updated_at) == (TIMESTAMP, TIMESTAMP)
    assert [(m.id, m.text, m.author) for m in later.messages] == [
        ("reply", "Hello", agent_author(EARLY.id))
    ]
    assert await reopened.get_turn("turn") == Turn(id="turn", session_id="z", status="finished")
    assert {s.id for s in (await reopened.list(10, agent_id=EARLY.id)).items} == {"a", "z"}

    seeded = await reopened.get_agent(EARLY.id)
    assert seeded.workspace_id is None and seeded.skill_names == ()
    assert seeded.snapshot() == EARLY
    edited = replace(seeded, project_label="reserved", model="concrete-model")
    await reopened.update_agent(edited)
    assert await SqliteSessionStore(path).get_agent(EARLY.id) == edited
    assert (await reopened.get("a")).agent == edited.snapshot()
    assert (await reopened.get("z")).agent == edited.snapshot()

    assert unknown.agent is None and unknown.agent_id is not None
    assert (await reopened.get_agent(unknown.agent_id)).archived
    with pytest.raises(AgentConflict):
        await reopened.delete_agent(unknown.agent_id)

    with closing(sqlite3.connect(tmp_path / "sessions.db.bak-5")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (5,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT agent FROM sessions WHERE id = 'z'").fetchone() == (
            _snapshot(LATE),
        )


async def test_migrated_sqlite_requires_an_immutable_valid_agent_reference(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    _create_v5(path)
    await SqliteSessionStore(path).schema_version()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        for reference, error in [(None, "requires an agent reference"), ("unknown", "FOREIGN KEY")]:
            with pytest.raises(sqlite3.IntegrityError, match=error):
                db.execute(
                    "INSERT INTO sessions "
                    "(id, agent_id, title, created_at, updated_at, agent_ref) "
                    "VALUES ('new', '', '', ?, ?, ?)",
                    (TIMESTAMP, TIMESTAMP, reference),
                )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE sessions SET agent_ref = NULL WHERE id = 'a'")
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            db.execute("DELETE FROM agents WHERE id = 'agent-1'")


async def test_session_filters_match_durable_references_and_historical_keys(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    _create_v5(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE sessions SET agent_id = 'historical-alias' WHERE id = 'z'")

    store = SqliteSessionStore(path)
    alias = await store.list(limit=1, agent_id="historical-alias")
    assert [(summary.id, summary.agent_id) for summary in alias.items] == [("z", LATE.id)]
    assert alias.cursor is None

    first = await store.list(limit=1, agent_id=LATE.id)
    assert first.items == alias.items and first.cursor is not None
    second = await store.list(limit=1, cursor=first.cursor, agent_id=LATE.id)
    assert [(summary.id, summary.agent_id) for summary in second.items] == [("a", EARLY.id)]
    assert second.cursor is None

    legacy_session = await store.get("unknown")
    assert legacy_session.agent_id is not None
    by_reference = await store.list(limit=1, agent_id=legacy_session.agent_id)
    assert by_reference == await store.list(limit=1, agent_id="")
    assert [(summary.id, summary.agent_id) for summary in by_reference.items] == [
        (legacy_session.id, legacy_session.agent_id)
    ]


@pytest.mark.parametrize("failure", ["existing backup", "backfill"])
async def test_agent_migration_failure_preserves_v5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    path = tmp_path / "sessions.db"
    backup = tmp_path / "sessions.db.bak-5"
    _create_v5(path)
    if failure == "existing backup":
        backup.write_text("preserve me")
    else:
        backfill = SqliteSessionStore._backfill_agents

        async def fail(store: SqliteSessionStore, conn: aiosqlite.Connection) -> None:
            await backfill(store, conn)
            raise StorageError("failed after agent backfill")

        monkeypatch.setattr(SqliteSessionStore, "_backfill_agents", fail)

    with pytest.raises(StorageError):
        await SqliteSessionStore(path).schema_version()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (5,)
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name = 'agents'").fetchone() is None
        assert db.execute("SELECT agent FROM sessions WHERE id = 'z'").fetchone() == (
            _snapshot(LATE),
        )
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM turns").fetchone() == (1,)
    if failure == "existing backup":
        assert backup.read_text() == "preserve me"
    else:
        with closing(sqlite3.connect(backup)) as db:
            assert db.execute("PRAGMA user_version").fetchone() == (5,)


@pytest.mark.asyncio
async def test_workspace_binding_and_named_attachments_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "scoped.db"
    store = SqliteSessionStore(path)
    agent = Agent("scoped", "Scoped", workspace_id="workspace-1", skill_names=("review", "release"))
    await store.create_agent(agent)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.get_agent("scoped") == agent
    await reopened.aclose()
