"""Migration tests use real old databases and SQLite's on-disk backup."""

import asyncio
import json
import shutil
import sqlite3

import pytest
from aodev_core.authors import (
    agent_author,
    builtin_tool_author,
    local_human_author,
    unknown_author,
)
from aodev_core.domain import AgentConfig, Turn
from aodev_core.errors import StorageError
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as store_module

TIMESTAMP = "2026-01-01T00:00:00Z"


async def test_turn_source_migration_preserves_legacy_turn_and_persists_new_source(tmp_path):
    path = tmp_path / "turns.db"
    legacy = ("legacy", "session-1", "failed", "backend_error", "timeout", "old detail")
    with sqlite3.connect(path) as old:
        for version, sql in store_module.MIGRATIONS[:4]:
            old.executescript(sql)
            old.execute(f"PRAGMA user_version={version}")
        old.execute(
            "INSERT INTO turns (id, session_id, status, reason, error_kind, detail) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            legacy,
        )

    store = SqliteSessionStore(path)
    assert await store.get_turn("legacy") == Turn(
        id="legacy",
        session_id="session-1",
        status="failed",
        reason="backend_error",
        error_kind="timeout",
        detail="old detail",
    )
    with sqlite3.connect(tmp_path / "turns.db.bak-4") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (4,)
        assert (
            backup.execute(
                "SELECT id, session_id, status, reason, error_kind, detail FROM turns"
            ).fetchone()
            == legacy
        )
    session = await store.create(AgentConfig("agent", "Agent"))
    await store.create_turn(Turn(id="new", session_id=session.id, status="running"))
    source = builtin_tool_author("fail")
    assert await store.finish_turn("new", status="failed", reason="tool_error", source=source)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert (await reopened.get_turn("new")).source == source
    await reopened.aclose()


def _text(text: str) -> str:
    return json.dumps([{"type": "text", "text": text}])


def _calls(*calls: tuple[str, str]) -> str:
    return json.dumps([{"id": call_id, "name": name, "arguments": {}} for call_id, name in calls])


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
    assert await store.schema_version() == store_module.SCHEMA_VERSION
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
    assert versions == [store_module.SCHEMA_VERSION] * 2
    assert (tmp_path / "old.db.bak-2").exists()


# -- author backfill -----------------------------------------------------


def typed_database(path, *, agent: str = '{"id": "agent-1", "name": "aodev"}'):
    """Create a database at the prior typed schema (version 3)."""

    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    for version, sql in store_module.MIGRATIONS[:3]:
        conn.executescript(sql)
        conn.execute(f"PRAGMA user_version={version}")
    conn.execute(
        "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)",
        ("s", "agent-1", agent, "", TIMESTAMP, TIMESTAMP),
    )
    conn.executemany(
        "INSERT INTO messages (session_id, seq, role, content_json, tool_calls, "
        "tool_call_id, created_at, id) VALUES (?,?,?,?,?,?,?,?)",
        [
            ("s", 1, "user", _text("hello"), "[]", None, TIMESTAMP, "u1"),
            ("s", 2, "assistant", _text(""), _calls(("call-1", "echo")), None, TIMESTAMP, "a1"),
            ("s", 3, "tool", _text("result"), "[]", "call-1", TIMESTAMP, "t1"),
            ("s", 4, "assistant", _text("hi"), "[]", None, TIMESTAMP, "a2"),
        ],
    )
    conn.commit()
    return conn


def message_columns(path) -> set[str]:
    with sqlite3.connect(path) as db:
        return {row[1] for row in db.execute("PRAGMA table_info(messages)")}


async def test_typed_schema_upgrade_backfills_authors(tmp_path):
    path = tmp_path / "typed.db"
    typed_database(path).close()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == store_module.SCHEMA_VERSION

    session = await store.get("s")
    assert [message.author for message in session.messages] == [
        local_human_author(),
        agent_author("agent-1"),
        builtin_tool_author("echo"),
        agent_author("agent-1"),
    ]


