"""Migration tests use real old databases and SQLite's on-disk backup."""

import asyncio
import json
import shutil
import sqlite3

import pytest
from aodev_core.errors import StorageError
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as store_module


def old_database(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    for version, sql in store_module.MIGRATIONS[:2]:
        conn.executescript(sql)
        conn.execute(f"PRAGMA user_version={version}")
    conn.execute(
        "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)",
        ("s", "a", '{"id":"a"}', "", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
    )
    conn.executemany(
        "INSERT INTO messages (session_id,seq,role,content,tool_calls,tool_call_id,created_at,id) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [
            ("s", 1, "user", "hello", "[]", None, "2026-01-01T00:00:00Z", "u"),
            ("s", 2, "system", "legacy", "[]", None, "2026-01-01T00:00:00Z", "sys"),
            ("s", 3, "tool", "orphan", "[]", None, "2026-01-01T00:00:00Z", "tool"),
            ("s", 4, "legacy", "unknown", "[]", None, "2026-01-01T00:00:00Z", "old"),
        ],
    )
    conn.commit()
    return conn


async def test_migration_preserves_wal_data_and_restorable_backup(tmp_path):
    path = tmp_path / "old.db"
    original = old_database(path)
    store = SqliteSessionStore(path)
    assert await store.schema_version() == 3
    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT id, role, content_json FROM messages ORDER BY seq").fetchall()
        assert [row[1] for row in rows] == ["user", "user", "user", "user"]
        assert [json.loads(row[2])[0]["text"] for row in rows] == [
            "hello",
            "legacy",
            "orphan",
            "unknown",
        ]
    with sqlite3.connect(str(path) + ".bak-2") as backup:
        assert backup.execute("PRAGMA user_version").fetchone()[0] == 2
        assert backup.execute("SELECT role, content FROM messages ORDER BY seq").fetchall()[1] == (
            "system",
            "legacy",
        )
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    original.close()
    restored = tmp_path / "restored.db"
    shutil.copyfile(str(path) + ".bak-2", restored)
    with sqlite3.connect(restored) as db:
        assert db.execute("SELECT content FROM messages ORDER BY seq").fetchone()[0] == "hello"


async def test_existing_backup_refuses_migration(tmp_path):
    path = tmp_path / "old.db"
    old_database(path).close()
    backup = tmp_path / "old.db.bak-2"
    backup.write_text("do not overwrite")
    with pytest.raises(StorageError):
        await SqliteSessionStore(path).schema_version()
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    assert backup.read_text() == "do not overwrite"


async def test_migration_failure_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old_database(path).close()
    monkeypatch.setattr(
        store_module,
        "MIGRATIONS",
        (*store_module.MIGRATIONS[:2], (3, "CREATE TABLE temp_change (x); INVALID SQL;")),
    )
    with pytest.raises(sqlite3.OperationalError):
        await SqliteSessionStore(path).schema_version()
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT content FROM messages ORDER BY seq").fetchone()[0] == "hello"
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='temp_change'").fetchone()


async def test_concurrent_open_creates_one_backup(tmp_path):
    path = tmp_path / "old.db"
    old_database(path).close()
    versions = await asyncio.gather(*(SqliteSessionStore(path).schema_version() for _ in range(2)))
    assert versions == [3, 3]
    assert (tmp_path / "old.db.bak-2").exists()
