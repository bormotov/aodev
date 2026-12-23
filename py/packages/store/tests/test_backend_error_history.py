"""Migration and persistence for backend failure history."""

import shutil
import sqlite3

import pytest
from aodev_core.authors import local_human_author
from aodev_core.domain import AgentConfig, Author, TextPart, Turn, UserMessage
from aodev_store import sqlite as sqlite_store
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


def _placement_columns(db: sqlite3.Connection) -> dict[str, str]:
    return {
        row[1]: row[2]
        for row in db.execute("PRAGMA table_info(turns)")
        if row[1] in {"backend_error_sequence", "after_message_id"} and row[3] == 0
    }


def _has_history_index(db: sqlite3.Connection) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'index' AND name = 'turns_backend_error_history'"
        ).fetchone()
        is not None
    )


async def test_fresh_backend_error_schema(tmp_path):
    path = tmp_path / "sessions.db"
    assert await SqliteSessionStore(path).schema_version() == sqlite_store.SCHEMA_VERSION
    with sqlite3.connect(path) as db:
        assert _placement_columns(db) == {
            "backend_error_sequence": "INTEGER",
            "after_message_id": "TEXT",
        }
        assert _has_history_index(db)
    assert not path.with_suffix(".db.bak-29").exists()


async def _create_legacy_failure(path, monkeypatch):
    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 29)
        old.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] <= 29),
        )
        store = SqliteSessionStore(path)
        session = await store.create(AgentConfig("agent", "Agent"))
        await store.admit_turn(
            Turn("legacy-failure", session.id, "running", input_message_id="original-input"),
            UserMessage("original-input", (TextPart("original"),)),
            expected_count=0,
        )
        assert await store.finish_turn(
            "legacy-failure",
            status="failed",
            reason="backend_error",
            error_kind="server_error",
            detail="original detail",
            finished_at="2026-11-11T15:35:01Z",
            source=Author("agent", "agent"),
        )
        return session.id, await store.get_turn("legacy-failure")


@pytest.mark.parametrize("fail_migration", [False, True])
async def test_migrate_backend_error_schema_preserves_legacy_rows(
    tmp_path, monkeypatch, fail_migration
):
    path = tmp_path / "sessions.db"
    session_id, original_turn = await _create_legacy_failure(path, monkeypatch)
    store = SqliteSessionStore(path)
    if fail_migration:
        version, sql = sqlite_store.MIGRATIONS[-1]
        with monkeypatch.context() as broken:
            broken.setattr(
                sqlite_store,
                "MIGRATIONS",
                (
                    *sqlite_store.MIGRATIONS[:-1],
                    (version, sql + "CREATE INDEX invalid ON missing_table(id);"),
                ),
            )
            with pytest.raises(sqlite3.OperationalError, match="missing_table"):
                await store.schema_version()
    else:
        assert await store.schema_version() == sqlite_store.SCHEMA_VERSION

    backup_path = path.with_suffix(".db.bak-29")
    assert backup_path.is_file()
    with sqlite3.connect(backup_path) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA user_version").fetchone() == (29,)
        assert _placement_columns(backup) == {}
        assert backup.execute("SELECT id, detail FROM turns").fetchall() == [
            ("legacy-failure", "original detail")
        ]
    if fail_migration:
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA user_version").fetchone() == (29,)
            assert _placement_columns(db) == {}
            assert not _has_history_index(db)
        path = tmp_path / "restored.db"
        shutil.copyfile(backup_path, path)
        store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await store.get_turn("legacy-failure") == original_turn
    assert [message.id for message in (await store.get(session_id)).messages] == ["original-input"]
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT backend_error_sequence, after_message_id FROM turns"
        ).fetchone() == (None, None)
        assert _has_history_index(db)


async def _branch(store: SqliteSessionStore, source_id: str, operation: str) -> Turn:
    return await store.admit_branch(
        source_id,
        local_human_author(),
        {
            "kind": "text",
            "operation_id": operation,
            "expected_boundary": await store.branch_boundary(source_id),
            "text": operation,
        },
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )


async def test_backend_errors_across_reopen_and_nested_branch_boundaries(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    root, _ = await _create_legacy_failure(path, monkeypatch)
    store = SqliteSessionStore(path)
    # Equal instants use turn ID as a tie-breaker, even with different offsets.
    for turn_id, input_id, finished_at in (
        ("legacy-z", "absent-id", "2026-11-11T19:35:01+04:00"),
        ("legacy-a", None, "2026-11-11T15:35:01.000Z"),
    ):
        await store.create_turn(
            Turn(
                turn_id,
                root,
                "failed",
                reason="backend_error",
                input_message_id=input_id,
                finished_at=finished_at,
            )
        )
    await store.create_turn(Turn("root-before", root, "running"))
    assert await store.finish_turn("root-before", status="failed", reason="backend_error")
    child = await _branch(store, root, "child")
    assert await store.finish_turn(child.id, status="failed", reason="backend_error")
    await store.create_turn(Turn("root-after", root, "running"))
    assert await store.finish_turn("root-after", status="failed", reason="backend_error")
    grandchild = await _branch(store, child.session_id, "grandchild")
    assert await store.finish_turn(grandchild.id, status="failed", reason="backend_error")
    await store.create_turn(Turn("child-after", child.session_id, "running"))
    assert await store.finish_turn("child-after", status="failed", reason="backend_error")

    reopened = SqliteSessionStore(path)

    async def read_pages(session_id: str) -> list[tuple[str, str | None]]:
        page = await reopened.list_backend_errors(session_id, 1)
        visible = []
        while True:
            (error,) = page.items
            visible.append((error.turn_id, error.after_message_id))
            if page.cursor is None:
                return visible
            page = await reopened.list_backend_errors(session_id, 1, page.cursor)

    assert await read_pages(root) == [
        ("legacy-a", None),
        ("legacy-failure", "original-input"),
        ("legacy-z", None),
        ("root-before", "original-input"),
        ("root-after", "original-input"),
    ]
    assert await read_pages(grandchild.session_id) == [
        ("root-before", "original-input"),
        (child.id, child.input_message_id),
        (grandchild.id, grandchild.input_message_id),
    ]
    await reopened.delete(grandchild.session_id)
    assert await reopened.get_turn(grandchild.id) is None
    assert [turn_id for turn_id, _ in await read_pages(child.session_id)] == [
        "root-before",
        child.id,
        "child-after",
    ]


async def test_backend_error_placement_rolls_back_with_terminal_transition(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AgentConfig("agent", "Agent"))
    await store.create_turn(Turn("turn", session.id, "running"))
    with sqlite3.connect(path) as db:
        db.execute(
            """
            CREATE TRIGGER reject_backend_error BEFORE UPDATE OF backend_error_sequence ON turns
            BEGIN
                SELECT RAISE(ABORT, 'failed placement');
            END
            """
        )
        before = db.execute("SELECT value FROM session_event_sequence").fetchone()

    with pytest.raises(sqlite3.IntegrityError, match="failed placement"):
        await store.finish_turn("turn", status="failed", reason="backend_error")
    reopened = SqliteSessionStore(path)
    assert (await reopened.get_turn("turn")).status == "running"
    assert (await reopened.list_backend_errors(session.id, 1)).items == ()
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM session_event_sequence").fetchone() == before
        db.execute("DROP TRIGGER reject_backend_error")
    assert await reopened.finish_turn("turn", status="failed", reason="backend_error")
    assert [
        entry.turn_id for entry in (await reopened.list_backend_errors(session.id, 1)).items
    ] == ["turn"]
