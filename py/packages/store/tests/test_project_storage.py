import asyncio
import shutil
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    Project,
    TextPart,
    ToolCall,
    Turn,
    UserMessage,
)
from aodev_core.errors import (
    AgentNotFound,
    ProjectConflict,
    ProjectInUse,
    ProjectNameConflict,
    ProjectNotFound,
    SessionBusy,
)
from aodev_core.session_panel import SessionPanel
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
    second = Project("project-b", "workspace", "Other name", str(tmp_path))
    assert await store.create_project(second) == second
    assert await store.create_project(first) == first
    with pytest.raises(ProjectConflict):
        await store.create_project(first)
    with pytest.raises(ProjectNotFound):
        await store.get_project("missing")
    assert await store.get_project(first.id) == first
    assert await store.list_projects() == (first, second)
    await store.aclose()


async def test_project_updates_and_pages_are_scoped(
    store: InMemorySessionStore | SqliteSessionStore, tmp_path: Path
) -> None:
    first = await store.create_project(Project("a", "local", "\t Name\u00a0"))
    remote = await store.create_project(Project("b", "remote", "Name"))
    second = await store.create_project(Project("c", "local", "name"))
    assert first.name == remote.name == "Name"

    page = await store.list_projects_page("local", limit=1)
    assert page.items == (first,)
    assert page.cursor is not None
    page = await store.list_projects_page("local", limit=1, cursor=page.cursor)
    assert page.items == (second,)
    assert page.cursor is None
    assert (await store.list_projects_page("unknown")).items == ()

    with pytest.raises(ProjectNotFound):
        await store.get_project(remote.id, workspace_id="local")
    with pytest.raises(ProjectNotFound):
        await store.patch_project("local", remote.id, lambda p: replace(p, name="Updated"))
    with pytest.raises(ProjectNotFound):
        await store.delete_project("local", remote.id)
    with pytest.raises(ProjectNameConflict):
        await store.create_project(Project("d", "local", "Name"))
    with pytest.raises(ProjectNameConflict):
        await store.patch_project(
            "local", second.id, lambda p: replace(p, name=" Name ", directory=str(tmp_path))
        )
    assert await store.get_project(second.id) == second

    current = await store.bind_project_legacy_scope(first.id, "legacy")
    edit = await store.patch_project(
        "local", first.id, lambda p: replace(p, name=" Updated ", directory=str(tmp_path))
    )
    assert edit == replace(current, name="Updated", directory=str(tmp_path))
    if isinstance(store, SqliteSessionStore):
        await store.aclose()
        store = SqliteSessionStore(store.db_path)
    assert await store.get_project(first.id) == edit
    await store.delete_project("local", first.id)
    with pytest.raises(ProjectNotFound):
        await store.get_project(first.id)
    assert await store.get_project(remote.id) == remote
    await store.aclose()


async def test_preexisting_duplicate_names_remain_editable(
    store: InMemorySessionStore | SqliteSessionStore, tmp_path: Path
) -> None:
    existing = Project("existing", "local", "Same")
    duplicate = Project("duplicate", "local", "\u00a0Same ")
    await store.create_project(existing)
    if isinstance(store, SqliteSessionStore):
        async with store._connect() as conn:
            await conn.execute(
                "INSERT INTO projects (id, workspace_id, name) VALUES (?, ?, ?)",
                (duplicate.id, duplicate.workspace_id, duplicate.name),
            )
            await conn.commit()
    else:
        store._projects[duplicate.id] = duplicate

    edit = await store.patch_project(
        "local", duplicate.id, lambda p: replace(p, name="Same", directory=str(tmp_path))
    )
    assert edit == replace(duplicate, name="Same", directory=str(tmp_path))
    assert await store.get_project(existing.id) == existing
    with pytest.raises(ProjectNameConflict):
        await store.create_project(Project("new", "local", "Same"))
    await store.aclose()


