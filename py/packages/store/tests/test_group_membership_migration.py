"""Group membership and recipient migrations preserve version 39 session data."""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from aodev_core.agent_roles import AgentRole
from aodev_core.authors import agent_author, local_human_author
from aodev_core.domain import Agent, AssistantMessage, TextPart, Turn, UserMessage
from aodev_core.errors import StorageError
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

pytestmark = pytest.mark.asyncio


async def _seed_v39(path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", sqlite_store.TOOL_APPROVAL_SCHEMA_VERSION)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                entry
                for entry in migrations
                if entry[0] <= sqlite_store.TOOL_APPROVAL_SCHEMA_VERSION
            ),
        )
        store = SqliteSessionStore(path)
        agent = await store.create_agent(Agent("agent-v39", "Agent"))
        role = await store.create_role(AgentRole("role-v39", "Reviewer"))
        session = await store.create_for_agent(agent.id, role_ids=(role.id,))
        user = UserMessage(
            "question-v39", (TextPart("Keep this question"),), author=local_human_author()
        )
        answer = AssistantMessage(
            "answer-v39",
            (TextPart("Keep this answer"),),
            author=agent_author(agent.id),
        )
        await store.append(session.id, [user, answer], expected_count=0)
        await store.create_turn(
            Turn(
                id="turn-v39",
                session_id=session.id,
                status="finished",
                input_message_id=user.id,
            )
        )
        async with store._connect() as conn:
            await conn.execute(
                """INSERT INTO participant_state
                   (session_id, participant_id, compaction_summary, compaction_boundary_id,
                    compaction_created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    session.id,
                    session.agent_participant.id,
                    "Existing summary",
                    "answer-v39",
                    "2026-01-01T00:00:00Z",
                ),
            )
            await conn.commit()
        await store.aclose()
    return {
        "session_id": session.id,
        "agent_id": agent.id,
        "role_id": role.id,
        "user_id": session.user_participant.id,
        "participant_id": session.agent_participant.id,
    }


async def test_group_migration_preserves_legacy_session_and_default_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    ids = await _seed_v39(path, monkeypatch)
    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION

    session = await store.get(ids["session_id"])
    assert [(item.id, item.kind) for item in session.participants] == [
        (ids["user_id"], "user"),
        (ids["participant_id"], "agent"),
    ]
    assert session.agent_id == ids["agent_id"]
    assert session.selected_role_ids == (ids["role_id"],)
    assert session.selected_participant_ids == (ids["participant_id"],)
    assert [item.id for item in session.messages] == ["question-v39", "answer-v39"]
    assert session.messages[0].text == "Keep this question"
    assert session.messages[1].text == "Keep this answer"
    state = await store.get_participant_state(ids["session_id"], ids["participant_id"])
    assert state.compaction is not None
    assert state.compaction.summary == "Existing summary"
    assert state.compaction.boundary_message_id == "answer-v39"

    with closing(sqlite3.connect(path)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(session_participants)")}
        assert "display_name" in columns
        indexes = [row[1] for row in db.execute("PRAGMA index_list(session_participants)")]
        assert "session_participant_display_names" in indexes
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    await store.aclose()
    reopened = SqliteSessionStore(path)
    assert (await reopened.get(ids["session_id"])).participants == session.participants
    await reopened.aclose()
    with closing(sqlite3.connect(f"{path}.bak-39")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (39,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        old_indexes = [row[1] for row in backup.execute("PRAGMA index_list(session_participants)")]
        assert any(name.startswith("sqlite_autoindex_session_participants") for name in old_indexes)


async def test_v40_migration_failure_rolls_back_and_keeps_verified_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    ids = await _seed_v39(path, monkeypatch)
    migrations = sqlite_store.MIGRATIONS
    monkeypatch.setattr(
        sqlite_store,
        "MIGRATIONS",
        tuple(
            (version, sql + " INVALID SQL;" if version == 40 else sql)
            for version, sql in migrations
        ),
    )
    with pytest.raises(sqlite3.OperationalError):
        await SqliteSessionStore(path).schema_version()

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (39,)
        columns = {row[1] for row in db.execute("PRAGMA table_info(session_participants)")}
        assert "display_name" not in columns
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (ids["session_id"],)
        ).fetchone() == (2,)
    with closing(sqlite3.connect(f"{path}.bak-39")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (39,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)


async def test_existing_version_39_backup_is_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    await _seed_v39(path, monkeypatch)
    backup_path = Path(f"{path}.bak-39")
    await asyncio.to_thread(backup_path.write_text, "keep this backup")
    with pytest.raises(StorageError, match="backup"):
        await SqliteSessionStore(path).schema_version()
    assert await asyncio.to_thread(backup_path.read_text) == "keep this backup"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (39,)


async def test_v41_migration_failure_rolls_back_and_keeps_verified_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    await _seed_v39(path, monkeypatch)
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", sqlite_store.GROUP_MEMBERSHIP_SCHEMA_VERSION)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                entry
                for entry in migrations
                if entry[0] <= sqlite_store.GROUP_MEMBERSHIP_SCHEMA_VERSION
            ),
        )
        store = SqliteSessionStore(path)
        assert await store.schema_version() == 40
        await store.aclose()
    monkeypatch.setattr(
        sqlite_store,
        "MIGRATIONS",
        tuple(
            (version, sql + " INVALID SQL;" if version == 41 else sql)
            for version, sql in migrations
        ),
    )
    with pytest.raises(sqlite3.OperationalError):
        await SqliteSessionStore(path).schema_version()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (40,)
        columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
        assert "selected_participant_ids_json" not in columns
    with closing(sqlite3.connect(f"{path}.bak-40")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (40,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
