import json
import sqlite3

import pytest
from aodev_core.error_reporting import disable_server_error_reporting
from aodev_store import SqliteSessionStore


@pytest.fixture(autouse=True)
def _reset_server_error_reporting():
    """Storage tests do not run as server reporting boundaries by default."""

    disable_server_error_reporting()
    yield
    disable_server_error_reporting()


@pytest.fixture
def seed_legacy_ideas_result():
    """Seed the old layout without using the current publication path."""

    async def seed(store, session_id: str, result_id: str, created_at: str) -> None:
        assert 45 <= await store.schema_version() <= 50
        async with store._agent_transaction() as conn:
            run = await (
                await conn.execute(
                    "SELECT * FROM project_board_runs WHERE session_id = ?", (session_id,)
                )
            ).fetchone()
            assert run is not None and run["task_type"] == "ideas"
            document = json.dumps(
                {
                    "id": result_id,
                    "card_id": run["card_id"],
                    "launch_id": run["launch_id"],
                    "created_at": created_at,
                    "options": [],
                    "failures": [],
                    "unscored_option_ids": [],
                }
            )
            await conn.execute(
                """INSERT INTO project_board_results
                   (id, project_id, card_id, launch_id, session_id, created_at, document_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    result_id,
                    run["project_id"],
                    run["card_id"],
                    run["launch_id"],
                    session_id,
                    created_at,
                    document,
                ),
            )
            await conn.execute(
                """UPDATE project_board_runs SET scenario_status = 'completed',
                       scenario_phase = 'publication',
                       scenario_completed_steps = scenario_total_steps
                   WHERE session_id = ?""",
                (session_id,),
            )
        await store.finish_turn(run["turn_id"], status="finished")

    return seed


@pytest.fixture
def board_event_count():
    async def count(store, project_id: str) -> int:
        async with store._connect() as conn:
            row = await (
                await conn.execute(
                    "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project_id,)
                )
            ).fetchone()
            return row[0]

    return count


@pytest.fixture
def check_publication_rollback(board_event_count):
    async def check(store, scope, card_id, session_id, publish):
        before = await store.get(session_id)
        events = await board_event_count(store, scope[1])
        async with store._agent_transaction() as conn:
            await conn.execute(
                """CREATE TRIGGER fail_publication BEFORE UPDATE OF scenario_status
                   ON project_board_runs
                   WHEN NEW.scenario_status = 'completed' AND EXISTS (
                       SELECT 1 FROM project_board_results
                       WHERE project_id = NEW.project_id AND card_id = NEW.card_id
                         AND launch_id = NEW.launch_id
                   )
                   BEGIN SELECT RAISE(ABORT, 'failure after result insertion'); END"""
            )
        with pytest.raises(sqlite3.IntegrityError, match="failure after result insertion"):
            await publish()
        assert (await store.get(session_id)).scenario == before.scenario
        assert await store.list_board_results(*scope) == []
        assert await board_event_count(store, scope[1]) == events

        reopened = type(store)(store.db_path)
        try:
            await reopened.interrupt_ideas_runs()
            [history] = await reopened.list_board_card_runs(*scope, card_id)
            assert history.scenario_status == "failed" and history.result_id is None
            assert await reopened.active_turn_for_session(session_id) is None
            assert await reopened.list_board_results(*scope) == []
            assert await board_event_count(reopened, scope[1]) == events + 1
        finally:
            await reopened.aclose()
        assert not await publish()
        assert await board_event_count(store, scope[1]) == events + 1

    return check


@pytest.fixture
def use_legacy_board_result_reads():
    def install(legacy):
        async def select(conn, project_id, result_id=None):
            if result_id is None:
                return await conn.execute(
                    """SELECT id, card_id, launch_id, created_at,
                              json_extract(document_json, '$.kind') AS kind
                       FROM project_board_results
                       WHERE project_id = ? ORDER BY created_at DESC, id DESC""",
                    (project_id,),
                )
            return await conn.execute(
                "SELECT document_json FROM project_board_results WHERE project_id = ? AND id = ?",
                (project_id, result_id),
            )

        legacy.setattr(SqliteSessionStore, "_select_board_result_documents", staticmethod(select))

    return install