async def test_concurrent_project_name_claims_are_serialized(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await store.create_project(Project("a", "local", "Before"))
    peer = SqliteSessionStore(store.db_path) if isinstance(store, SqliteSessionStore) else store
    rename, create = await asyncio.gather(
        store.patch_project("local", first.id, lambda p: replace(p, name="Claimed")),
        peer.create_project(Project("b", "local", "Claimed")),
        return_exceptions=True,
    )
    assert sum(isinstance(result, ProjectNameConflict) for result in (rename, create)) == 1
    assert sum(isinstance(result, Project) for result in (rename, create)) == 1
    assert [p.name for p in await store.list_projects()].count("Claimed") == 1
    await peer.aclose()
    if peer is not store:
        await store.aclose()


@pytest.mark.parametrize("delete_first", [True, False])
@pytest.mark.parametrize("inline", [True, False])
async def test_project_delete_and_session_create_preserve_membership(
    store: InMemorySessionStore | SqliteSessionStore, delete_first: bool, inline: bool
) -> None:
    project = await store.create_project(Project("a", "local", "Project"))
    if not inline:
        await store.create_agent(Agent("agent", "Agent"))

    async def create():
        if inline:
            return await store.create(
                AgentConfig("agent", "Agent"), workspace_id="local", project_id=project.id
            )
        return await store.create_for_agent(
            "agent", workspace_id=project.workspace_id, project_id=project.id
        )

    async def delete() -> None:
        await store.delete_project(project.workspace_id, project.id)

    operations = (delete(), create()) if delete_first else (create(), delete())
    results = await asyncio.gather(*operations, return_exceptions=True)
    deleted, session = results if delete_first else reversed(results)
    if deleted is None:
        assert isinstance(session, ProjectNotFound)
        assert (await store.list(limit=1)).items == ()
        if inline:
            with pytest.raises(AgentNotFound):
                await store.get_agent("agent")
    else:
        assert isinstance(deleted, ProjectInUse)
        assert not isinstance(session, BaseException) and session is not None
        assert (await store.get(session.id)).project_id == project.id
        await store.delete(session.id)
        await delete()
    with pytest.raises(ProjectNotFound):
        await store.get_project(project.id)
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
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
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


async def test_v39_adds_empty_approvals_and_preserves_prior_call_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "sessions.db"
    agent = AgentConfig("agent", "Agent")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 38)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 38)
        )
        old = SqliteSessionStore(path)
        session = await old.create(agent)
        participant = next(item for item in session.participants if item.kind == "agent")
        call = AssistantMessage(
            id="old-call",
            author=Author(kind="agent", id=agent.id),
            participant_id=participant.id,
            content=(),
            tool_calls=(ToolCall("old-tool-call", "echo", participant_id=participant.id),),
        )
        await old.append(session.id, [call])
        await old.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    old_call = (await upgraded.get(session.id)).messages[0].tool_calls[0]
    assert (old_call.id, old_call.name, old_call.approval_id) == ("old-tool-call", "echo", None)
    assert await upgraded.list_tool_approvals(session.id) == ()
    await upgraded.aclose()

    with closing(sqlite3.connect(f"{path}.bak-38")) as restored:
        assert restored.execute("PRAGMA user_version").fetchone() == (38,)
        assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert restored.execute("SELECT id FROM messages").fetchone() == (call.id,)
        assert (
            restored.execute(
                "SELECT name FROM sqlite_master WHERE name = 'tool_approvals'"
            ).fetchone()
            is None
        )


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


