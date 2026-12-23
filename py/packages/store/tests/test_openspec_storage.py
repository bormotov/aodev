"""Durable OpenSpec opt-in and project change events."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.command_history import CommandInvocation, CommandSessionEvent
from aodev_core.domain import AgentConfig, Project
from aodev_core.errors import ProjectNotFound
from aodev_core.openspec import OpenSpecSessionEvent
from aodev_core.session_panel import BoardSessionEvent, SessionPanel
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store

STAMP = "2026-12-09T12:00:00+00:00"


@pytest.fixture(params=[InMemorySessionStore, SqliteSessionStore], ids=["in-memory", "sqlite"])
async def store(
    request: pytest.FixtureRequest, tmp_path: Path
) -> InMemorySessionStore | SqliteSessionStore:
    store = (
        request.param(tmp_path / "sessions.db")
        if request.param is SqliteSessionStore
        else request.param()
    )
    yield store
    await store.aclose()


def _project(project_id: str = "project") -> Project:
    return Project(project_id, "workspace", project_id.title())


async def test_openspec_defaults_to_disabled_and_survives_reopen(
    store: InMemorySessionStore | SqliteSessionStore, tmp_path: Path
) -> None:
    project = await store.create_project(_project())
    assert project.openspec_enabled is False
    assert (await store.get_project(project.id)).openspec_enabled is False

    enabled = await store.set_openspec_enabled(project.workspace_id, project.id, True)
    assert enabled.openspec_enabled is True
    assert (await store.get_project(project.id)).openspec_enabled is True

    if isinstance(store, SqliteSessionStore):
        path = store.db_path
        await store.aclose()
        reopened = SqliteSessionStore(path)
        try:
            assert (await reopened.get_project(project.id)).openspec_enabled is True
        finally:
            await reopened.aclose()
        store = reopened


async def test_unknown_project_raises_project_not_found(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    with pytest.raises(ProjectNotFound):
        await store.set_openspec_enabled("workspace", "missing", True)
    with pytest.raises(ProjectNotFound):
        await store.record_openspec_event("missing")


async def test_enable_and_disable_record_one_event_each(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    project = await store.create_project(_project())
    session = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=project.workspace_id,
        project_id=project.id,
    )
    assert await store.latest_session_feed_event(session.id, "viewer") == 0

    await store.set_openspec_enabled(project.workspace_id, project.id, True)
    await store.set_openspec_enabled(project.workspace_id, project.id, True)
    await store.set_openspec_enabled(project.workspace_id, project.id, False)

    events = await store.list_session_feed_events(session.id, "viewer", after=0)
    assert events is not None
    assert [event.type for event in events] == ["openspec.updated", "openspec.updated"]
    assert all(isinstance(event, OpenSpecSessionEvent) for event in events)
    assert [event.project_id for event in events] == [project.id, project.id]
    assert (events[0].session_id, events[1].session_id) == (session.id, session.id)
    assert [event.sequence for event in events] == sorted(event.sequence for event in events)


async def test_observed_change_records_a_project_event(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    project = await store.create_project(_project())
    session = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=project.workspace_id,
        project_id=project.id,
    )
    await store.record_openspec_event(project.id)
    events = await store.list_session_feed_events(session.id, "viewer", after=0)
    assert events is not None
    assert len(events) == 1
    assert isinstance(events[0], OpenSpecSessionEvent)


async def test_events_are_isolated_per_project(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await store.create_project(_project("one"))
    second = await store.create_project(_project("two"))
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

    await store.record_openspec_event(first.id)
    await store.record_openspec_event(second.id)

    first_events = await store.list_session_feed_events(first_session.id, "viewer", after=0)
    assert first_events is not None
    assert [event.project_id for event in first_events] == [first.id]
    sibling_events = await store.list_session_feed_events(sibling.id, "viewer", after=0)
    assert sibling_events is not None
    assert [event.project_id for event in sibling_events] == [first.id]
    other_events = await store.list_session_feed_events(other_session.id, "viewer", after=0)
    assert other_events is not None
    assert [event.project_id for event in other_events] == [second.id]
    assert (await store.list_session_feed_events(projectless.id, "viewer", after=0)) == ()


async def test_v27_migrates_v26_sessions_projects_boards_and_panels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    project = _project()
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 26)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 26)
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
        await store.set_session_panel(session.id, SessionPanel(True, "board"))
        await store.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    restored = await upgraded.get(session.id)
    assert restored.project_id == project.id
    assert restored.panel == SessionPanel(True, "board")
    projects = await upgraded.list_projects()
    assert projects == (replace(project, board_enabled=True, openspec_enabled=False),)
    assert (await upgraded.get_board(*scope)).cards[0].title == card.title
    await upgraded.aclose()


async def test_openspec_event_orders_with_board_and_command_events(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(_project())
    scope = (project.workspace_id, project.id)
    await store.set_board_enabled(*scope, True)
    session = await store.create(
        AgentConfig("agent", "Agent"),
        workspace_id=project.workspace_id,
        project_id=project.id,
    )
    anchor = await store.latest_session_feed_event(session.id, "viewer")
    await store.begin_command_invocation(
        CommandInvocation("command", session.id, "help", "system", STAMP, status="running"),
        "owner",
    )
    await store.record_openspec_event(project.id)
    await store.create_board_card(*scope, creation_id="first", title="First")

    events = await store.list_session_feed_events(session.id, "viewer", after=anchor)
    assert events is not None
    assert [event.type for event in events] == [
        "command.invoked",
        "openspec.updated",
        "board.updated",
    ]
    assert isinstance(events[0], CommandSessionEvent)
    assert isinstance(events[1], OpenSpecSessionEvent)
    assert isinstance(events[2], BoardSessionEvent)
    await store.aclose()
