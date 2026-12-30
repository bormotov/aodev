import json
import sqlite3
from contextlib import closing

import pytest
from aodev_core.domain import Agent, Project, SessionAgentMemberConfig
from aodev_core.errors import StorageError
from aodev_core.kanban import BoardRunLaunch, BoardTaskType
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

SCOPE = ("workspace", "project")
NOW = "2026-12-29T01:02:03.456789+00:00"
LEGACY_COLUMNS = "id, project_id, card_id, launch_id, session_id, created_at, document_json"
LEGACY_RESULTS = f"SELECT {LEGACY_COLUMNS} FROM project_board_results ORDER BY id"
RUNS = "SELECT * FROM project_board_runs ORDER BY launch_id"
ROSTER = (SessionAgentMemberConfig("agent", "First"), SessionAgentMemberConfig("agent", "Second"))


async def create_board(store: SqliteSessionStore) -> None:
    await store.create_project(Project(SCOPE[1], SCOPE[0], "Project"))
    await store.set_board_enabled(*SCOPE, True)
    await store.create_agent(Agent("agent", "Agent"))


@pytest.fixture
async def old_board(tmp_path, monkeypatch, use_legacy_board_result_reads):
    path = tmp_path / "v50.db"
    with monkeypatch.context() as legacy:
        use_legacy_board_result_reads(legacy)
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 50)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(migration for migration in sqlite_store.MIGRATIONS if migration[0] <= 50),
        )
        store = SqliteSessionStore(path)
        await create_board(store)
        assert await store.schema_version() == 50
        assert not await store.list_board_results(*SCOPE)
        card = await store.create_board_card(
            *SCOPE, creation_id="source", title="Source", description="Brief"
        )
        saved = []
        for kind, content in (
            (BoardTaskType.IDEAS, {"options": [{"rank": 1, "authors": [{"name": "First"}]}]}),
            (BoardTaskType.REVIEW, {"kind": "review", "review": {"accepted_risk_ids": ["risk"]}}),
            (BoardTaskType.DEBATE, {"kind": "debate", "debate": {"stop_reason": "round_limit"}}),
        ):
            await store.update_board_card_task_type(*SCOPE, card.id, kind)
            launch = BoardRunLaunch(
                f"{kind}-launch",
                kind,
                card.description,
                ROSTER,
                holder_index=0 if kind == BoardTaskType.REVIEW else None,
                input_result_id=saved[-1][0] if saved else None,
            )
            run = await store.create_board_run(*SCOPE, card.id, launch)
            if saved:
                assert run.input_result_document == saved[-1][-1]
            result_id = f"result-{kind}"
            document = (
                json.dumps(
                    {
                        "id": result_id,
                        "launch_id": launch.launch_id,
                        "card_id": card.id,
                        "created_at": NOW,
                        "options": [],
                        "failures": [],
                        "unscored_option_ids": [],
                        **content,
                    },
                    indent=2,
                )
                + "\n"
            )
            record = (result_id, SCOPE[1], card.id, launch.launch_id, run.session_id, NOW, document)
            async with store._agent_transaction() as conn:
                await conn.execute(
                    f"INSERT INTO project_board_results ({LEGACY_COLUMNS}) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    record,
                )
                await conn.execute(
                    """UPDATE project_board_runs
                       SET scenario_status = 'completed', scenario_phase = 'publication'
                       WHERE session_id = ?""",
                    (run.session_id,),
                )
            await store.finish_turn(run.turn_id, status="finished")
            saved.append(record)

        await store.update_board_card_task_type(*SCOPE, card.id, BoardTaskType.BUG)
        await store.create_project(Project("destination", SCOPE[0], "Destination"))
        await store.update_session(
            saved[1][4], project_id="destination", workspace_id=SCOPE[0], update_project=True
        )
        await store.delete(saved[0][4])
        summaries = await store.list_board_results(*SCOPE)
        await store.aclose()
    return path, sorted(saved), summaries


async def test_v50_to_current_preserves_results_snapshots_and_original_backup(
    old_board, monkeypatch
) -> None:
    path, saved, summaries = old_board
    backup = path.with_name(f"{path.name}.bak-50")
    with closing(sqlite3.connect(path)) as conn:
        before_runs = conn.execute(RUNS).fetchall()
        assert conn.execute(LEGACY_RESULTS).fetchall() == saved

    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as broken:
        broken.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                (version, sql + "INVALID SQL;" if version == 52 else sql)
                for version, sql in migrations
            ),
        )
        with pytest.raises(sqlite3.OperationalError):
            await SqliteSessionStore(path).schema_version()
    with closing(sqlite3.connect(path)) as original:
        assert original.execute("PRAGMA user_version").fetchone() == (50,)
        assert original.execute(LEGACY_RESULTS).fetchall() == saved
        assert original.execute(RUNS).fetchall() == before_runs
        assert "kind" not in {
            row[1] for row in original.execute("PRAGMA table_info(project_board_results)")
        }

    backup_bytes = backup.read_bytes()
    with closing(sqlite3.connect(backup)) as original:
        assert original.execute("PRAGMA user_version").fetchone() == (50,)
        assert original.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert original.execute(LEGACY_RESULTS).fetchall() == saved
        assert original.execute(RUNS).fetchall() == before_runs

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await upgraded.list_board_results(*SCOPE) == summaries
    assert [item["id"] for item in summaries] == ["result-review", "result-ideas", "result-debate"]
    assert "kind" not in summaries[1]
    for result_id, _, card_id, launch_id, _, _, raw in saved:
        assert await upgraded.get_board_result(*SCOPE, result_id) == json.loads(raw)
        history = {
            entry.launch_id: entry for entry in await upgraded.list_board_card_runs(*SCOPE, card_id)
        }
        assert history[launch_id].result_id == result_id
    assert not history["ideas-launch"].available
    assert (await upgraded.get(history["review-launch"].session_id)).project_id == "destination"
    await upgraded.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.schema_version() == sqlite_store.SCHEMA_VERSION
    await reopened.aclose()
    assert backup.read_bytes() == backup_bytes
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute(LEGACY_RESULTS).fetchall() == saved
        assert conn.execute(RUNS).fetchall() == [(*row, None, None, None) for row in before_runs]
        assert conn.execute(
            "SELECT kind, author_json, summary FROM project_board_results ORDER BY id"
        ).fetchall() == [("debate", None, None), ("ideas", None, None), ("review", None, None)]


