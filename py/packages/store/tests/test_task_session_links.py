from __future__ import annotations

import asyncio
import sqlite3
from collections import deque
from contextlib import asynccontextmanager, closing
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from aodev_core.board_edits import BoardEditOutcome
from aodev_core.domain import (
    Agent,
    AgentConfig,
    Author,
    Project,
    SessionAgentMemberConfig,
    TextPart,
    Turn,
    UserMessage,
)
from aodev_core.errors import ProjectConflict, SessionBusy, SessionConflict, StorageError
from aodev_core.kanban import BoardCardNotFound, BoardMoveConflict, BoardRunLaunch, BoardTaskType
from aodev_core.task_session_links import (
    CardAddress,
    TaskChatAdmission,
    TaskChatProjectMismatch,
    TaskChatRequest,
    TaskLinkOrigin,
    TaskLinkSource,
)
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store
from test_board_edit_storage import NOW, USER
from test_board_edit_storage import admit as admit_edit
from test_board_edit_storage import approve as approve_edit


class InjectedIds:
    def __init__(self) -> None:
        self.next_ids: deque[str] = deque()

    def new_id(self) -> str:
        return self.next_ids.popleft() if self.next_ids else uuid4().hex


@pytest.mark.parametrize("persistent", [False, True])
async def test_resource_identity_survives_collisions_and_deletion(
    tmp_path: Path, persistent: bool
) -> None:
    ids = InjectedIds()
    store = (
        SqliteSessionStore(tmp_path / "ids.db", ids=ids)
        if persistent
        else InMemorySessionStore(ids=ids)
    )
    try:
        first = await store.create_project(Project("first", "workspace-a", "First"))
        second = await store.create_project(Project("second", "workspace-a", "Second"))
        with pytest.raises(ProjectConflict):
            await store.create_project(Project(first.id, "workspace-b", "Different project"))
        assert await store.get_project(first.id) == first
        for owner in (first, second):
            await store.set_board_enabled(owner.workspace_id, owner.id, True)
        ids.next_ids.extend(("existing-card",))
        first_card = await store.create_board_card(
            first.workspace_id, first.id, creation_id="retry", title="Original"
        )
        ids.next_ids.extend((first_card.id, "second-card"))
        second_card = await store.create_board_card(
            second.workspace_id, second.id, creation_id="retry", title="Different"
        )
        assert second_card.id == "second-card"
        assert await store.get_board_card(first.workspace_id, first.id, first_card.id) == first_card

        agent = AgentConfig("agent", "Test agent", backend_id="stub")
        ids.next_ids.extend(("origin-session",))
        origin = await store.create(
            agent, "Origin", project_id=first.id, workspace_id=first.workspace_id
        )
        ids.next_ids.extend((origin.id, "second-session"))
        peer = await store.create(
            agent, "Peer", project_id=second.id, workspace_id=second.workspace_id
        )
        assert peer.id == "second-session"
        assert (await store.get(origin.id)).title == "Origin"
        await store.delete(origin.id)
        await store.delete_project(first.workspace_id, first.id)

        if isinstance(store, SqliteSessionStore):
            await store.aclose()
            store = SqliteSessionStore(store.db_path, ids=ids)
        with pytest.raises(ProjectConflict):
            await store.create_project(replace(first, name="Replacement"))
        ids.next_ids.extend((first_card.id, "third-card"))
        third_card = await store.create_board_card(
            second.workspace_id, second.id, creation_id="third", title="New"
        )
        assert third_card.id == "third-card"
        ids.next_ids.extend((origin.id, "third-session"))
        assert (await store.create(agent, "New session")).id == "third-session"
    finally:
        await store.aclose()


def request_for(
    project: Project, card_id: str, session_id: str, request_id: str
) -> TaskChatRequest:
    return TaskChatRequest(
        project.workspace_id, CardAddress(project.id, card_id), session_id, USER, request_id, None
    )