async def test_session_membership_update_is_atomic_and_preserves_history(
    store: InMemorySessionStore | SqliteSessionStore, tmp_path: Path
) -> None:
    first = await store.create_project(Project("first", "workspace", "First"))
    second = await store.create_project(Project("second", "workspace", "Second"))
    remote = await store.create_project(Project("remote", "other-workspace", "Remote"))
    agent = await store.create_agent(Agent("update-agent", "Update agent"))
    session = await store.create_for_agent(
        agent.id, workspace_id=first.workspace_id, project_id=first.id
    )
    remote_session = await store.create_for_agent(
        agent.id, workspace_id=remote.workspace_id, project_id=remote.id
    )
    with pytest.raises(ProjectNotFound):
        await store.update_session(
            remote_session.id,
            project_id=first.id,
            update_project=True,
            workspace_id=first.workspace_id,
        )
    assert (await store.get(remote_session.id)).project_id == remote.id
    message = UserMessage(id="preserved-message", content=(TextPart("Keep this history"),))
    stored_message = (await store.append(session.id, [message]))[0]

    await store.update_session(
        session.id,
        title="Moved atomically",
        project_id=second.id,
        update_project=True,
        workspace_id=first.workspace_id,
        panel=SessionPanel(open=True, tab="board"),
    )
    moved = await store.get(session.id)
    assert (moved.id, moved.project_id, moved.title, moved.panel) == (
        session.id,
        second.id,
        "Moved atomically",
        SessionPanel(open=True, tab="board"),
    )
    assert moved.messages == (stored_message,)

    await store.update_session(session.id, title="Still in second")
    omitted = await store.get(session.id)
    assert (omitted.project_id, omitted.title) == (second.id, "Still in second")
    with pytest.raises(ProjectNotFound):
        await store.update_session(
            session.id,
            title="Must roll back",
            project_id=remote.id,
            update_project=True,
            workspace_id=first.workspace_id,
        )
    unchanged = await store.get(session.id)
    assert (unchanged.project_id, unchanged.title, unchanged.messages) == (
        second.id,
        "Still in second",
        (stored_message,),
    )

    await store.update_session(
        session.id,
        project_id=None,
        update_project=True,
        workspace_id=first.workspace_id,
    )
    assert (await store.get(session.id)).project_id is None
    if isinstance(store, SqliteSessionStore):
        path = store.db_path
        await store.aclose()
        reopened = SqliteSessionStore(path)
        restored = await reopened.get(session.id)
        assert (restored.project_id, restored.messages, restored.panel) == (
            None,
            (stored_message,),
            SessionPanel(open=True, tab="board"),
        )
        await reopened.aclose()


