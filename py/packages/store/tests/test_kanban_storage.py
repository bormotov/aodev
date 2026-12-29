import asyncio
import hashlib
import json
import sqlite3
from contextlib import asynccontextmanager, closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.authors import agent_author, local_human_author
from aodev_core.domain import Agent, AgentConfig, Project, SessionAgentMemberConfig, Turn
from aodev_core.errors import ProjectInUse, ProjectNotFound
from aodev_core.kanban import (
    BoardCard,
    BoardCardNotFound,
    BoardColumnNotFound,
    BoardCreationConflict,
    BoardMoveConflict,
    BoardResultNotFound,
    BoardRunAdmission,
    BoardRunConflict,
    BoardRunLaunch,
    BoardSessionLaunch,
    BoardSessionState,
    BoardTaskType,
    BoardTaskTypeConflict,
    BoardUnavailable,
    ProjectBoardStore,
    recent_board_sessions,
)
from aodev_core.scenario_runs import ScenarioPhase, ScenarioStatus
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store


async def test_v25_migrates_projects_and_sessions_with_a_verified_v24_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    project = Project("project", "workspace", "Directoryless")
    sibling = Project("sibling", project.workspace_id, "With directory", str(tmp_path))
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 24)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 24)
        )
        old = SqliteSessionStore(path)
        await old.create_project(project)
        await old.create_project(sibling)
        session = await old.create(
            AgentConfig("agent", "Agent"),
            workspace_id=project.workspace_id,
            project_id=project.id,
        )
        await old.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert not await upgraded.is_board_enabled(project.workspace_id, project.id)
    await upgraded.set_board_enabled(project.workspace_id, project.id, True)
    await upgraded.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.list_projects() == (replace(project, board_enabled=True), sibling)
    restored = await reopened.get(session.id)
    assert replace(restored, participants=(), selected_participant_ids=()) == replace(
        session, participants=(), selected_participant_ids=()
    )
    assert {participant.kind for participant in restored.participants} == {"user", "agent"}
    assert restored.selected_participant_ids == tuple(
        participant.id for participant in restored.agent_participants
    )
    assert await reopened.is_board_enabled(project.workspace_id, project.id)
    assert not await reopened.is_board_enabled(sibling.workspace_id, sibling.id)
    async with reopened._connect() as conn:
        async with conn.execute(
            "SELECT role, label FROM project_board_columns WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert {tuple(row) for row in await cursor.fetchall()} == {
                ("backlog", "Backlog"),
                ("in_progress", "In progress"),
                ("done", "Done"),
            }
    await reopened.aclose()

    with closing(sqlite3.connect(f"{path}.bak-24")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (24,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA foreign_key_check").fetchall() == []
        assert backup.execute("SELECT id FROM projects ORDER BY id").fetchall() == [
            (project.id,),
            (sibling.id,),
        ]
        assert backup.execute("SELECT id, project_id FROM sessions").fetchone() == (
            session.id,
            project.id,
        )
        assert (
            backup.execute(
                "SELECT name FROM sqlite_master WHERE name = 'project_boards'"
            ).fetchone()
            is None
        )


async def test_v44_migrates_board_types_and_empty_run_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    enabled = Project("enabled", "workspace", "Enabled")
    disabled = Project("disabled", "workspace", "Disabled")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", sqlite_store.GROUP_MENTIONS_SCHEMA_VERSION)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                m
                for m in sqlite_store.MIGRATIONS
                if m[0] <= sqlite_store.GROUP_MENTIONS_SCHEMA_VERSION
            ),
        )
        old = SqliteSessionStore(path)
        for project in (enabled, disabled):
            await old.create_project(project)
            await old.set_board_enabled(project.workspace_id, project.id, True)
        enabled_card = await old.create_board_card(
            "workspace", enabled.id, creation_id="enabled-card", title="Enabled card"
        )
        disabled_card = await old.create_board_card(
            "workspace", disabled.id, creation_id="disabled-card", title="Disabled card"
        )
        await old.set_board_enabled("workspace", disabled.id, False)
        await old.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await upgraded.is_board_enabled("workspace", enabled.id)
    assert not await upgraded.is_board_enabled("workspace", disabled.id)
    assert (
        await upgraded.get_board_card("workspace", enabled.id, enabled_card.id)
    ).task_type is BoardTaskType.TASK
    with pytest.raises(BoardUnavailable):
        await upgraded.get_board_card("workspace", disabled.id, disabled_card.id)
    assert await upgraded.create_board_card(
        "workspace", enabled.id, creation_id="enabled-card", title="Enabled card"
    ) == BoardCard(
        enabled_card.id,
        enabled_card.column_id,
        enabled_card.title,
        enabled_card.description,
        enabled_card.taker,
        BoardTaskType.TASK,
    )
    async with upgraded._connect() as conn:
        async with conn.execute(
            "SELECT task_type, creation_task_type FROM project_board_cards ORDER BY project_id"
        ) as cursor:
            assert [tuple(row) for row in await cursor.fetchall()] == [
                ("task", "task"),
                ("task", "task"),
            ]
        async with conn.execute("SELECT COUNT(*) FROM project_board_runs") as cursor:
            assert (await cursor.fetchone())[0] == 0
    await upgraded.aclose()

    reopened = SqliteSessionStore(path)
    assert (
        await reopened.get_board_card("workspace", enabled.id, enabled_card.id)
    ).task_type is BoardTaskType.TASK
    assert not await reopened.is_board_enabled("workspace", disabled.id)
    await reopened.aclose()
    with closing(sqlite3.connect(f"{path}.bak-43")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (43,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)


async def test_v45_preserves_runs_and_adds_scenario_storage_constraints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    project = Project("project", "workspace", "Project")
    disabled = Project("disabled", "workspace", "Disabled")
    with monkeypatch.context() as legacy:
        legacy.setattr(
            sqlite_store, "SCHEMA_VERSION", sqlite_store.PROJECT_BOARD_RUNS_SCHEMA_VERSION
        )
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                m
                for m in sqlite_store.MIGRATIONS
                if m[0] <= sqlite_store.PROJECT_BOARD_RUNS_SCHEMA_VERSION
            ),
        )
        old = SqliteSessionStore(path)
        await old.create_project(project)
        await old.create_project(disabled)
        await old.set_board_enabled("workspace", project.id, True)
        await old.set_board_enabled("workspace", disabled.id, True)
        disabled_card = await old.create_board_card(
            "workspace", disabled.id, creation_id="disabled-card", title="Disabled card"
        )
        await old.set_board_enabled("workspace", disabled.id, False)
        card = await old.create_board_card(
            "workspace", project.id, creation_id="card", title="Card", description="Do work"
        )
        launch = BoardRunLaunch(
            "legacy-launch",
            BoardTaskType.TASK,
            "Do work",
            (SessionAgentMemberConfig("agent", "Writer"),),
        )
        request_digest = hashlib.sha256(
            json.dumps(
                {
                    "task_type": launch.task_type.value,
                    "description": launch.description,
                    "participants": [
                        {
                            "agent_id": member.agent_id,
                            "display_name": member.display_name,
                            "role_ids": member.role_ids,
                        }
                        for member in launch.participants
                    ],
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        async with old._connect() as conn:
            await conn.execute(
                """INSERT INTO project_board_runs
                   (project_id, card_id, launch_id, request_digest, task_type,
                    session_id, turn_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    project.id,
                    card.id,
                    launch.launch_id,
                    request_digest,
                    launch.task_type.value,
                    "legacy-session",
                    "legacy-turn",
                    "2026-12-26T12:00:00Z",
                ),
            )
            await conn.commit()
        await old.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    retry = await upgraded.create_board_run("workspace", project.id, card.id, launch)
    assert retry.replayed
    assert (retry.session_id, retry.turn_id) == ("legacy-session", "legacy-turn")
    assert (
        await upgraded.get_board_card("workspace", project.id, card.id)
    ).task_type is BoardTaskType.TASK
    with pytest.raises(BoardUnavailable):
        await upgraded.get_board_card("workspace", disabled.id, disabled_card.id)
    await upgraded.set_board_enabled("workspace", disabled.id, True)
    assert (
        await upgraded.get_board_card("workspace", disabled.id, disabled_card.id) == disabled_card
    )
    await upgraded.set_board_enabled("workspace", disabled.id, False)
    await upgraded.update_board_card_task_type(
        "workspace", project.id, card.id, BoardTaskType.IDEAS
    )
    async with upgraded._connect() as conn:
        async with conn.execute("PRAGMA foreign_key_check") as cursor:
            assert await cursor.fetchall() == []
        async with conn.execute("PRAGMA index_list(project_board_cards)") as cursor:
            assert "project_board_cards_column" in {row[1] for row in await cursor.fetchall()}
        async with conn.execute("PRAGMA table_info(project_board_runs)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
            assert {
                "max_proposals",
                "input_result_id",
                "input_snapshot_json",
                "scenario_phase",
            } <= columns
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute(
                "UPDATE project_board_cards SET task_type = 'unknown' WHERE id = ?", (card.id,)
            )
    history_after_chat_delete = await upgraded.list_board_card_runs(
        "workspace", project.id, card.id
    )
    assert len(history_after_chat_delete) == 1
    assert not history_after_chat_delete[0].available
    await upgraded.delete_project("workspace", project.id)
    async with upgraded._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_runs WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == 0
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_results WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == 0
    await upgraded.aclose()

    with closing(sqlite3.connect(f"{path}.bak-44")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (44,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA foreign_key_check").fetchall() == []
        assert backup.execute("SELECT launch_id, task_type FROM project_board_runs").fetchone() == (
            launch.launch_id,
            "task",
        )


async def test_ideas_launch_replay_and_result_snapshot_are_atomic(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(Project("project", "workspace", "Project"))
    foreign_project = await store.create_project(Project("foreign", "workspace", "Foreign"))
    scope = ("workspace", project.id)
    foreign_scope = ("workspace", foreign_project.id)
    await store.set_board_enabled(*scope, True)
    await store.set_board_enabled(*foreign_scope, True)
    agent = await store.create_agent(Agent("agent", "Agent"))
    source = await store.create_board_card(
        *scope, creation_id="source", title="Source", description="Source brief"
    )
    target = await store.create_board_card(
        *scope,
        creation_id="target",
        title="Target",
        description="Keep the target brief literal.",
        task_type=BoardTaskType.IDEAS,
    )
    foreign_card = await store.create_board_card(
        *foreign_scope, creation_id="foreign-source", title="Foreign", description="Foreign brief"
    )
    source_launch = BoardRunLaunch(
        "source-launch",
        BoardTaskType.TASK,
        "Source brief",
        (SessionAgentMemberConfig(agent.id, "Writer"),),
    )
    foreign_launch = BoardRunLaunch(
        "foreign-launch",
        BoardTaskType.TASK,
        "Foreign brief",
        (SessionAgentMemberConfig(agent.id, "Writer"),),
    )
    source_run = await store.create_board_run(*scope, source.id, source_launch)
    foreign_run = await store.create_board_run(*foreign_scope, foreign_card.id, foreign_launch)
    tie_launch = replace(source_launch, launch_id="tie-launch")
    tie_run = await store.create_board_run(*scope, source.id, tie_launch)
    async with store._connect() as conn:
        await conn.execute(
            """INSERT INTO project_board_results
               (id, project_id, card_id, launch_id, session_id, created_at,
                document_json, kind, sequence)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'ideas', 1)""",
            (
                "result-local",
                project.id,
                source.id,
                source_launch.launch_id,
                source_run.session_id,
                "2026-12-26T12:00:00Z",
                '{"title":"Saved document"}',
            ),
        )
        await conn.execute(
            """INSERT INTO project_board_results
               (id, project_id, card_id, launch_id, session_id, created_at,
                document_json, kind, sequence)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'ideas', 1)""",
            (
                "result-foreign",
                foreign_project.id,
                foreign_card.id,
                foreign_launch.launch_id,
                foreign_run.session_id,
                "2026-12-26T12:00:00Z",
                '{"title":"Foreign document"}',
            ),
        )
        await conn.execute(
            """INSERT INTO project_board_results
               (id, project_id, card_id, launch_id, session_id, created_at,
                document_json, kind, sequence)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'ideas', 2)""",
            (
                "result-z",
                project.id,
                source.id,
                tie_launch.launch_id,
                tie_run.session_id,
                "2026-12-26T12:00:00Z",
                '{"kind":"ideas","title":"Tagged document"}',
            ),
        )
        await conn.execute(
            """INSERT INTO project_board_results
               (id, project_id, card_id, created_at, kind, summary, sequence)
               VALUES ('summary-only', ?, ?, '2026-12-26T12:00:00Z', 'summary', 'Completed', 3)""",
            (project.id, source.id),
        )
        await conn.commit()

    tagged, legacy = await store.list_board_results(*scope)
    assert [tagged["id"], legacy["id"]] == ["result-z", "result-local"]
    assert tagged["kind"] == "ideas"
    assert legacy == {
        "id": "result-local",
        "card_id": source.id,
        "launch_id": source_launch.launch_id,
        "created_at": "2026-12-26T12:00:00Z",
    }
    assert await store.get_board_result(*scope, "result-local") == {"title": "Saved document"}
    with pytest.raises(BoardResultNotFound):
        await store.get_board_result(*scope, "summary-only")
    with pytest.raises(BoardResultNotFound):
        await store.get_board_result(*foreign_scope, "result-local")
    await store.finish_turn(source_run.turn_id, status="finished")
    await store.delete(source_run.session_id)
    assert await store.list_board_results(*scope) == [tagged, legacy]
    await store.set_board_enabled(*scope, False)
    with pytest.raises(BoardUnavailable):
        await store.list_board_results(*scope)
    with pytest.raises(BoardUnavailable):
        await store.get_board_result(*scope, "result-local")
    members = (
        SessionAgentMemberConfig(agent.id, "First"),
        SessionAgentMemberConfig(agent.id, "Second"),
    )
    launch = BoardRunLaunch(
        "ideas-launch",
        BoardTaskType.IDEAS,
        "Keep the target brief literal.",
        members,
        input_result_id="result-local",
    )
    with pytest.raises(BoardUnavailable):
        await store.create_board_run(*scope, target.id, launch)
    await store.set_board_enabled(*scope, True)
    assert await store.list_board_results(*scope) == [tagged, legacy]
    admission = await store.create_board_run(*scope, target.id, launch)
    assert admission.input_result_id == "result-local"
    assert admission.input_result_document == '{"title":"Saved document"}'
    assert admission.session is not None
    assert admission.session.messages[0].content[0].text == "Keep the target brief literal."
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project.id,)
        ) as cursor:
            events_after_admission = (await cursor.fetchone())[0]
        async with conn.execute(
            "SELECT COUNT(*) FROM turns WHERE session_id = ?", (admission.session_id,)
        ) as cursor:
            turns_after_admission = (await cursor.fetchone())[0]
    retry = await store.create_board_run(
        *scope,
        target.id,
        replace(launch, max_proposals=3),
    )
    assert retry.replayed
    assert (retry.session_id, retry.turn_id) == (admission.session_id, admission.turn_id)
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == events_after_admission
        async with conn.execute(
            "SELECT COUNT(*) FROM turns WHERE session_id = ?", (admission.session_id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == turns_after_admission
    with pytest.raises(BoardRunConflict):
        await store.create_board_run(*scope, target.id, replace(launch, max_proposals=4))
    with pytest.raises(BoardRunConflict):
        await store.create_board_run(
            *scope, target.id, replace(launch, input_result_id="result-foreign")
        )

    history_before = await store.list_board_card_runs(*scope, target.id)
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE project_id = ?", (project.id,)
        ) as cursor:
            sessions_before = (await cursor.fetchone())[0]
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project.id,)
        ) as cursor:
            events_before = (await cursor.fetchone())[0]
    for missing in ("missing-result", "result-foreign", "summary-only"):
        invalid_launch = BoardRunLaunch(
            f"invalid-{missing}",
            BoardTaskType.IDEAS,
            "Keep the target brief literal.",
            members,
            input_result_id=missing,
        )
        with pytest.raises(BoardResultNotFound):
            await store.create_board_run(*scope, target.id, invalid_launch)
    assert await store.list_board_card_runs(*scope, target.id) == history_before
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == sessions_before
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == events_before
        async with conn.execute(
            "SELECT max_proposals, input_result_id, input_snapshot_json FROM project_board_runs "
            "WHERE launch_id = ?",
            (launch.launch_id,),
        ) as cursor:
            assert tuple(await cursor.fetchone()) == (
                3,
                "result-local",
                '{"title":"Saved document"}',
            )
    await store.aclose()


@pytest.mark.parametrize("competing", ["stop", "duplicate", "restart"])
async def test_scenario_publication_races_stop_and_cleans_private_work(
    tmp_path: Path, competing, board_event_count, check_publication_rollback
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = ("workspace", project.id)
    await store.set_board_enabled(*scope, True)
    agent = await store.create_agent(Agent("agent", "Agent"))
    card = await store.create_board_card(
        *scope,
        creation_id="ideas",
        title="Ideas",
        description="Brief stays in the message",
        task_type=BoardTaskType.IDEAS,
    )
    launch = BoardRunLaunch(
        "race",
        BoardTaskType.IDEAS,
        "Brief stays in the message",
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        ),
    )
    admission = await store.create_board_run(*scope, card.id, launch)
    assert admission.session is not None and admission.session.scenario is not None
    assert admission.session.scenario.phase is ScenarioPhase.PROPOSAL
    assert admission.session.scenario.total_steps == 2
    assert (await store.get(admission.session_id)).scenario == admission.session.scenario
    assert await store.save_board_run_private_response(
        admission.session_id, ScenarioPhase.PROPOSAL, "membership-a", '{"ideas":["private"]}'
    )
    for current, following in (
        (ScenarioPhase.PROPOSAL, ScenarioPhase.GROUPING),
        (ScenarioPhase.GROUPING, ScenarioPhase.SCORING),
        (ScenarioPhase.SCORING, ScenarioPhase.PUBLICATION),
    ):
        progress = await store.update_board_run_progress(
            admission.session_id,
            expected_phase=current,
            phase=following,
            completed_steps=0,
            total_steps=1,
            failure_count=0,
        )
        assert progress is not None and progress.phase is following

    created_at = datetime.now(UTC).isoformat()

    async def publish(result_id="result-race"):
        return await store.publish_board_run_result(
            admission.session_id, result_id, created_at, '{"title":"Published once"}'
        )

    if competing == "restart":
        await check_publication_rollback(store, scope, card.id, admission.session_id, publish)
        async with store._connect() as conn:
            row = await (
                await conn.execute("SELECT COUNT(*) FROM project_board_run_private")
            ).fetchone()
            assert row[0] == 0
        await store.aclose()
        return

    events_before = await board_event_count(store, project.id)
    other = (
        store.terminate_board_run(admission.session_id, ScenarioStatus.CANCELLED)
        if competing == "stop"
        else publish("duplicate")
    )
    first, second = await asyncio.gather(publish(), other)
    assert first != second
    published = first or competing == "duplicate"
    final = await store.get(admission.session_id)
    assert final.scenario is not None
    assert final.scenario.status is (
        ScenarioStatus.COMPLETED if published else ScenarioStatus.CANCELLED
    )
    assert (
        await store.publish_board_run_result(
            admission.session_id,
            "result-late",
            datetime.now(UTC).isoformat(),
            '{"title":"Late result"}',
        )
        is False
    )
    assert await store.terminate_board_run(admission.session_id, ScenarioStatus.CANCELLED) is False
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_results WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == int(published)
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_run_private WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == 0
    history = await store.list_board_card_runs(*scope, card.id)
    assert history[0].scenario_status == final.scenario.status.value
    assert (history[0].result_id is not None) is published
    assert history[0].result_id == final.scenario.result_id
    assert await board_event_count(store, project.id) == events_before + 1
    assert await store.active_turn_for_session(admission.session_id) is None
    await store.aclose()


async def test_board_workflow_and_creation_retries(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    peer = SqliteSessionStore(store.db_path)
    assert isinstance(store, ProjectBoardStore)
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    await store.set_board_enabled(*scope, True)
    initial = await store.get_board(*scope)
    backlog, doing, done = initial.columns
    assert [column.label for column in initial.columns] == ["Backlog", "In progress", "Done"]
    assert len({column.id for column in initial.columns}) == 3
    assert initial.cards == ()

    payload = {"title": "Shared title", "description": "Notes", "creation_id": "first"}
    card, retry = await asyncio.gather(
        store.create_board_card(*scope, **payload),
        peer.create_board_card(*scope, **payload),
    )
    assert card == retry
    assert (card.column_id, card.taker, card.task_type) == (backlog.id, None, BoardTaskType.TASK)
    with pytest.raises(BoardCreationConflict):
        await store.create_board_card(*scope, **(payload | {"description": None}))
    with pytest.raises(BoardCreationConflict):
        await store.create_board_card(*scope, **(payload | {"title": "Changed"}))
    second = await store.create_board_card(*scope, creation_id="second", title=card.title)
    assert second.id != card.id
    changed = await store.update_board_card_task_type(*scope, card.id, BoardTaskType.BUG)
    assert changed == replace(card, task_type=BoardTaskType.BUG)
    assert await store.create_board_card(*scope, **payload) == changed
    with pytest.raises(BoardCreationConflict):
        await store.create_board_card(*scope, **(payload | {"task_type": BoardTaskType.FEATURE}))

    with pytest.raises(BoardMoveConflict):
        await store.finish_board_card(*scope, card.id)
    assert await store.get_board_card(*scope, card.id) == changed
    agent = agent_author("agent")
    taken = await store.take_board_card(*scope, card.id, agent)
    assert taken == replace(changed, column_id=doing.id, taker=agent)
    with pytest.raises(BoardMoveConflict):
        await peer.take_board_card(*scope, card.id, local_human_author())
    assert await peer.get_board_card(*scope, card.id) == taken

    renamed = await peer.rename_board_column(*scope, doing.id, "Building")
    assert renamed == replace(doing, label="Building")
    renamed_board = await store.get_board(*scope)
    assert renamed_board.columns == (backlog, renamed, done)
    assert renamed_board.transitions == initial.transitions
    assert taken in renamed_board.cards
    # The independent participant can finish; only taking records an actor.
    finished = await peer.finish_board_card(*scope, card.id)
    assert finished == replace(taken, column_id=done.id)
    assert await store.create_board_card(*scope, **payload) == finished
    assert set((await store.get_board(*scope)).cards) == {finished, second}
    await peer.aclose()
    await store.aclose()


async def test_board_operations_are_scoped_to_project_and_workspace(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    first = await store.create_project(Project("one", "workspace", "First"))
    sibling = await store.create_project(Project("two", first.workspace_id, "Second"))
    first_scope = (first.workspace_id, first.id)
    sibling_scope = (sibling.workspace_id, sibling.id)
    for scope in (first_scope, sibling_scope):
        await store.set_board_enabled(*scope, True)
    card = await store.create_board_card(*first_scope, creation_id="first", title="First")
    sibling_card = await store.create_board_card(
        *sibling_scope, creation_id="first", title="Second"
    )
    assert sibling_card.id != card.id

    with pytest.raises(ProjectNotFound):
        await store.get_board("wrong-workspace", first.id)
    with pytest.raises(ProjectNotFound):
        await store.set_board_enabled("wrong-workspace", first.id, False)
    with pytest.raises(BoardColumnNotFound):
        await store.rename_board_column(*sibling_scope, card.column_id, "Changed")
    with pytest.raises(BoardCardNotFound):
        await store.get_board_card(*sibling_scope, card.id)
    with pytest.raises(BoardCardNotFound):
        await store.take_board_card(*sibling_scope, card.id, local_human_author())
    with pytest.raises(BoardCardNotFound):
        await store.finish_board_card(*sibling_scope, card.id)
    assert (await store.get_board(*first_scope)).cards == (card,)
    assert (await store.get_board(*sibling_scope)).cards == (sibling_card,)
    await store.aclose()


async def test_board_task_type_event_scope_and_run_history_availability(
    tmp_path: Path,
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    first = await store.create_project(Project("one", "workspace", "First"))
    sibling = await store.create_project(Project("two", "workspace", "Second"))
    first_scope = (first.workspace_id, first.id)
    sibling_scope = (sibling.workspace_id, sibling.id)
    for scope in (first_scope, sibling_scope):
        await store.set_board_enabled(*scope, True)
    card = await store.create_board_card(*first_scope, creation_id="first", title="First")
    sibling_card = await store.create_board_card(
        *sibling_scope, creation_id="first", title="Second"
    )

    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (first.id,)
        ) as cursor:
            before = (await cursor.fetchone())[0]
    changed = await store.update_board_card_task_type(*first_scope, card.id, BoardTaskType.FEATURE)
    assert changed.task_type is BoardTaskType.FEATURE
    with pytest.raises(BoardCardNotFound):
        await store.update_board_card_task_type(*sibling_scope, card.id, BoardTaskType.BUG)
    with pytest.raises(BoardCardNotFound):
        await store.list_board_card_runs(*sibling_scope, card.id)
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (first.id,)
        ) as cursor:
            after = (await cursor.fetchone())[0]
    assert after == before + 1

    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=first.workspace_id, project_id=first.id
    )
    async with store._agent_transaction() as conn:
        await conn.executemany(
            """
            INSERT INTO project_board_runs
                (project_id, card_id, launch_id, request_digest, task_type,
                 session_id, turn_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    first.id,
                    card.id,
                    "launch-old",
                    "digest-old",
                    "task",
                    session.id,
                    "turn-old",
                    "2026-01-01T00:00:00Z",
                ),
                (
                    first.id,
                    card.id,
                    "launch-new",
                    "digest-new",
                    "feature",
                    session.id,
                    "turn-new",
                    "2026-01-02T00:00:00Z",
                ),
            ],
        )
    history = await store.list_board_card_runs(*first_scope, card.id)
    assert [item.launch_id for item in history] == ["launch-new", "launch-old"]
    assert all(item.available for item in history)
    assert await store.list_board_session_launches(*first_scope) == {
        card.id: (BoardSessionLaunch(session.id, history[0].created_at),)
    }
    await store.delete(session.id)
    unavailable = await store.list_board_card_runs(*first_scope, card.id)
    assert [item.available for item in unavailable] == [False, False]
    assert [item.task_type for item in unavailable] == [BoardTaskType.FEATURE, BoardTaskType.TASK]
    assert await store.get_board_session_states({session.id}) == {}
    assert await store.list_board_session_launches(*first_scope, card.id) == {
        card.id: (BoardSessionLaunch(session.id, history[0].created_at),)
    }

    await store.set_board_enabled(*first_scope, False)
    with pytest.raises(BoardUnavailable):
        await store.list_board_card_runs(*first_scope, card.id)
    await store.set_board_enabled(*first_scope, True)
    assert len(await store.list_board_card_runs(*first_scope, card.id)) == 2

    await store.delete_project(*sibling_scope)
    await store.delete_project(*first_scope)
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_runs WHERE project_id = ?", (first.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == 0
    assert sibling_card.id != card.id
    await store.aclose()


