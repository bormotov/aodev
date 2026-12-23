"""Session role reference storage, migration and reopen."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from aodev_core.agent_roles import AgentRole
from aodev_core.domain import Agent, TextPart, UserMessage
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

pytestmark = pytest.mark.asyncio


async def _seed_v35(path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create a pre-session-roles database with history, an agent and a role."""
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", sqlite_store.MCP_SCHEMA_VERSION)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(entry for entry in migrations if entry[0] <= sqlite_store.MCP_SCHEMA_VERSION),
        )
        store = SqliteSessionStore(path)
        agent = await store.create_agent(Agent("agent-1", "Agent"))
        role = await store.create_role(AgentRole("role-1", "Reviewer"))
        session = await store.create_for_agent(agent.id)
        await store.append(session.id, [UserMessage("kept", (TextPart("kept"),))])
        await store.aclose()
    return agent, role, session


@pytest.mark.parametrize("fail", [False, True])
async def test_session_roles_migration_backup_and_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    path = tmp_path / "sessions.db"
    agent, role, legacy = await _seed_v35(path, monkeypatch)
    migrations = sqlite_store.MIGRATIONS

    if fail:
        monkeypatch.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                (
                    version,
                    sql + " INVALID SQL;"
                    if version == sqlite_store.SESSION_PARTICIPANTS_SCHEMA_VERSION
                    else sql,
                )
                for version, sql in migrations
            ),
        )
        store = SqliteSessionStore(path)
        with pytest.raises(sqlite3.OperationalError):
            await store.schema_version()
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA user_version").fetchone() == (35,)
        with closing(sqlite3.connect(path.with_suffix(".db.bak-35"))) as backup:
            assert backup.execute("PRAGMA user_version").fetchone() == (35,)
            assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    with closing(sqlite3.connect(path.with_suffix(".db.bak-35"))) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (35,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT COUNT(*) FROM messages").fetchone() == (1,)

    upgraded = await store.get(legacy.id)
    assert upgraded.role_ids == ()
    assert [message.text for message in upgraded.messages] == ["kept"]
    assert upgraded.agent_id == agent.id
    assert {participant.kind for participant in upgraded.participants} == {"user", "agent"}
    assert upgraded.agent_participant is not None
    assert upgraded.agent_participant.agent_id == agent.id
    assert await store.get_role(role.id) == role

    created = await store.create_for_agent(agent.id, role_ids=[role.id, role.id])
    assert created.role_ids == (role.id,)
    assert created.agent_participant.role_ids == (role.id,)
    await store.patch_role(
        role.id,
        lambda current: AgentRole(
            current.id, current.name, current.overrides.patch({"system_information": True})
        ),
    )
    await store.aclose()

    reopened = SqliteSessionStore(path)
    try:
        assert (await reopened.get(created.id)).role_ids == (role.id,)
        assert (await reopened.get(legacy.id)).role_ids == ()
        assert (await reopened.get_role(role.id)).overrides.system_information is True
        with closing(sqlite3.connect(path)) as db:
            rows = db.execute(
                "SELECT session_id, participant_id, role_id, position "
                "FROM session_participant_roles ORDER BY position"
            ).fetchall()
            assert rows == [(created.id, created.agent_participant.id, role.id, 0)]
            assert db.execute(
                "SELECT COUNT(*) FROM session_participants WHERE session_id IN (?, ?)",
                (created.id, legacy.id),
            ).fetchone() == (4,)
        await reopened.delete(created.id)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute(
                "SELECT COUNT(*) FROM session_participant_roles WHERE session_id = ?",
                (created.id,),
            ).fetchone() == (0,)
            assert db.execute(
                "SELECT COUNT(*) FROM session_participants WHERE session_id = ?", (created.id,)
            ).fetchone() == (0,)
    finally:
        await reopened.aclose()