async def test_fresh_result_constraints(tmp_path) -> None:
    path = tmp_path / "fresh.db"
    store = SqliteSessionStore(path)
    await create_board(store)
    await check_result_constraints(store)


async def test_upgraded_result_constraints(old_board) -> None:
    path, _, _ = old_board
    await check_result_constraints(SqliteSessionStore(path))


async def check_result_constraints(store: SqliteSessionStore) -> None:
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    card = await store.create_board_card(
        *SCOPE,
        creation_id="constraint-source",
        title="Source",
        description="Brief",
        task_type=BoardTaskType.IDEAS,
    )
    run = await store.create_board_run(
        *SCOPE, card.id, BoardRunLaunch("constraint-launch", BoardTaskType.IDEAS, "Brief", ROSTER)
    )
    async with store._agent_transaction() as conn:
        insert = """INSERT INTO project_board_results
            (id, project_id, card_id, kind, created_at, launch_id, session_id,
             document_json, summary, sequence)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
        base = ("new", SCOPE[1], card.id, "ideas", NOW)
        scenario = ("constraint-launch", run.session_id, '{"options":[]}', None)
        for suffix in (
            ("constraint-launch", None, scenario[2], None),
            (None, run.session_id, scenario[2], None),
            (None, None, scenario[2], None),
            (*scenario[:2], None, "Summary only"),
            (*scenario[:2], "[", None),
            (*scenario[:2], "[]", None),
            (*scenario[:2], "{ }", None),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                await conn.execute(insert, (*base, *suffix, 1))
        text_result = (*base[:3], "summary", NOW, None, None, None, "Completed", 1)
        await conn.execute(insert, text_result)
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute(insert, ("orphan", SCOPE[1], "absent", *text_result[3:]))
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute(insert, ("empty", *text_result[1:-2], "\t\n", 2))
        await conn.execute(insert, ("scenario", *base[1:], *scenario, 2))
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute(insert, ("duplicate", *base[1:], *scenario, 3))
        async with conn.execute(
            "PRAGMA index_xinfo(project_board_results_project_created)"
        ) as cursor:
            assert [
                (row["name"], row["desc"]) for row in await cursor.fetchall() if row["key"]
            ] == [
                ("project_id", 0),
                ("created_at", 1),
                ("id", 1),
            ]
        await conn.execute("DELETE FROM project_board_cards WHERE id = ?", (card.id,))
        assert (
            await (
                await conn.execute(
                    "SELECT id FROM project_board_results WHERE card_id = ?", (card.id,)
                )
            ).fetchall()
            == []
        )
    await store.aclose()


async def test_result_upgrade_rejects_an_invalid_existing_backup(old_board) -> None:
    path, saved, _ = old_board
    backup = path.with_name(f"{path.name}.bak-50")
    with closing(sqlite3.connect(backup)) as conn:
        conn.execute("PRAGMA user_version = 49")
    backup_bytes = backup.read_bytes()
    with pytest.raises(StorageError, match="backup verification failed"):
        await SqliteSessionStore(path).schema_version()
    assert backup.read_bytes() == backup_bytes
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (50,)
        assert conn.execute(LEGACY_RESULTS).fetchall() == saved


async def test_result_upgrade_refuses_unknown_legacy_kind_and_newer_database(old_board) -> None:
    path, _, _ = old_board
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""UPDATE project_board_results
            SET document_json = json_set(document_json, '$.kind', 'unknown')
            WHERE id = 'result-ideas'""")
    with pytest.raises(sqlite3.IntegrityError):
        await SqliteSessionStore(path).schema_version()
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (50,)
        assert conn.execute("SELECT COUNT(*) FROM project_board_results").fetchone() == (3,)
        newer = sqlite_store.SCHEMA_VERSION + 1
        conn.execute(f"PRAGMA user_version = {newer}")
    with pytest.raises(StorageError, match=f"schema version {newer} is newer"):
        await SqliteSessionStore(path).schema_version()
    assert not path.with_name(f"{path.name}.bak-53").exists()