async def test_board_session_states_match_in_memory_sqlite_and_reopen(tmp_path: Path) -> None:
    path = tmp_path / "board.db"
    sqlite = SqliteSessionStore(path)
    memory = InMemorySessionStore()
    expected = BoardSessionState("session", None, "Current title", "active")
    for store in (sqlite, memory):
        session = await store.create(AgentConfig("agent", "Agent"))
        await store.set_title(session.id, expected.title)
        await store.create_turn(Turn("active", session.id, "running"))
        states = await store.get_board_session_states({session.id, "deleted"})
        assert list(states) == [session.id]
        assert states[session.id] == replace(expected, id=session.id)
        if store is sqlite:
            stored_id = session.id
        await store.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.get_board_session_states({stored_id}) == {
        stored_id: replace(expected, id=stored_id)
    }
    await reopened.aclose()


async def test_board_session_launch_query_count_is_independent_of_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "board.db"
    scope = ("workspace", "project")
    store = SqliteSessionStore(path)
    await store.create_project(Project("project", "workspace", "Board"))
    await store.set_board_enabled(*scope, True)
    cards = [
        await store.create_board_card(*scope, creation_id=f"card-{index}", title="Card")
        for index in range(8)
    ]
    sessions = [await store.create(AgentConfig("agent", "Agent")) for _ in cards]
    created_at = "2026-12-27T12:00:00Z"

    async def add_link(card: BoardCard, session_id: str) -> None:
        async with store._agent_transaction() as conn:
            await conn.execute(
                """
                INSERT INTO project_board_runs
                    (project_id, card_id, launch_id, request_digest, task_type,
                     session_id, turn_id, created_at)
                VALUES (?, ?, 'launch', 'digest', 'task', ?, ?, ?)
                """,
                (scope[1], card.id, session_id, f"turn-{card.id}", created_at),
            )

    queries: list[str] = []
    connect = store._connect

    @asynccontextmanager
    async def traced_connect():
        async with connect() as conn:
            await conn.set_trace_callback(queries.append)
            yield conn

    async def read():
        queries.clear()
        links = await store.list_board_session_launches(*scope)
        states = await store.get_board_session_states(
            {link.session_id for card_links in links.values() for link in card_links}
        )
        selects = sum(query.lstrip().upper().startswith("SELECT") for query in queries)
        return links, states, selects

    monkeypatch.setattr(store, "_connect", traced_connect)
    first = sessions[0].id
    await add_link(cards[0], first)
    links, states, selects = await read()
    assert links == {cards[0].id: (BoardSessionLaunch(first, created_at),)}
    assert states.keys() == {first}
    for card, session in zip(cards[1:], sessions[1:], strict=True):
        await add_link(card, session.id)
    all_links, all_states, all_selects = await read()
    assert all_links == {
        card.id: (BoardSessionLaunch(session.id, created_at),)
        for card, session in zip(cards, sessions, strict=True)
    }
    assert all_states.keys() == {session.id for session in sessions}
    assert all_states[first] == states[first]
    assert all_selects == selects
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.list_board_session_launches(*scope) == all_links
    await reopened.aclose()


