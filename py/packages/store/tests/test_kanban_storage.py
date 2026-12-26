import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.authors import agent_author, local_human_author
from aodev_core.domain import Agent, AgentConfig, Project, SessionAgentMemberConfig
from aodev_core.errors import ProjectInUse, ProjectNotFound
from aodev_core.kanban import (
    BoardCard,
    BoardCardNotFound,
    BoardColumnNotFound,
    BoardCreationConflict,
    BoardMoveConflict,
    BoardRunAdmission,
    BoardRunConflict,
    BoardRunLaunch,
    BoardTaskType,
    BoardTaskTypeConflict,
    BoardUnavailable,
    ProjectBoardStore,
)
from aodev_store import SqliteSessionStore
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
    assert await upgraded.schema_version() == sqlite_store.PROJECT_BOARD_RUNS_SCHEMA_VERSION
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
    await store.delete(session.id)
    unavailable = await store.list_board_card_runs(*first_scope, card.id)
    assert [item.available for item in unavailable] == [False, False]
    assert [item.task_type for item in unavailable] == [BoardTaskType.FEATURE, BoardTaskType.TASK]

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
    await store.create_project(project)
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
