"""Durable session panel state and project board change events."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.authors import local_human_author
from aodev_core.command_history import CommandInvocation, CommandSessionEvent
from aodev_core.domain import AgentConfig, Project, Session
from aodev_core.errors import SessionNotFound
from aodev_core.kanban import BoardMoveConflict
from aodev_core.session_panel import BoardSessionEvent, SessionPanel
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store

STAMP = "2026-12-09T12:00:00+00:00"


@pytest.fixture(params=[InMemorySessionStore, SqliteSessionStore], ids=["in-memory", "sqlite"])
async def panel_store(
    request: pytest.FixtureRequest, tmp_path: Path
) -> InMemorySessionStore | SqliteSessionStore:
    store = (
        request.param(tmp_path / "sessions.db")
        if request.param is SqliteSessionStore
        else request.param()
    )
    yield store
    await store.aclose()


async def test_panel_defaults_update_and_survive_reopen(panel_store, tmp_path: Path) -> None:
    session = await panel_store.create(AgentConfig("agent", "Agent"))
    assert session.panel == SessionPanel(False, None)
    assert await panel_store.get_session_panel(session.id) == SessionPanel(False, None)

    await panel_store.set_session_panel(session.id, SessionPanel(True, "board"))
    assert await panel_store.get_session_panel(session.id) == SessionPanel(True, "board")
    stored = await panel_store.get(session.id)
    assert stored.panel == SessionPanel(True, "board")
    await panel_store.set_session_panel(session.id, SessionPanel(False, "board"))

    if isinstance(panel_store, SqliteSessionStore):
        await panel_store.aclose()
        reopened = SqliteSessionStore(tmp_path / "sessions.db")
        try:
            assert (await reopened.get(session.id)).panel == SessionPanel(False, "board")
        finally:
            await reopened.aclose()


async def test_panel_state_uses_an_unknown_session_error(panel_store) -> None:
    with pytest.raises(SessionNotFound):
        await panel_store.set_session_panel("missing", SessionPanel(True, "board"))
    with pytest.raises(SessionNotFound):
        await panel_store.get_session_panel("missing")


async def test_v26_migrates_v25_sessions_projects_and_boards(tmp_path, monkeypatch) -> None:
    path = tmp_path / "sessions.db"
    project = Project("project", "workspace", "Project")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 25)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 25)
        )
        store = SqliteSessionStore(path)
        await store.create_project(project)
        scope = (project.workspace_id, project.id)
        await store.set_board_enabled(*scope, True)
        card = await store.create_board_card(*scope, creation_id="first", title="Card")
        session = await store.create(
            AgentConfig("agent", "Agent"),
            workspace_id=project.workspace_id,
            project_id=project.id,
        )
        await store.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    restored = await upgraded.get(session.id)
    assert isinstance(restored, Session)
    assert restored.panel == SessionPanel(False, None)
    assert await upgraded.get_session_panel(session.id) == SessionPanel(False, None)
    assert (await upgraded.list_projects()) == (replace(project, board_enabled=True),)
    assert (await upgraded.get_board(*scope)).cards[0].title == card.title
    await upgraded.aclose()


async def test_board_mutations_record_one_event_each(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(Project("project", "workspace", "Project"))
    scope = (project.workspace_id, project.id)
    session = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=project.workspace_id,
        project_id=project.id,
    )
    await store.set_board_enabled(*scope, True)
    card = await store.create_board_card(*scope, creation_id="first", title="Card")
    await store.take_board_card(*scope, card.id, local_human_author())
    await store.finish_board_card(*scope, card.id)

    failed = await store.create_board_card(*scope, creation_id="second", title="Second")
    with pytest.raises(BoardMoveConflict):
        await store.finish_board_card(*scope, failed.id)
    before_rename = await store.latest_session_feed_event(session.id, "viewer")
    _, doing, _ = (await store.get_board(*scope)).columns
    await store.rename_board_column(*scope, doing.id, "Building")
    after_rename = await store.latest_session_feed_event(session.id, "viewer")
    assert after_rename == before_rename + 1
    await store.set_board_enabled(*scope, False)
    await store.aclose()

    reopened = SqliteSessionStore(tmp_path / "sessions.db")
    events = await reopened.list_session_feed_events(session.id, "viewer", after=0)
    assert events is not None
    assert all(isinstance(event, BoardSessionEvent) for event in events)
    assert [event.project_id for event in events] == [project.id] * 7
    assert [event.sequence for event in events] == sorted(event.sequence for event in events)
    await reopened.aclose()


async def test_board_events_are_project_scoped_and_ordered_with_commands(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    first = await store.create_project(Project("one", "workspace", "First"))
    second = await store.create_project(Project("two", first.workspace_id, "Second"))
    first_scope = (first.workspace_id, first.id)
    second_scope = (second.workspace_id, second.id)
    for scope in (first_scope, second_scope):
        await store.set_board_enabled(*scope, True)
    first_session = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=first.workspace_id,
        project_id=first.id,
    )
    sibling = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=first.workspace_id,
        project_id=first.id,
    )
    other_session = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=second.workspace_id,
        project_id=second.id,
    )
    projectless = await store.create(AgentConfig("agent", "Agent"))
    anchor = await store.latest_session_feed_event(first_session.id, "viewer")
    other_anchor = await store.latest_session_feed_event(other_session.id, "viewer")

    await store.begin_command_invocation(
        CommandInvocation("command", first_session.id, "help", "system", STAMP, status="running"),
        "owner",
    )
    await store.create_board_card(*first_scope, creation_id="first", title="First")

    events = await store.list_session_feed_events(first_session.id, "viewer", after=anchor)
    assert events is not None
    assert [event.type for event in events] == ["command.invoked", "board.updated"]
    assert isinstance(events[0], CommandSessionEvent)
    board_event = events[1]
    assert isinstance(board_event, BoardSessionEvent)
    assert (board_event.session_id, board_event.project_id) == (first_session.id, first.id)

    sibling_events = await store.list_session_feed_events(sibling.id, "viewer", after=anchor)
    assert sibling_events is not None
    assert [event.type for event in sibling_events] == ["board.updated"]
    assert isinstance(sibling_events[0], BoardSessionEvent)
    assert sibling_events[0].session_id == sibling.id
    assert (
        await store.list_session_feed_events(other_session.id, "viewer", after=other_anchor)
    ) == ()
    assert (await store.list_session_feed_events(projectless.id, "viewer", after=0)) == ()
    await store.aclose()