def admission_for(session_id: str, key: str) -> tuple[Turn, UserMessage]:
    message = UserMessage(f"message-{key}", (TextPart("placeholder"),), author=USER)
    return Turn(f"turn-{key}", session_id, "running", input_message_id=message.id), message


@pytest.fixture(params=["memory", "sqlite"])
async def links_store(request: pytest.FixtureRequest, tmp_path: Path):
    store = (
        SqliteSessionStore(tmp_path / "sessions.db")
        if request.param == "sqlite"
        else InMemorySessionStore()
    )
    try:
        yield store
    finally:
        await store.aclose()


async def test_first_title_claim_and_associations_survive_session_changes(links_store) -> None:
    store = links_store
    first = Project("project", "workspace", "Project")
    second = Project("second", "workspace", "Second")
    for project in (first, second):
        await store.create_project(project)
        await store.set_board_enabled(project.workspace_id, project.id, True)
    scope = (first.workspace_id, first.id)
    agent = AgentConfig("agent", "Agent")
    session = await store.create(agent, workspace_id=first.workspace_id, project_id=first.id)
    cleared = await store.create(agent, workspace_id=first.workspace_id, project_id=first.id)
    await store.set_title(cleared.id, "")

    cards = await asyncio.gather(
        *(
            store.create_board_card(
                *scope,
                creation_id=f"card-{index}",
                title=f"Card {index}",
                source=TaskLinkSource(session.id, f"call-{index}"),
            )
            for index in range(4)
        )
    )
    all_links = await store.read_task_session_links(session_ids=[session.id, cleared.id])
    assert {link.card.card_id for link in all_links} == {card.id for card in cards}
    # Either writer may win a SQLite lock, but future links leave that choice intact.
    chosen = (await store.get(session.id)).title
    assert chosen in {card.title for card in cards}
    assert (
        await store.create_board_card(
            *scope,
            creation_id="card-0",
            title="Card 0",
            source=TaskLinkSource(cleared.id, "foreign-retry"),
        )
        == cards[0]
    )
    assert not await store.read_task_session_links(session_ids=[cleared.id])
    target = await store.create_board_card(*scope, creation_id="http", title="Taken")
    source = TaskLinkSource(cleared.id, "take-1", "assistant-message")
    taken = await store.take_board_card(*scope, target.id, USER, source=source)
    assert await store.take_board_card(*scope, target.id, USER, source=source) == taken
    assert (await store.get(cleared.id)).title == ""
    [taken_link] = await store.read_task_session_links(card_ids=[target.id])
    assert [(event.origin, event.message_id) for event in taken_link.events] == [
        (TaskLinkOrigin.TAKE, "assistant-message")
    ]
    for destination in (second.id, None):
        await store.update_session(
            session.id,
            project_id=destination,
            update_project=True,
            workspace_id=scope[0],
        )
        assert await store.read_task_session_links(session_ids=[session.id]) == all_links
        assert (await store.get(session.id)).title == chosen
    await store.set_board_enabled(*scope, False)
    assert not await store.get_linked_task_states(scope[0], [target.id])
    with pytest.raises(BoardCardNotFound):
        await store.resolve_board_card_owner(scope[0], target.id)
    await store.set_board_enabled(*scope, True)
    assert (await store.get_linked_task_states(scope[0], [target.id]))[target.id].card == taken
    await store.delete(cleared.id)
    assert await store.read_task_session_links(card_ids=[target.id]) == (taken_link,)
    assert cleared.id not in await store.get_board_session_states({cleared.id})
    await store.delete_project(*scope)
    assert not await store.read_task_session_links(session_ids=[session.id])