async def test_project_delete_races_with_session_assignment(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    project = await store.create_project(Project("racing", "workspace", "Racing"))
    agent = await store.create_agent(Agent("race-agent", "Race agent"))
    session = await store.create_for_agent(agent.id, workspace_id=project.workspace_id)

    async def move() -> str:
        try:
            await store.update_session(
                session.id,
                project_id=project.id,
                update_project=True,
                workspace_id=project.workspace_id,
            )
        except ProjectNotFound:
            return "destination-deleted"
        return "moved"

    async def delete() -> str:
        try:
            await store.delete_project(project.workspace_id, project.id)
        except ProjectInUse:
            return "membership-won"
        return "deleted"

    move_result, delete_result = await asyncio.gather(move(), delete())
    assert (move_result, delete_result) in {
        ("moved", "membership-won"),
        ("destination-deleted", "deleted"),
    }
    if move_result == "moved":
        assert (await store.get(session.id)).project_id == project.id
    else:
        assert (await store.get(session.id)).project_id is None
    await store.aclose()


async def test_membership_change_respects_running_turn(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await store.create_project(Project("busy-first", "workspace", "First"))
    second = await store.create_project(Project("busy-second", "workspace", "Second"))
    agent = await store.create_agent(Agent("busy-agent", "Busy agent"))
    session = await store.create_for_agent(
        agent.id, workspace_id=first.workspace_id, project_id=first.id
    )
    turn = Turn(
        id="busy-turn",
        session_id=session.id,
        input_message_id="busy-input",
        status="running",
    )
    await store.admit_turn(
        turn,
        UserMessage(id="busy-input", content=(TextPart("Hold this session"),)),
        expected_count=0,
    )
    with pytest.raises(SessionBusy):
        await store.update_session(
            session.id,
            title="Must not apply",
            project_id=second.id,
            update_project=True,
            workspace_id=first.workspace_id,
        )
    unchanged = await store.get(session.id)
    assert (unchanged.title, unchanged.project_id) == ("", first.id)
    await store.update_session(
        session.id,
        title="Same destination is okay",
        project_id=first.id,
        update_project=True,
        workspace_id=first.workspace_id,
    )
    assert (await store.get(session.id)).title == "Same destination is okay"
    await store.aclose()


async def test_moving_branch_preserves_siblings_and_delegation_links(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "branch-membership.db")
    first = await store.create_project(Project("branch-first", "workspace", "First"))
    second = await store.create_project(Project("branch-second", "workspace", "Second"))
    agent = await store.create_agent(Agent("branch-agent", "Branch agent"))
    parent = await store.create_for_agent(
        agent.id, workspace_id=first.workspace_id, project_id=first.id
    )
    await store.append(
        parent.id,
        [UserMessage(id="branch-source-message", content=(TextPart("Source history"),))],
    )

    async def create_branch(operation_id: str) -> str:
        boundary = await store.branch_boundary(parent.id)
        turn = await store.admit_branch(
            parent.id,
            Author(kind="human", id="local-human"),
            {
                "kind": "text",
                "operation_id": operation_id,
                "expected_boundary": boundary,
                "text": f"Branch {operation_id}",
            },
            workspace_id=first.workspace_id,
            backend_ids=frozenset({agent.backend_id}),
        )
        assert await store.finish_turn(turn.id, status="finished")
        return turn.session_id

    moved_branch_id = await create_branch("move-branch")
    sibling_id = await create_branch("stay-branch")
    child = await store.create_for_agent(
        agent.id, workspace_id=first.workspace_id, project_id=first.id
    )
    async with store._connect() as conn:
        await conn.execute(
            """INSERT INTO delegated_assignments
               (id, child_session_id, parent_session_id, executor_id, depth,
                depth_ceiling, status)
               VALUES (?, ?, ?, ?, 1, 4, 'active')""",
            ("assignment", child.id, moved_branch_id, agent.id),
        )
        await conn.commit()
    assignment_before = await store.assignment_for_session(child.id)
    lineage_before = (await store.get(moved_branch_id)).lineage
    assert assignment_before is not None
    assert assignment_before.parent_session_id == moved_branch_id

    await store.update_session(
        moved_branch_id,
        project_id=second.id,
        update_project=True,
        workspace_id=first.workspace_id,
    )
    moved_branch = await store.get(moved_branch_id)
    sibling = await store.get(sibling_id)
    child_after = await store.get(child.id)
    assert moved_branch.project_id == second.id
    assert moved_branch.lineage == lineage_before
    assert sibling.project_id == parent.project_id == first.id
    assert child_after.project_id == first.id
    assert await store.assignment_for_session(child.id) == assignment_before
    await store.aclose()


async def test_project_and_agent_filters_apply_before_session_pagination(
    store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    await store.create_project(Project("one", "local", "One"))
    await store.create_project(Project("two", "local", "Two"))
    first = await store.create_agent(Agent("first", "First"))
    second = await store.create_agent(Agent("second", "Second"))
    created = [
        await store.create_for_agent(agent.id, workspace_id="local", project_id=project_id)
        for agent, project_id in (
            (first, "one"),
            (first, "two"),
            (first, "one"),
            (second, "one"),
            (first, None),
            (first, "one"),
            (second, "two"),
        )
    ]
    for agent_id in (None, first.id):
        expected = sorted(
            (
                session
                for session in created
                if session.project_id == "one"
                and (agent_id is None or session.agent_id == agent_id)
            ),
            key=lambda session: (session.updated_at, session.id),
            reverse=True,
        )
        cursor = None
        for index, session in enumerate(expected):
            page = await store.list(limit=1, cursor=cursor, project_id="one", agent_id=agent_id)
            assert [item.id for item in page.items] == [session.id]
            cursor = page.cursor
            assert (cursor is None) == (index == len(expected) - 1)
    assert (await store.list(limit=1, project_id="missing")).items == ()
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
