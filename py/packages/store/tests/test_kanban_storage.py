import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.authors import agent_author, local_human_author
from aodev_core.domain import AgentConfig, Project
from aodev_core.errors import ProjectInUse, ProjectNotFound
from aodev_core.kanban import (
    BoardCardNotFound,
    BoardColumnNotFound,
    BoardCreationConflict,
    BoardMoveConflict,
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
    assert (card.column_id, card.taker) == (backlog.id, None)
    with pytest.raises(BoardCreationConflict):
        await store.create_board_card(*scope, **(payload | {"description": None}))
    with pytest.raises(BoardCreationConflict):
        await store.create_board_card(*scope, **(payload | {"title": "Changed"}))
    second = await store.create_board_card(*scope, creation_id="second", title=card.title)
    assert second.id != card.id

    with pytest.raises(BoardMoveConflict):
        await store.finish_board_card(*scope, card.id)
    assert await store.get_board_card(*scope, card.id) == card
    agent = agent_author("agent")
    taken = await store.take_board_card(*scope, card.id, agent)
    assert taken == replace(card, column_id=doing.id, taker=agent)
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
