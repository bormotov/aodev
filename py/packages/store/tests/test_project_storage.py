import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from aodev_core.domain import Agent, AgentConfig, Author, Project, TextPart, Turn, UserMessage
from aodev_core.errors import AgentNotFound, ProjectConflict, ProjectNotFound
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store


@pytest.fixture(params=["memory", "sqlite"])
def store(
    request: pytest.FixtureRequest, tmp_path: Path
) -> InMemorySessionStore | SqliteSessionStore:
    if request.param == "memory":
        return InMemorySessionStore()
    return SqliteSessionStore(tmp_path / "sessions.db")


async def test_project_records_round_trip(
    store: InMemorySessionStore | SqliteSessionStore, tmp_path: Path
) -> None:
    first = Project("project-a", "workspace", "Shared name")
    second = Project("project-b", "workspace", "Shared name", str(tmp_path))
    assert await store.create_project(second) == second
    assert await store.create_project(first) == first
    with pytest.raises(ProjectConflict):
        await store.create_project(first)
    with pytest.raises(ProjectNotFound):
        await store.get_project("missing")
    assert await store.get_project(first.id) == first
    assert await store.list_projects() == (first, second)
    await store.aclose()


async def test_v12_preserves_existing_sessions_and_backs_up_v11(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    session_id = "original-session"
    message = UserMessage(
        id="message",
        author=Author(kind="human", id="original-author"),
        content=(TextPart("Saved history"),),
    )
    turn = Turn(id="turn", session_id=session_id, status="finished")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 11)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 11)
        )
        old = SqliteSessionStore(path)
        agent = await old.create_agent(Agent("agent", "Agent", project_label="Historical label"))
        async with old._connect() as conn:
            await conn.execute(
                """
                INSERT INTO sessions (id, agent_id, title, created_at, updated_at, agent_ref)
                VALUES (?, ?, 'Original', '2026-01-01', '2026-01-01', ?)
                """,
                (session_id, agent.id, agent.id),
            )
            await conn.commit()
        stored_messages = tuple(await old.append(session_id, [message]))
        await old.create_turn(turn)
        await old.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == 13
    session = await upgraded.get(session_id)
    assert (session.project_id, session.agent_id, session.title) == (None, agent.id, "Original")
    assert session.agent == agent.snapshot()
    assert session.messages == stored_messages
    assert await upgraded.get_turn(turn.id) == turn
    await upgraded.aclose()

    restored_path = tmp_path / "restored.db"
    shutil.copyfile(f"{path}.bak-11", restored_path)
    with closing(sqlite3.connect(restored_path)) as restored:
        assert restored.execute("PRAGMA user_version").fetchone() == (11,)
        assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert restored.execute("PRAGMA foreign_key_check").fetchall() == []
        assert "project_id" not in {
            row[1] for row in restored.execute("PRAGMA table_info(sessions)")
        }
        assert restored.execute("SELECT id, agent_ref FROM sessions").fetchone() == (
            session_id,
            agent.id,
        )
        assert restored.execute("SELECT id FROM messages").fetchone() == (message.id,)
        assert restored.execute("SELECT id FROM turns").fetchone() == (turn.id,)


async def test_projects_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    projects = (
        Project("a", "workspace", "Directoryless"),
        Project("b", "workspace", "Directory", str(tmp_path)),
    )
    for project in projects:
        await store.create_project(project)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.list_projects() == projects
    assert await reopened.get_project("b") == projects[1]
    await reopened.aclose()


async def test_legacy_project_scope_is_unique_and_persistent(tmp_path: Path) -> None:
    path = tmp_path / "projects.db"
    store = SqliteSessionStore(path)
    await store.create_project(Project("a", "workspace", "A", str(tmp_path)))
    await store.create_project(Project("b", "workspace", "B", str(tmp_path)))
    assert (await store.bind_project_legacy_scope("a", "legacy")).legacy_scope_id == "legacy"
    with pytest.raises(ProjectConflict):
        await store.bind_project_legacy_scope("b", "legacy")
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert (await reopened.get_project("a")).legacy_scope_id == "legacy"
    assert (await reopened.get_project("b")).legacy_scope_id is None
    await reopened.aclose()


async def test_session_membership_survives_updates(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    project = await store.create_project(Project("project", "workspace", "Project"))
    config = AgentConfig("agent", "Agent")
    assert (await store.create(config)).project_id is None

    inline = await store.create(config, workspace_id=project.workspace_id, project_id=project.id)
    referenced = await store.create_for_agent(
        config.id, workspace_id=project.workspace_id, project_id=project.id
    )
    if isinstance(store, SqliteSessionStore):
        await store.aclose()
        store = SqliteSessionStore(store.db_path)
    for session in (inline, referenced):
        assert session.project_id == project.id
        await store.set_title(session.id, "Renamed")
        await store.append(
            session.id, [UserMessage(id=session.id, content=(TextPart("Continued"),))]
        )
        saved = await store.get(session.id)
        assert (saved.project_id, saved.agent_id, saved.title) == (project.id, config.id, "Renamed")
        assert saved.messages[0].text == "Continued"
    await store.aclose()


async def test_invalid_membership_does_not_write_sessions_or_inline_agent_changes(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    project = await store.create_project(Project("project", "local", "Project"))
    remote = await store.create_project(Project("remote-project", "remote", "Remote"))
    agent = await store.create_agent(Agent("agent", "Original", workspace_id="local"))
    config = AgentConfig(agent.id, "Edited")
    for create in (
        lambda **scope: store.create(config, **scope),
        lambda **scope: store.create_for_agent(agent.id, **scope),
    ):
        with pytest.raises(ProjectNotFound):
            await create(workspace_id="local", project_id="missing")
        with pytest.raises(ValueError, match="session workspace"):
            await create(workspace_id="local", project_id=remote.id)

    for create in (
        lambda: store.create(config, workspace_id="remote", project_id=remote.id),
        lambda: store.create_for_agent(agent.id, workspace_id="remote", project_id=remote.id),
        lambda: store.create(
            AgentConfig("new", "New", workspace_id="remote"),
            workspace_id="local",
            project_id=project.id,
        ),
    ):
        with pytest.raises(AgentNotFound):
            await create()

    assert (await store.list(limit=10)).items == ()
    assert await store.get_agent(agent.id) == agent
    with pytest.raises(AgentNotFound):
        await store.get_agent("new")
    await store.aclose()