async def test_author_backfill_preserves_ids_roles_content_and_linkage(tmp_path):
    path = tmp_path / "typed.db"
    typed_database(path).close()

    store = SqliteSessionStore(path)
    session = await store.get("s")

    assert [message.id for message in session.messages] == ["u1", "a1", "t1", "a2"]
    assert [message.role for message in session.messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert [message.text for message in session.messages] == ["hello", "", "result", "hi"]
    assert session.messages[2].tool_call_id == "call-1"
    assert session.messages[1].tool_calls[0].id == "call-1"
    assert session.messages[1].tool_calls[0].name == "echo"


async def test_typed_schema_upgrade_takes_a_restorable_backup(tmp_path):
    path = tmp_path / "typed.db"
    typed_database(path).close()

    store = SqliteSessionStore(path)
    await store.schema_version()

    backup = tmp_path / "typed.db.bak-3"
    assert backup.exists()
    with sqlite3.connect(backup) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert "author_json" not in {row[1] for row in db.execute("PRAGMA table_info(messages)")}
        assert db.execute("SELECT content_json FROM messages ORDER BY seq").fetchall()[0][0] == (
            _text("hello")
        )

    restored = tmp_path / "restored.db"
    shutil.copyfile(str(backup), restored)
    with sqlite3.connect(restored) as db:
        assert db.execute("SELECT content_json FROM messages ORDER BY seq").fetchone()[0] == (
            _text("hello")
        )


async def test_existing_backup_refuses_the_author_migration(tmp_path):
    path = tmp_path / "typed.db"
    typed_database(path).close()
    backup = tmp_path / "typed.db.bak-3"
    backup.write_text("do not overwrite")

    with pytest.raises(StorageError):
        await SqliteSessionStore(path).schema_version()

    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    assert "author_json" not in message_columns(path)
    assert backup.read_text() == "do not overwrite"


async def test_author_backfill_failure_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "typed.db"
    typed_database(path).close()

    async def fail(self, conn):
        raise RuntimeError("backfill failed")

    monkeypatch.setattr(SqliteSessionStore, "_backfill_authors", fail)
    with pytest.raises(RuntimeError):
        await SqliteSessionStore(path).schema_version()

    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 4
        assert db.execute("SELECT content_json FROM messages ORDER BY seq").fetchall()[0][0] == (
            _text("hello")
        )
    assert "author_json" not in message_columns(path)


async def test_backfill_marks_unrecoverable_tool_results_as_unknown(tmp_path):
    path = tmp_path / "typed.db"
    conn = typed_database(path)
    conn.execute(
        "INSERT INTO messages (session_id, seq, role, content_json, tool_calls, "
        "tool_call_id, created_at, id) VALUES (?,?,?,?,?,?,?,?)",
        ("s", 5, "tool", _text("orphan"), "[]", "call-missing", TIMESTAMP, "t2"),
    )
    conn.commit()
    conn.close()

    store = SqliteSessionStore(path)
    session = await store.get("s")

    assert session.messages[4].author == unknown_author("tool")


async def test_backfill_uses_the_nearest_preceding_matching_call(tmp_path):
    path = tmp_path / "typed.db"
    conn = typed_database(path)
    # A second assistant reuses the call id with a different tool name.
    conn.execute(
        "INSERT INTO messages (session_id, seq, role, content_json, tool_calls, "
        "tool_call_id, created_at, id) VALUES (?,?,?,?,?,?,?,?)",
        ("s", 5, "assistant", _text(""), _calls(("call-1", "grep")), None, TIMESTAMP, "a3"),
    )
    conn.execute(
        "INSERT INTO messages (session_id, seq, role, content_json, tool_calls, "
        "tool_call_id, created_at, id) VALUES (?,?,?,?,?,?,?,?)",
        ("s", 6, "tool", _text("second"), "[]", "call-1", TIMESTAMP, "t2"),
    )
    conn.commit()
    conn.close()

    store = SqliteSessionStore(path)
    session = await store.get("s")

    # The first result resolves against the call that preceded it, the second
    # against the nearest preceding call that reused the same id.
    assert session.messages[2].author == builtin_tool_author("echo")
    assert session.messages[5].author == builtin_tool_author("grep")


async def test_backfill_without_agent_identity_marks_assistant_as_unknown(tmp_path):
    path = tmp_path / "typed.db"
    typed_database(path, agent="{}").close()

    store = SqliteSessionStore(path)
    session = await store.get("s")

    assert session.agent is None
    assert session.agent_id is not None
    assert (await store.get_agent(session.agent_id)).id == session.agent_id
    assert session.messages[1].author == unknown_author("assistant")
    assert session.messages[2].author == builtin_tool_author("echo")
    assert session.messages[0].author == local_human_author()


async def test_older_schema_upgrade_backfills_authors(tmp_path):
    path = tmp_path / "old.db"
    old_database(path).close()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == store_module.SCHEMA_VERSION

    session = await store.get("s")
    assert session.agent_id == "a"
    assert session.agent is not None and session.agent.model is None
    assert (await store.get_agent("a")).snapshot() == session.agent
    # The legacy roles were converted to user messages by the typed migration.
    assert [message.author for message in session.messages] == [local_human_author()] * 4
    assert (tmp_path / "old.db.bak-2").exists()
