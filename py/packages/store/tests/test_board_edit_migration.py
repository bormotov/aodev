import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.domain import AgentConfig, Project, Turn
from aodev_core.errors import StorageError
from aodev_core.kanban import BoardTaskType
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store


@pytest.mark.parametrize("version", [47, 48])
async def test_board_edit_migration_retries_with_original_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: int
) -> None:
    path = tmp_path / "sessions.db"
    project = Project("project", "workspace", "Project")
    scope = (project.workspace_id, project.id)
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", version)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= version)
        )
        store = SqliteSessionStore(path)
        await store.create_project(project)
        await store.set_board_enabled(*scope, True)
        c1 = await store.create_board_card(*scope, creation_id="c1", title="No details")
        c2 = await store.create_board_card(
            *scope,
            creation_id="c2",
            title="Has details",
            description="Stored text",
            task_type=BoardTaskType.BUG,
        )
        await store.update_board_card_task_type(*scope, c2.id, BoardTaskType.FEATURE)
        session = await store.create(
            AgentConfig("agent", "Agent"), workspace_id=scope[0], project_id=scope[1]
        )
        now = datetime.now(UTC)
        await store.create_turn(Turn("turn", session.id, "running", now))
        approval = ToolApprovalRequest(
            "approval",
            session.id,
            "turn",
            session.agent_participants[0].id,
            "call",
            "echo",
            "echo",
            True,
            created_at=now.isoformat(),
            updated_at=now.isoformat(),
        )
        await store.create_tool_approval_request(approval)
        await store.aclose()

    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as failing:
        failing.setattr(
            sqlite_store,
            "MIGRATIONS",
            (*migrations, (sqlite_store.SCHEMA_VERSION + 1, "INVALID SQL;")),
        )
        interrupted = SqliteSessionStore(path)
        with pytest.raises((sqlite3.OperationalError, StorageError)):
            await interrupted.schema_version()
        await interrupted.aclose()

    backup = path.with_name(f"{path.name}.bak-{version}")
    original = backup.read_bytes()
    for existing_path in (path, backup):
        with closing(sqlite3.connect(existing_path)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone() == (version,)
            assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    for _ in range(2):
        upgraded = SqliteSessionStore(path)
        assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
        async with upgraded._connect() as conn:
            async with conn.execute(
                """SELECT id, revision, creation_title, creation_description, creation_task_type
                   FROM project_board_cards"""
            ) as rows:
                assert {tuple(row) for row in await rows.fetchall()} == {
                    (c1.id, 1, c1.title, None, "task"),
                    (c2.id, 1, c2.title, c2.description, "bug"),
                }
            async with conn.execute("SELECT COUNT(*) FROM project_board_edit_requests") as rows:
                assert tuple(await rows.fetchone()) == (0,)
        assert await upgraded.get_tool_approval_request(session.id, approval.id) == approval
        assert (await upgraded.get_board_card(*scope, c2.id)).task_type is BoardTaskType.FEATURE
        await upgraded.aclose()
    assert backup.read_bytes() == original


async def test_board_edit_schema_fresh_and_future_version(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    await store.aclose()
    assert not await asyncio.to_thread(lambda: list(tmp_path.glob("*.bak-*")))
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(f"PRAGMA user_version = {sqlite_store.SCHEMA_VERSION + 1}")
    future = SqliteSessionStore(path)
    with pytest.raises(StorageError, match="newer than this code understands"):
        await future.schema_version()
    await future.aclose()