def test_recent_board_sessions_prioritizes_activity_and_breaks_ties_by_session_id() -> None:
    viewer = local_human_author()
    oldest = "2026-12-27T10:00:00Z"
    latest = "2026-12-27T12:00:00Z"
    launches = (
        BoardSessionLaunch("z", latest),
        BoardSessionLaunch("a", latest),
        BoardSessionLaunch("deleted", latest),
        BoardSessionLaunch("running", oldest),
        BoardSessionLaunch("waiting", oldest),
    )
    states = {
        "z": BoardSessionState("z", None, "Z", None),
        "a": BoardSessionState("a", None, "A", None),
        "running": BoardSessionState("running", None, "Running", "turn", agent_author("other")),
        "waiting": BoardSessionState("waiting", None, "Waiting", "turn", viewer),
    }
    assert [link.session_id for link in recent_board_sessions(launches, states, viewer)] == [
        "waiting",
        "running",
        "a",
    ]


async def test_atomic_board_run_replay_group_admission_and_second_launch(
    tmp_path: Path,
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    await store.set_board_enabled(*scope, True)
    agent = await store.create_agent(Agent("agent", "Agent"))
    card = await store.create_board_card(
        *scope, creation_id="card", title="Implement", description="  Keep this text.  "
    )
    first_launch = BoardRunLaunch(
        "launch-one",
        BoardTaskType.TASK,
        card.description,
        (SessionAgentMemberConfig(agent.id, "Writer"),),
    )
    first = await store.create_board_run(*scope, card.id, first_launch)
    assert not first.replayed and first.session is not None and first.turn is not None
    assert first.session.project_id == project.id
    assert first.turn.status == "running"
    assert first.session.messages[0].text == card.description
    replay = await store.create_board_run(*scope, card.id, first_launch)
    assert replay.replayed
    assert (replay.session_id, replay.turn_id) == (first.session_id, first.turn_id)
    with pytest.raises(BoardRunConflict):
        await store.create_board_run(
            *scope,
            card.id,
            BoardRunLaunch(
                first_launch.launch_id,
                first_launch.task_type,
                first_launch.description,
                (SessionAgentMemberConfig(agent.id, "Different"),),
            ),
        )

    await store.update_board_card_task_type(*scope, card.id, BoardTaskType.FEATURE)
    with pytest.raises(BoardTaskTypeConflict):
        await store.create_board_run(
            *scope,
            card.id,
            BoardRunLaunch(
                "stale-launch",
                BoardTaskType.TASK,
                first_launch.description,
                first_launch.participants,
            ),
        )
    group_launch = BoardRunLaunch(
        "launch-group",
        BoardTaskType.FEATURE,
        first_launch.description,
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        ),
    )
    group = await store.create_board_run(*scope, card.id, group_launch)
    assert group.session is not None and group.turn is not None
    assert group.session.id != first.session_id
    assert len(group.session.agent_participants) == 2
    persisted = await store.get(group.session_id)
    assert len(persisted.pending_turns) == 1
    assert persisted.messages[0].text == card.description

    second_launch = BoardRunLaunch(
        "launch-second",
        BoardTaskType.FEATURE,
        first_launch.description,
        (SessionAgentMemberConfig(agent.id, "Writer"),),
    )
    second = await store.create_board_run(*scope, card.id, second_launch)
    assert second.session_id not in {first.session_id, group.session_id}
    assert (await store.get_turn(first.turn_id)).status == "running"
    assert (await store.get_turn(second.turn_id)).status == "running"
    history = await store.list_board_card_runs(*scope, card.id)
    assert len(history) == 3
    await store.delete(first.session_id)
    await store.delete(group.session_id)
    await store.delete(second.session_id)
    await store.aclose()