async def test_take_chat_is_atomic_and_replays_original_admission(links_store) -> None:
    store = links_store
    project = Project("project", "workspace", "Project")
    scope = (project.workspace_id, project.id)
    await store.create_project(project)
    await store.set_board_enabled(*scope, True)
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=scope[0], project_id=scope[1]
    )
    card = await store.create_board_card(
        *scope, creation_id="new", title="/compact @First", description="  Literal\n"
    )
    edit_request, _ = await admit_edit(store, card, "pending-edit", title="Other title")
    request = request_for(project, card.id, session.id, "key")
    turn, message = admission_for(session.id, "key")
    with pytest.raises(SessionConflict):
        await store.admit_task_chat(request, turn, message, expected_count=1)
    assert await store.get_task_chat_receipt(request) is None
    assert await store.get_board_card(*scope, card.id) == card
    assert not (await store.get(session.id)).messages
    assert not await store.read_task_session_links(card_ids=[card.id])

    admit = store.admit_task_chat
    accepted, replay = await asyncio.gather(
        admit(request, turn, message, expected_count=0),
        admit(request, *admission_for(session.id, "second"), expected_count=0),
    )
    received = [item for item in (accepted, replay) if item.message is not None]
    assert len(received) == 1
    assert accepted.receipt.turn == replay.receipt.turn
    current = await store.get(session.id)
    assert current.title == card.title
    [saved] = current.messages
    assert saved.text == "/compact @First\n\n  Literal\n"
    assert saved.id == received[0].receipt.turn.input_message_id
    assert (await store.get_board_card(*scope, card.id)).taker == USER
    stale = await store.get_tool_approval_request(edit_request.session_id, edit_request.id)
    assert stale is not None and stale.edit_outcome is BoardEditOutcome.stale
    [pair] = await store.read_task_session_links(card_ids=[card.id])
    assert [(event.origin, event.message_id) for event in pair.events] == [
        (TaskLinkOrigin.TAKE_INTO_CHAT, saved.id)
    ]
    await store.finish_turn(received[0].receipt.turn.id, status="failed", reason="backend_error")
    await store.update_session(session.id, update_project=True, workspace_id=scope[0])
    assert await store.get_task_chat_receipt(request) == received[0].receipt
    with pytest.raises(TaskChatProjectMismatch):
        await admit(
            replace(request, request_id="new"), *admission_for(session.id, "new"), expected_count=1
        )
    feed = await store.list_session_feed_events(edit_request.session_id, USER.id, after=0)
    assert [event.type for event in feed] == ["board.updated"] * 3
    if isinstance(store, SqliteSessionStore):
        reopened = SqliteSessionStore(store.db_path)
        try:
            receipt = await reopened.get_task_chat_receipt(request)
            assert receipt == received[0].receipt
            assert await reopened.read_task_session_links(card_ids=[card.id]) == (pair,)
        finally:
            await reopened.aclose()


