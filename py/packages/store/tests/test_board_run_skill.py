import asyncio
import sqlite3
from contextlib import asynccontextmanager, closing
from dataclasses import replace

import aiosqlite
import pytest
from aodev_core.domain import Agent, Project, SessionAgentMemberConfig, Skill, TextPart
from aodev_core.errors import StorageError
from aodev_core.kanban import BoardRequestedSkill, BoardRunConflict, BoardRunLaunch, BoardTaskType
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store
from test_board_edit_storage import PROJECT, USER, WORKSPACE

SCOPE = (WORKSPACE, PROJECT)
BRIEF = " \t/compact\n@agent "
MEMBER = SessionAgentMemberConfig("agent", "Agent")
OPENING = 'Use the Skill "First" for this task.\n\n' + BRIEF


class MemorySqliteBoardStore(SqliteSessionStore):
    """Exercise SQLite board methods against one transient SQLite database."""

    def __init__(self, connection):
        super().__init__(":memory:")
        self.connection = connection
        self.lock = asyncio.Lock()

    @asynccontextmanager
    async def _connect(self):
        active = self._active_configuration_connection()
        if active is not None:
            yield active
            return
        async with self.lock:
            try:
                yield self.connection
            finally:
                if self.connection.in_transaction:
                    await self.connection.rollback()


@pytest.fixture(params=["file", "memory"])
async def store(request, tmp_path):
    if request.param == "file":
        yield SqliteSessionStore(tmp_path / "session.sqlite")
    else:
        async with aiosqlite.connect(":memory:") as conn:
            conn.row_factory = aiosqlite.Row
            owner = MemorySqliteBoardStore(conn)
            await owner._apply_settings(conn)
            await owner._apply_migrations(conn)
            yield owner


async def setup(store):
    await store.create_project(Project(PROJECT, WORKSPACE, "Project"))
    await store.set_board_enabled(*SCOPE, True)
    await store.create_agent(Agent(MEMBER.agent_id, MEMBER.display_name))
    return await store.create_board_card(
        *SCOPE, creation_id="card", title="Work", description=BRIEF
    )


def request(key, skill_ref=None):
    return BoardRunLaunch(
        key, BoardTaskType.TASK, None, (MEMBER,), work_actor=USER, skill_ref=skill_ref
    )


async def test_run_skill_history_keeps_per_launch_provenance(store):
    card = await setup(store)
    first_skill = await store.create_skill(Skill("first", "First", "Use first", "First body"))
    second_skill = await store.create_skill(Skill("second", "Second", "Use second", "Second body"))

    async def admit(skill):
        ref = "/" + skill.name

        async def resolve(agent, roles):
            live = await store.get_skill(skill.id)
            return BoardRequestedSkill(ref, live.name), None

        return await store.create_board_run(
            *SCOPE, card.id, request(skill.id, ref), resolve_skill=resolve
        )

    first, second = await asyncio.gather(admit(first_skill), admit(second_skill))
    assert (await store.get(first.session_id)).messages[0].content == (TextPart(OPENING),)
    await store.update_skill(replace(first_skill, name="Renamed"))
    await store.delete_skill(second_skill.id)
    assert await store.finish_turn(second.turn_id, status="cancelled")
    assert await store.finish_turn(first.turn_id, status="failed")
    manual = await store.start_board_work(*SCOPE, card.id, USER, "take")
    finish = await store.finish_board_work(
        *SCOPE, card.id, manual.work.worker.id, USER, "finish", "Done"
    )
    assert finish.result.requested_skill is None
    await store.delete(first.session_id)
    await store.delete(second.session_id)

    old = await store.create_board_run(*SCOPE, card.id, request("third"))
    snapshot = (await store.list_board_work_results(old.session_id, old.worker_id)).items
    page = (await store.list_card_results(*SCOPE, card.id)).items
    assert tuple(reversed(page)) == snapshot
    assert [(item.outcome, item.requested_skill) for item in page] == [
        ("completed", None),
        ("failed", first.requested_skill),
        ("cancelled", second.requested_skill),
    ]
    history = {item.launch_id: item for item in await store.list_board_card_runs(*SCOPE, card.id)}
    assert history[first.launch_id].requested_skill == BoardRequestedSkill("/First", "First")
    assert history[second.launch_id].requested_skill == BoardRequestedSkill("/Second", "Second")
    assert not history[first.launch_id].available and not history[second.launch_id].available
    assert history[old.launch_id].requested_skill is None


async def test_v53_run_upgrade_preserves_fingerprint_and_verified_backup(tmp_path, monkeypatch):
    path = tmp_path / "session.sqlite"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 53)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] <= 53),
        )
        old = SqliteSessionStore(path)
        card = await setup(old)
        launched = await old.create_board_run(*SCOPE, card.id, request("legacy"))
        result = await old.finish_board_work(
            *SCOPE, card.id, launched.worker_id, USER, "finish", "Done"
        )

    owner = SqliteSessionStore(path)
    with monkeypatch.context() as broken:
        broken.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                (version, sql + " SELECT no_such_column;" if version == 54 else sql)
                for version, sql in sqlite_store.MIGRATIONS
            ),
        )
        with pytest.raises(sqlite3.OperationalError, match="no_such_column"):
            await owner.get(launched.session_id)

    backup = path.with_suffix(".sqlite.bak-53")
    backup_bytes = backup.read_bytes()
    for database in (path, backup):
        with closing(sqlite3.connect(database)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone() == (53,)
            assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute(
                "SELECT launch_id, worker_id FROM project_board_runs"
            ).fetchone() == (launched.launch_id, launched.worker_id)
            assert "skill_ref" not in {
                row[1] for row in conn.execute("PRAGMA table_info(project_board_runs)")
            }

    for reopened in (owner, SqliteSessionStore(path)):
        replay = await reopened.create_board_run(*SCOPE, card.id, request("legacy"))
        assert replay.replayed and replay.session_id == launched.session_id
        assert replay.requested_skill is None and replay.worker_id == launched.worker_id
        with pytest.raises(BoardRunConflict):
            await reopened.create_board_run(*SCOPE, card.id, request("legacy", "/first"))
        assert (await reopened.list_card_results(*SCOPE, card.id)).items == (result.result,)
    assert backup.read_bytes() == backup_bytes
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (sqlite_store.SCHEMA_VERSION,)
        assert conn.execute("SELECT skill_ref, skill_name FROM project_board_runs").fetchone() == (
            None,
            None,
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE project_board_runs SET skill_ref = '/first'")
        conn.rollback()
        conn.execute(f"PRAGMA user_version = {sqlite_store.SCHEMA_VERSION + 1}")
    with pytest.raises(StorageError, match="newer"):
        await SqliteSessionStore(path).get(launched.session_id)