async def test_atomic_board_run_rolls_back_all_records_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    await store.set_board_enabled(*scope, True)
    agent = await store.create_agent(Agent("agent", "Agent"))
    card = await store.create_board_card(
        *scope, creation_id="card", title="Implement", description="Do work"
    )
    launch = BoardRunLaunch(
        "launch", BoardTaskType.TASK, "Do work", (SessionAgentMemberConfig(agent.id, "Writer"),)
    )
    async with store._connect() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project.id,)
        ) as cursor:
            events_before = (await cursor.fetchone())[0]
    original = store._record_board_event

    async def fail_after_event(conn, project_id: str) -> None:
        await original(conn, project_id)
        raise RuntimeError("injected event write failure")

    monkeypatch.setattr(store, "_record_board_event", fail_after_event)
    with pytest.raises(RuntimeError, match="injected"):
        await store.create_board_run(*scope, card.id, launch)
    monkeypatch.setattr(store, "_record_board_event", original)
    assert (await store.list(20, project_id=project.id)).items == ()
    assert await store.list_board_card_runs(*scope, card.id) == ()
    async with store._connect() as conn:
        async with conn.execute("SELECT COUNT(*) FROM turns") as cursor:
            assert (await cursor.fetchone())[0] == 0
        async with conn.execute(
            "SELECT COUNT(*) FROM project_board_events WHERE project_id = ?", (project.id,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == events_before
    await store.aclose()


async def test_concurrent_card_type_change_and_run_admission_are_serialized(
    tmp_path: Path,
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    peer = SqliteSessionStore(store.db_path)
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    await store.set_board_enabled(*scope, True)
    agent = await store.create_agent(Agent("agent", "Agent"))
    card = await store.create_board_card(
        *scope, creation_id="card", title="Implement", description="Do work"
    )
    launch = BoardRunLaunch(
        "race",
        BoardTaskType.TASK,
        "Do work",
        (SessionAgentMemberConfig(agent.id, "Writer"),),
    )
    result, updated = await asyncio.gather(
        store.create_board_run(*scope, card.id, launch),
        peer.update_board_card_task_type(*scope, card.id, BoardTaskType.BUG),
        return_exceptions=True,
    )
    assert isinstance(updated, BoardCard)
    assert updated.task_type is BoardTaskType.BUG
    if isinstance(result, BoardRunAdmission):
        assert result.task_type is BoardTaskType.TASK
        assert (await store.list_board_card_runs(*scope, card.id))[
            0
        ].task_type is BoardTaskType.TASK
        await store.delete(result.session_id)
    else:
        assert isinstance(result, BoardTaskTypeConflict)
        assert await store.list_board_card_runs(*scope, card.id) == ()
        assert (await store.list(20, project_id=project.id)).items == ()
    await peer.aclose()
    await store.aclose()


async def test_disabled_board_preserves_cards_and_labels_across_restart(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    assert not await store.is_board_enabled(*scope)
    with pytest.raises(BoardUnavailable):
        await store.get_board(*scope)

    await store.set_board_enabled(*scope, True)
    _, doing, _ = (await store.get_board(*scope)).columns
    await store.rename_board_column(*scope, doing.id, "Building")
    card = await store.create_board_card(*scope, creation_id="first", title="Card")
    await store.take_board_card(*scope, card.id, agent_author("agent"))
    enabled = await store.get_board(*scope)
    await store.set_board_enabled(*scope, False)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert not await reopened.is_board_enabled(*scope)
    assert await reopened.get_project(project.id, workspace_id=project.workspace_id) == project
    with pytest.raises(BoardUnavailable):
        await reopened.get_board(*scope)
    with pytest.raises(BoardUnavailable):
        await reopened.get_board_card(*scope, card.id)
    with pytest.raises(BoardUnavailable):
        await reopened.rename_board_column(*scope, doing.id, "Changed")
    with pytest.raises(BoardUnavailable):
        await reopened.create_board_card(*scope, creation_id="first", title="Card")
    with pytest.raises(BoardUnavailable):
        await reopened.create_board_card(*scope, creation_id="second", title="New card")
    with pytest.raises(BoardUnavailable):
        await reopened.take_board_card(*scope, card.id, local_human_author())
    with pytest.raises(BoardUnavailable):
        await reopened.finish_board_card(*scope, card.id)

    await reopened.set_board_enabled(*scope, True)
    await reopened.set_board_enabled(*scope, True)
    assert await reopened.get_board(*scope) == enabled
    assert (
        await reopened.create_board_card(*scope, creation_id="first", title="Card")
        == enabled.cards[0]
    )
    await reopened.aclose()


async def test_successful_project_deletion_removes_disabled_board(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    await store.set_board_enabled(*scope, True)
    card = await store.create_board_card(*scope, creation_id="first", title="Card")
    initial = await store.get_board(*scope)
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=project.workspace_id, project_id=project.id
    )
    with pytest.raises(ProjectInUse):
        await store.delete_project(*scope)
    assert await store.get_board(*scope) == initial

    await store.set_board_enabled(*scope, False)
    await store.delete(session.id)
    await store.delete_project(*scope)
    with pytest.raises(ProjectNotFound):
        await store.is_board_enabled(*scope)
    replacement = replace(project, id="replacement")
    await store.create_project(replacement)
    scope = (replacement.workspace_id, replacement.id)
    assert not await store.is_board_enabled(*scope)
    await store.set_board_enabled(*scope, True)
    replacement = await store.get_board(*scope)
    assert replacement.cards == ()
    assert {column.id for column in initial.columns}.isdisjoint(
        column.id for column in replacement.columns
    )
    with pytest.raises(BoardCardNotFound):
        await store.get_board_card(*scope, card.id)
    assert (await store.create_board_card(*scope, creation_id="first", title="New")).id != card.id
    await store.aclose()