@pytest.mark.parametrize("version", [48, 49])
async def test_upgrade_duplicate_cards_backfills_moved_and_deleted_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    version: int,
    seed_legacy_ideas_result,
    use_legacy_board_result_reads,
) -> None:
    path = tmp_path / "legacy.db"
    ids = InjectedIds()
    first = ("workspace", "project")
    second = ("workspace", "peer")
    with monkeypatch.context() as legacy:
        use_legacy_board_result_reads(legacy)
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", version)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= version)
        )
        old = SqliteSessionStore(path, ids=ids)
        agent = await old.create_agent(Agent("agent", "Agent"))
        for workspace, owner in (first, second):
            await old.create_project(Project(owner, workspace, owner))
            await old.set_board_enabled(workspace, owner, True)

        ids.next_ids.append("duplicate")
        first_card = await old.create_board_card(
            *first, creation_id="retry", title="First", description="Historical"
        )
        ids.next_ids.append("duplicate")
        second_card = await old.create_board_card(
            *second,
            creation_id="retry",
            title="Second",
            description="Ideas",
            task_type=BoardTaskType.IDEAS,
        )
        unique = await old.create_board_card(*first, creation_id="unique", title="Unique")
        one = SessionAgentMemberConfig(agent.id, "One")
        two = SessionAgentMemberConfig(agent.id, "Two")
        launch_one = BoardRunLaunch(
            "same-run-id", BoardTaskType.TASK, first_card.description, (one,)
        )
        launch_two = BoardRunLaunch(
            "same-run-id", BoardTaskType.IDEAS, second_card.description, (one, two)
        )
        moved = await old.create_board_run(*first, first_card.id, launch_one)
        missing = await old.create_board_run(*second, second_card.id, launch_two)
        assert moved.turn and missing.turn
        await old.finish_turn(moved.turn_id, status="finished")
        await old.update_session(
            moved.session_id,
            project_id=second[1],
            workspace_id=second[0],
            update_project=True,
            title="Old user title",
        )
        await seed_legacy_ideas_result(old, missing.session_id, "old-result", NOW)
        old_result = await old.get_board_result(*second, "old-result")
        await old.delete(missing.session_id)
        pending = (
            await admit_edit(old, first_card, "legacy-edit", title="Renamed")
            if version == 49
            else None
        )
        await old.aclose()

    upgraded = SqliteSessionStore(path, ids=ids)
    try:
        assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
        a = await upgraded.get_board_card(*first, "duplicate")
        b = await upgraded.get_board_card(*second, "duplicate")
        assert len({a.id, b.id, "duplicate"}) == 3
        assert await upgraded.get_board_card(*first, unique.id) == unique
        with pytest.raises(BoardCardNotFound):
            await upgraded.resolve_board_card_owner("workspace", "duplicate")
        assert await upgraded.resolve_board_card_owner("workspace", a.id) == CardAddress(
            first[1], a.id
        )
        assert (
            await upgraded.create_board_card(
                *first, creation_id="retry", title="First", description="Historical"
            )
            == a
        )
        assert (
            await upgraded.create_board_run(*first, "duplicate", launch_one)
        ).session_id == moved.session_id
        assert (
            await upgraded.create_board_run(*second, "duplicate", launch_two)
        ).session_id == missing.session_id
        [run] = await upgraded.list_board_card_runs(*second, "duplicate")
        assert not run.available and run.result_id == "old-result"
        [canonical_run] = await upgraded.list_board_card_runs(*second, b.id)
        assert canonical_run == run
        [summary] = await upgraded.list_board_results(*second)
        assert summary["card_id"] == b.id and summary["id"] == run.result_id
        result = await upgraded.get_board_result(*second, "old-result")
        assert result == old_result and result["card_id"] == "duplicate"
        links = await upgraded.read_task_session_links(card_ids=[a.id, b.id])
        by_session = {link.session_id: link for link in links}
        assert by_session[moved.session_id].events[0].message_id == moved.turn.input_message_id
        assert by_session[moved.session_id].latest_at == moved.turn.started_at
        assert by_session[missing.session_id].events[0].message_id is None
        assert (await upgraded.get(moved.session_id)).title == "Old user title"
        assert (await upgraded.get(moved.session_id)).project_id == second[1]
        if pending is not None:
            resolution = await approve_edit(upgraded, pending)
            assert resolution.receipt is not None
            assert resolution.receipt.card.id == a.id and resolution.receipt.card.title == "Renamed"
            assert resolution.request.preview == pending[1]
        async with upgraded._agent_transaction() as conn:
            stored_results = await (
                await conn.execute("SELECT id, card_id, kind FROM project_board_results")
            ).fetchall()
            assert [tuple(row) for row in stored_results] == [("old-result", b.id, "ideas")]
            with pytest.raises(sqlite3.IntegrityError):
                await conn.execute("UPDATE project_board_cards SET id=? WHERE id=?", (a.id, b.id))
            assert await (await conn.execute("PRAGMA foreign_key_check")).fetchall() == []
    finally:
        await upgraded.aclose()

    backup = path.with_name(f"{path.name}.bak-{version}")
    with closing(sqlite3.connect(backup)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (version,)
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute(
            "SELECT COUNT(*) FROM project_board_cards WHERE id='duplicate'"
        ).fetchone() == (2,)
        assert conn.execute("SELECT id, card_id FROM project_board_results").fetchall() == [
            ("old-result", "duplicate")
        ]
    reopened = SqliteSessionStore(path)
    try:
        assert await reopened.get_board_result(*second, "old-result") == old_result
        assert await reopened.read_task_session_links(card_ids=[a.id, b.id]) == links
    finally:
        await reopened.aclose()


async def test_batched_link_reads_have_fixed_query_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteSessionStore(tmp_path / "batch.db")
    try:
        scope = ("workspace", "project")
        await store.create_project(Project(scope[1], scope[0], "Project"))
        await store.set_board_enabled(*scope, True)
        data = []
        for n in range(12):
            session = await store.create(
                AgentConfig("agent", "Agent"), workspace_id=scope[0], project_id=scope[1]
            )
            card = await store.create_board_card(
                *scope,
                creation_id=f"create-{n}",
                title=f"Task {n}",
                source=TaskLinkSource(session.id, f"call-{n}"),
            )
            data.append((session.id, card.id))
        connect = store._connect
        queries: list[str] = []

        @asynccontextmanager
        async def trace():
            async with connect() as conn:
                await conn.set_trace_callback(queries.append)
                try:
                    yield conn
                finally:
                    await conn.set_trace_callback(None)

        monkeypatch.setattr(store, "_connect", trace)
        for size in (1, 12):
            queries.clear()
            sessions, cards = zip(*data[:size], strict=True)
            from_sessions = await store.read_task_session_links(session_ids=sessions)
            from_cards = await store.read_task_session_links(card_ids=cards)
            assert from_sessions == from_cards
            assert len(from_sessions) == size
            assert len(await store.get_linked_task_states(scope[0], cards)) == size
            assert len(await store.get_board_session_states(set(sessions))) == size
            assert len([query for query in queries if query.lstrip().startswith("SELECT")]) == 4
    finally:
        await store.aclose()


async def test_take_admission_serializes_with_column_and_membership_changes(links_store) -> None:
    store = links_store
    project = Project("project", "workspace", "Project")
    scope = (project.workspace_id, project.id)
    await store.create_project(project)
    await store.set_board_enabled(*scope, True)
    agent = AgentConfig("agent", "Agent")
    session = await store.create(agent, workspace_id=scope[0], project_id=scope[1])
    card = await store.create_board_card(*scope, creation_id="column-race", title="Claim")
    request = request_for(project, card.id, session.id, "key")
    other = Author("agent", "another")
    take_result, admitted = await asyncio.gather(
        store.take_board_card(*scope, card.id, other),
        store.admit_task_chat(request, *admission_for(session.id, "key"), expected_count=0),
        return_exceptions=True,
    )
    assert isinstance(admitted, TaskChatAdmission)
    final = await store.get_board_card(*scope, card.id)
    if isinstance(take_result, BoardMoveConflict):
        assert final.taker == USER
    else:
        assert final.taker == other
    await store.finish_turn(admitted.receipt.turn.id, status="finished")
    second = await store.create(agent, workspace_id=scope[0], project_id=scope[1])
    another = await store.create_board_card(*scope, creation_id="move-race", title="Move")
    request = request_for(project, another.id, second.id, "move")
    moved, accepted = await asyncio.gather(
        store.update_session(second.id, update_project=True, workspace_id=scope[0]),
        store.admit_task_chat(request, *admission_for(second.id, "move"), expected_count=0),
        return_exceptions=True,
    )
    snapshot = await store.get(second.id)
    if moved is None:
        assert isinstance(accepted, TaskChatProjectMismatch)
        assert snapshot.project_id is None and not snapshot.messages
        assert await store.get_board_card(*scope, another.id) == another
    else:
        assert isinstance(moved, SessionBusy) and isinstance(accepted, TaskChatAdmission)
        assert snapshot.project_id == project.id and snapshot.messages


@pytest.mark.parametrize(
    "task_type, group",
    [
        (BoardTaskType.TASK, False),
        (BoardTaskType.TASK, True),
        (BoardTaskType.IDEAS, True),
        (BoardTaskType.REVIEW, True),
        (BoardTaskType.DEBATE, True),
    ],
)
async def test_run_links_preserve_admitted_input_and_title_on_replay(
    tmp_path: Path, task_type: BoardTaskType, group: bool
) -> None:
    store = SqliteSessionStore(tmp_path / "runs.db")
    try:
        scope = ("workspace", "project")
        await store.create_project(Project(scope[1], scope[0], "Project"))
        await store.set_board_enabled(*scope, True)
        agent = await store.create_agent(Agent("agent", "Agent"))
        description = "  Description only\n"
        card = await store.create_board_card(
            *scope,
            creation_id="card",
            title="Title at launch",
            description=description,
            task_type=task_type,
        )
        first = SessionAgentMemberConfig(agent.id, "One")
        members = (first, SessionAgentMemberConfig(agent.id, "Two")) if group else (first,)
        launch = BoardRunLaunch(
            "launch",
            task_type,
            description,
            members,
            holder_index=0 if task_type == BoardTaskType.REVIEW else None,
        )
        admission = await store.create_board_run(*scope, card.id, launch)
        assert admission.session and admission.session.title == card.title
        persisted = await store.get(admission.session_id)
        assert persisted.title == card.title
        [message] = persisted.messages
        assert message.text == description
        [link] = await store.read_task_session_links(card_ids=[card.id])
        [history] = await store.list_board_card_runs(*scope, card.id)
        assert link.session_id == history.session_id == persisted.id
        assert [(event.origin, event.message_id) for event in link.events] == [
            (TaskLinkOrigin.RUN, message.id)
        ]

        edit = await admit_edit(store, card, "rename", title="Renamed card")
        resolution = await approve_edit(store, edit)
        assert resolution.receipt is not None and resolution.receipt.card.title == "Renamed card"
        replay = await store.create_board_run(*scope, card.id, launch)
        assert replay.replayed and replay.session_id == persisted.id
        assert (await store.get(persisted.id)).title == "Title at launch"
        assert await store.read_task_session_links(card_ids=[card.id]) == (link,)
        assert await store.list_board_card_runs(*scope, card.id) == (history,)
    finally:
        await store.aclose()


async def test_task_chat_rolls_back_after_a_late_persistence_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteSessionStore(tmp_path / "rollback.db")
    try:
        project = Project("project", "workspace", "Project")
        scope = (project.workspace_id, project.id)
        await store.create_project(project)
        await store.set_board_enabled(*scope, True)
        card = await store.create_board_card(*scope, creation_id="new", title="Rollback")
        session = await store.create(
            AgentConfig("agent", "Agent"), workspace_id=scope[0], project_id=scope[1]
        )
        request = request_for(project, card.id, session.id, "key")
        turn, message = admission_for(session.id, "key")

        async def fail(*args: object) -> None:
            raise StorageError("injected board event write failure")

        with monkeypatch.context() as patch:
            patch.setattr(store, "_record_board_event", fail)
            with pytest.raises(StorageError, match="injected"):
                await store.admit_task_chat(request, turn, message, expected_count=0)
        assert await store.get_task_chat_receipt(request) is None
        assert await store.get_turn(turn.id) is None
        assert await store.get_board_card_revision(*scope, card.id) == (card, 1)
        assert not await store.read_task_session_links(card_ids=[card.id])
        persisted = await store.get(session.id)
        assert not persisted.messages and not persisted.title
        accepted = await store.admit_task_chat(request, turn, message, expected_count=0)
        assert accepted.message is not None
    finally:
        await store.aclose()
