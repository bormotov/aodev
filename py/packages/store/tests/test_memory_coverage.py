"""Durable memory save coverage receipts."""

import sqlite3
from contextlib import closing
from pathlib import Path

from aodev_core.domain import MemoryInput, SaveCoverage
from aodev_store import SqliteMemoryStore, memory_sqlite


async def test_v2_memory_migration_adds_coverage_with_backup(tmp_path: Path, monkeypatch):
    path = tmp_path / "memory.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        for statement in (
            *memory_sqlite._INITIAL_SCHEMA,
            *memory_sqlite._ADD_PROVENANCE,
        ):
            db.execute(statement)
        db.execute("PRAGMA user_version = 2")
        db.execute(
            """INSERT INTO memory_entries (
                id, text, created_at, updated_at, scope_kind, binding_id,
                source_agent_id, source_session_id, source_workspace_id, source_project_id,
                source_user_id, metadata, deleted_at
            ) VALUES ('existing', 'existing', '2026-12-05', '2026-12-05', 'system', NULL,
                NULL, NULL, NULL, NULL, NULL, '{}', NULL)"""
        )
        db.commit()

    upgraded = SqliteMemoryStore(path)
    await upgraded.initialize()
    assert upgraded._path == path
    assert await upgraded.list_save_coverage("session") == ()
    assert [entry.text for entry in (await upgraded.list(10)).items] == ["existing"]
    with closing(sqlite3.connect(f"{path}.bak-2")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (2,)
        columns = {row[1] for row in backup.execute("PRAGMA table_info(memory_entries)")}
        assert "source_turn_id" not in columns


async def test_coverage_commits_with_entry_and_is_idempotent(tmp_path: Path):
    path = tmp_path / "memory.db"
    store = SqliteMemoryStore(path)
    entry = MemoryInput("summary")
    coverage = (
        SaveCoverage("session", 1, 2, operation_id="op"),
        SaveCoverage("session", 4, 5, operation_id="op"),
    )
    first = await store.add_if_absent_with_coverage(
        entry, timestamp="2026-12-05T00:00:00+00:00", coverage=coverage
    )

    def shape(items):
        return [
            (item.session_id, item.from_position, item.through_position, item.operation_id)
            for item in items
        ]

    assert first.created
    assert shape(await store.list_save_coverage("session")) == [
        ("session", 1, 2, "op"),
        ("session", 4, 5, "op"),
    ]

    second = await store.add_if_absent_with_coverage(
        entry, timestamp="2026-12-05T00:00:01+00:00", coverage=coverage
    )
    assert not second.created
    assert second.record.id == first.record.id
    assert shape(await store.list_save_coverage("session")) == [
        ("session", 1, 2, "op"),
        ("session", 4, 5, "op"),
    ]

    # The same coverage range is not recorded twice.
    await store.record_save_coverage(coverage[0])
    assert len(await store.list_save_coverage("session")) == 2


async def test_schema_version_is_current(tmp_path: Path):
    store = SqliteMemoryStore(tmp_path / "memory.db")
    await store.initialize()
    with closing(sqlite3.connect(tmp_path / "memory.db")) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (memory_sqlite.SCHEMA_VERSION,)
