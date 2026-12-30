import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from aodev_core.board_relations import (
    BoardDependencyBlocked,
    RelationAddition,
    RelationApprovalResolution,
    RelationInput,
    RelationKind,
    RelationOutcome,
    RelationRemoval,
)
from aodev_core.domain import AgentConfig, Author, Project, SessionAgentMemberConfig, Turn
from aodev_core.errors import StorageError, ToolApprovalDecisionConflict
from aodev_core.kanban import (
    BoardCardNotFound,
    BoardCreationConflict,
    BoardResultNotFound,
    BoardRunLaunch,
    BoardTaskType,
    BoardUnavailable,
    BoardWorkerConflict,
    ColumnRole,
)
from aodev_core.task_session_links import TaskLinkSource
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store
from test_board_edit_storage import PROJECT, USER, WORKSPACE, card_for
from test_task_session_links import admission_for, request_for

SCOPE = WORKSPACE, PROJECT
AGENT = Author("agent", "agent")
NOW = "2026-12-30T12:00:00Z"


@pytest.fixture(params=["memory", "sqlite"])
async def store_pair(request, tmp_path):
    if request.param == "sqlite":
        owner = SqliteSessionStore(tmp_path / "relations.db")
        peer = SqliteSessionStore(owner.db_path)
    else:
        owner = peer = InMemorySessionStore()
    await owner.create_project(Project(PROJECT, WORKSPACE, "Project"))
    await owner.set_board_enabled(*SCOPE, True)
    try:
        yield owner, peer
    finally:
        await owner.aclose()
        if peer is not owner:
            await peer.aclose()


async def origin(store, key: str = "call") -> TaskLinkSource:
    chat = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    return TaskLinkSource(chat.id, key, "origin-message")


def relation(kind: RelationKind, target, **selectors) -> RelationInput:
    return RelationInput(kind, target.id, " Required for this work. ", **selectors)


async def preview(store, source, id, change):
    return await store.prepare_relation_review(*SCOPE, id, change, source, AGENT, USER)


async def resolve(store, source, review, decision="allow_once"):
    return await store.resolve_relation_review(source.session_id, review.id, USER, decision)


async def count_board_events(store, source):
    events = await store.list_session_feed_events(source.session_id, USER.id, after=0)
    return sum(event.type == "board.updated" for event in events)


async def test_atomic_creation_and_retained_origin(store_pair):
    store, peer = store_pair
    source = await origin(store)
    a = await card_for(store, "a")
    sibling = Project("foreign", WORKSPACE, "Other")
    await store.create_project(sibling)
    await store.set_board_enabled(WORKSPACE, sibling.id, True)
    foreign = await store.create_board_card(
        WORKSPACE, sibling.id, creation_id="foreign", title="Foreign"
    )
    related = relation(RelationKind.RELATED_TO, a)
    depends = relation(RelationKind.DEPENDS_ON, a)
    baseline = await count_board_events(store, source)
    invalid = related, relation(RelationKind.DERIVED_FROM, foreign)
    with pytest.raises(BoardCardNotFound):
        await store.create_board_card(
            *SCOPE, creation_id="b", title="B", source=source, relations=invalid
        )
    graph = await store.get_board_relation_graph(*SCOPE)
    assert graph.board.cards == (a,) and graph.relations == ()
    assert await count_board_events(store, source) == baseline

    b = await store.create_board_card(
        *SCOPE, creation_id="b", title="B", source=source, relations=(related, depends)
    )
    graph = await peer.get_board_relation_graph(*SCOPE)
    assert len(graph.relations) == 2
    assert await count_board_events(store, source) == baseline + 1
    original = next(link for link in graph.relations if link.kind == RelationKind.RELATED_TO)
    reverse = RelationAddition(a.id, replace(related, target_card_id=b.id, reason="different"))
    assert await peer.add_board_relation(*SCOPE, reverse, source) == original
    assert await count_board_events(store, source) == baseline + 1

    removed = RelationRemoval(original.id, "Simplify.")
    denied = await preview(store, source, "deny", removed)
    assert (await resolve(peer, source, denied, "deny")).outcome == RelationOutcome.DENIED
    assert await count_board_events(store, source) == baseline + 1
    with pytest.raises(ToolApprovalDecisionConflict):
        await resolve(peer, source, denied)
    accepted = await preview(store, source, "accept", removed)
    assert await peer.get_relation_review(source.session_id, accepted.id, USER) == accepted
    assert (
        await peer.resolve_relation_review(source.session_id, accepted.id, AGENT, "allow_once")
        is None
    )
    assert (await resolve(peer, source, accepted)).outcome == RelationOutcome.APPLIED
    assert await resolve(peer, source, accepted) == await resolve(store, source, accepted)
    assert await count_board_events(store, source) == baseline + 2
    retried = await peer.create_board_card(
        *SCOPE, creation_id="b", title="B", source=source, relations=(related, depends)
    )
    assert retried.id == b.id
    with pytest.raises(BoardCreationConflict):
        await peer.create_board_card(
            *SCOPE,
            creation_id="b",
            title="B",
            source=source,
            relations=(replace(related, reason="New"), depends),
        )
    graph = await store.get_board_relation_graph(*SCOPE)
    [remaining] = graph.relations
    assert remaining.kind == RelationKind.DEPENDS_ON and remaining.origin == source
    await store.update_session(
        source.session_id, project_id=None, update_project=True, workspace_id=WORKSPACE
    )
    assert (await peer.get_board_relation_graph(*SCOPE)).relations == (remaining,)
    await store.delete(source.session_id)
    await store.set_board_enabled(*SCOPE, False)
    with pytest.raises(BoardUnavailable):
        await peer.get_board_relation_graph(*SCOPE)
    await store.set_board_enabled(*SCOPE, True)
    assert (await peer.get_board_relation_graph(*SCOPE)).relations == (remaining,)


async def test_parallel_worker_provenance_and_unlink(store_pair):
    store, peer = store_pair
    source = await origin(store)
    a = await card_for(store, "a")
    foreign = await card_for(store, "foreign")
    first = (await store.start_board_work(*SCOPE, a.id, USER, "first")).work.worker.id
    second = (await store.start_board_work(*SCOPE, a.id, USER, "second")).work.worker.id
    foreign_worker = (
        await store.start_board_work(*SCOPE, foreign.id, USER, "foreign")
    ).work.worker.id
    b = await card_for(store, "b")
    c = await card_for(store, "c")
    f = RelationKind.DERIVED_FROM
    with pytest.raises(BoardWorkerConflict):
        await store.add_board_relation(
            *SCOPE, RelationAddition(b.id, relation(f, a, source_worker_id=foreign_worker)), source
        )
    links = [
        await store.add_board_relation(
            *SCOPE, RelationAddition(b.id, relation(f, a, source_worker_id=worker)), source
        )
        for worker in (first, second)
    ]
    retained = await store.add_board_relation(
        *SCOPE, RelationAddition(c.id, relation(f, a, source_worker_id=first)), source
    )
    tombstone = await preview(store, source, "unlink", RelationRemoval(links[0].id, "Outdated."))
    await resolve(peer, source, tombstone)

    baseline = await count_board_events(store, source)
    later = await peer.finish_board_work(*SCOPE, a.id, second, USER, "finish-2", "Second result.")
    pending = next(
        row
        for row in (await peer.get_board_relation_graph(*SCOPE)).relations
        if row.id == retained.id
    )
    assert pending.source_worker_id == first and pending.source_result_id is None
    earlier = await store.finish_board_work(*SCOPE, a.id, first, USER, "finish-1", "First result.")
    assert await count_board_events(store, source) == baseline + 2
    assert (
        await peer.finish_board_work(*SCOPE, a.id, second, USER, "finish-2", "Second result.")
        == later
    )
    assert await count_board_events(store, source) == baseline + 2
    resolved = {row.id: row for row in (await peer.get_board_relation_graph(*SCOPE)).relations}
    assert links[0].id not in resolved
    assert resolved[retained.id].source_result_id == earlier.result.id
    link = resolved[links[1].id]
    assert link.source_result_id == later.result.id
    assert link.identity == links[1].identity
    same = await peer.add_board_relation(
        *SCOPE, RelationAddition(b.id, relation(f, a, source_result_id=later.result.id)), source
    )
    assert link == same
    with pytest.raises(BoardResultNotFound):
        await peer.add_board_relation(
            *SCOPE,
            RelationAddition(b.id, relation(f, foreign, source_result_id=later.result.id)),
            source,
        )
    distinct = await store.add_board_relation(
        *SCOPE, RelationAddition(b.id, relation(f, a, source_result_id=earlier.result.id)), source
    )
    assert distinct.id != link.id and distinct.source_result_id == earlier.result.id
    assert (await peer.list_card_results(*SCOPE, a.id)).items == (earlier.result, later.result)


@pytest.mark.parametrize("outcome", ["failed", "cancelled"])
async def test_chat_terminal_outcomes_resolve_links(store_pair, outcome):
    store, peer = store_pair
    source = await origin(store)
    current = await store.get_project(PROJECT)
    a = await card_for(store, "a")
    b = await card_for(store, "b")
    request = replace(request_for(current, a.id, source.session_id, "chat"), track_work=True)
    turn, message = admission_for(source.session_id, "chat")
    worker = (
        await store.admit_task_chat(request, turn, message, expected_count=0)
    ).receipt.worker_id
    link = await peer.add_board_relation(
        *SCOPE,
        RelationAddition(b.id, relation(RelationKind.DERIVED_FROM, a, source_worker_id=worker)),
        source,
    )
    baseline = await count_board_events(store, source)
    assert await store.finish_turn(turn.id, status=outcome)
    assert not await peer.finish_turn(turn.id, status=outcome)
    [result] = (await peer.list_card_results(*SCOPE, a.id)).items
    [resolved] = (await peer.get_board_relation_graph(*SCOPE)).relations
    assert resolved.id == link.id and resolved.source_result_id == result.id
    assert result.outcome == outcome and result.worker.id == worker
    assert await count_board_events(store, source) == baseline + 1


@pytest.mark.parametrize("disjoint", [False, True])
async def test_concurrent_edges_serialize_complete_cycle(store_pair, disjoint):
    store, peer = store_pair
    source = await origin(store)
    a, b, c, d = [await card_for(store, name) for name in "abcd"]
    kind = RelationKind.DEPENDS_ON
    if disjoint:
        for name, subject, target in (("bridge-1", b, c), ("bridge-2", d, a)):
            bridge = await preview(
                store, source, name, RelationAddition(subject.id, relation(kind, target))
            )
            await resolve(store, source, bridge)
    left = await preview(store, source, "left", RelationAddition(a.id, relation(kind, b)))
    tail, head = (c, d) if disjoint else (b, a)
    right = await preview(peer, source, "right", RelationAddition(tail.id, relation(kind, head)))
    baseline = await count_board_events(store, source)
    first, second = await asyncio.gather(resolve(store, source, left), resolve(peer, source, right))
    assert {first.outcome, second.outcome} == {RelationOutcome.APPLIED, RelationOutcome.STALE}
    loser, proposal = (first, left) if first.cycle else (second, right)
    path = [card.id for card in loser.cycle]
    assert path[:2] == [proposal.relation.subject_id, proposal.relation.object_id]
    assert path[-1] == path[0] and len(path) == (5 if disjoint else 3)
    assert await count_board_events(store, source) == baseline + 1


async def test_reopening_races_fresh_admission_but_replays(store_pair):
    store, peer = store_pair
    source = await origin(store)
    a = await card_for(store, "a")
    b = await store.create_board_card(
        *SCOPE, creation_id="b", title="B", relations=(relation(RelationKind.DEPENDS_ON, a),)
    )
    work = await store.start_board_work(*SCOPE, a.id, USER, "a")
    await store.finish_board_work(*SCOPE, a.id, work.work.worker.id, USER, "finish", "Done.")
    receipt = await store.start_board_work(*SCOPE, b.id, USER, "original")
    baseline = await count_board_events(store, source)
    reopened, fresh = await asyncio.gather(
        store.start_board_work(*SCOPE, a.id, USER, "reopen"),
        peer.start_board_work(*SCOPE, b.id, USER, "fresh"),
        return_exceptions=True,
    )
    if isinstance(fresh, BoardDependencyBlocked):
        assert [item.id for item in fresh.blockers] == [a.id]
    else:
        assert not isinstance(fresh, BaseException)
    assert not isinstance(reopened, BaseException)
    assert await count_board_events(store, source) == baseline + (
        1 if isinstance(fresh, Exception) else 2
    )
    assert await peer.start_board_work(*SCOPE, b.id, USER, "original") == receipt
    before = await peer.get_board_card(*SCOPE, b.id)
    with pytest.raises(BoardDependencyBlocked):
        await peer.start_board_work(*SCOPE, b.id, USER, "blocked")
    current = await peer.get_project(PROJECT)
    request = replace(request_for(current, b.id, source.session_id, "blocked"), track_work=True)
    turn, message = admission_for(source.session_id, "blocked")
    snapshots = await peer.get(source.session_id)
    with pytest.raises(BoardDependencyBlocked):
        await peer.admit_task_chat(request, turn, message, expected_count=0)
    assert await peer.get(source.session_id) == snapshots
    assert await peer.get_board_card(*SCOPE, b.id) == before
    await store.finish_board_work(*SCOPE, b.id, receipt.work.worker.id, USER, "finish-b", "Done.")


async def test_v52_upgrade_backup_atomic_retry_and_reopen(tmp_path, monkeypatch):
    database = tmp_path / "legacy.db"
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 52)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(item for item in migrations if item[0] <= 52)
        )
        old = SqliteSessionStore(database)
        await old.create_project(Project(PROJECT, WORKSPACE, "Project"))
        await old.set_board_enabled(*SCOPE, True)
        a = await card_for(old, "a")
        b = await card_for(old, "b")
        active = await old.start_board_work(*SCOPE, a.id, USER, "existing")
        source = await origin(old)
        assert await old.schema_version() == 52
        await old.aclose()
    with monkeypatch.context() as broken:
        broken.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                (version, sql + "INVALID SQL;" if version == 53 else sql)
                for version, sql in migrations
            ),
        )
        with pytest.raises(sqlite3.OperationalError):
            await SqliteSessionStore(database).schema_version()
    backup = database.with_name(database.name + ".bak-52")
    snapshot = backup.read_bytes()
    for path in (database, backup):
        with closing(sqlite3.connect(path)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone() == (52,)
            assert conn.execute("SELECT COUNT(*) FROM project_board_cards").fetchone() == (2,)
            assert conn.execute("SELECT COUNT(*) FROM project_board_workers").fetchone() == (1,)
            assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    upgraded = SqliteSessionStore(database)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await upgraded.get_board_relation_graph(*SCOPE)).relations == ()
    assert (await card_for(upgraded, "b")) == b
    assert await upgraded.start_board_work(*SCOPE, a.id, USER, "existing") == active
    link = await upgraded.add_board_relation(
        *SCOPE, RelationAddition(a.id, relation(RelationKind.RELATED_TO, b)), source
    )
    await upgraded.aclose()
    reopened = SqliteSessionStore(database)
    assert (await reopened.get_board_relation_graph(*SCOPE)).relations == (link,)
    assert backup.read_bytes() == snapshot
    await reopened.aclose()
    with closing(sqlite3.connect(database)) as conn:
        conn.execute(f"PRAGMA user_version = {sqlite_store.SCHEMA_VERSION + 1}")
    with pytest.raises(StorageError, match="newer"):
        await SqliteSessionStore(database).schema_version()


async def test_fresh_schema_has_relations_without_backup(tmp_path):
    database = tmp_path / "fresh.db"
    store = SqliteSessionStore(database)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    await store.aclose()
    assert not list(tmp_path.glob("*.bak-*"))


@pytest.mark.parametrize(
    "task_type, size",
    [
        (BoardTaskType.TASK, 1),
        (BoardTaskType.TASK, 2),
        (BoardTaskType.IDEAS, 2),
        (BoardTaskType.REVIEW, 2),
        (BoardTaskType.DEBATE, 2),
    ],
)
async def test_runs_check_dependencies_before_creating_sessions(tmp_path, task_type, size):
    store = SqliteSessionStore(tmp_path / "runs.db")
    try:
        await store.create_project(Project(PROJECT, WORKSPACE, "Project"))
        await store.set_board_enabled(*SCOPE, True)
        source = await origin(store)
        a = await card_for(store, "a")
        b = await store.create_board_card(
            *SCOPE,
            creation_id="b",
            title="B",
            description="Launch.",
            task_type=task_type,
            relations=(relation(RelationKind.DEPENDS_ON, a),),
        )
        launch = BoardRunLaunch(
            "launch",
            task_type,
            None,
            tuple(SessionAgentMemberConfig("agent", label) for label in ("One", "Two")[:size]),
            holder_index=0 if task_type == BoardTaskType.REVIEW else None,
            work_actor=USER,
        )
        sessions = await store.list(20, project_id=PROJECT)
        events = await count_board_events(store, source)
        with pytest.raises(BoardDependencyBlocked) as blocked:
            await store.create_board_run(*SCOPE, b.id, launch)
        assert [item.id for item in blocked.value.blockers] == [a.id]
        assert await store.list(20, project_id=PROJECT) == sessions
        assert await count_board_events(store, source) == events
        assert await store.list_board_card_runs(*SCOPE, b.id) == ()
        assert await store.get_board_card(*SCOPE, b.id) == b
        columns = (await store.get_board(*SCOPE)).columns
        done = next(column for column in columns if column.role == ColumnRole.DONE)
        await store.rename_board_column(*SCOPE, done.id, "Closed")
        work = await store.start_board_work(*SCOPE, a.id, USER, "start")
        await store.finish_board_work(*SCOPE, a.id, work.work.worker.id, USER, "finish", "Done.")
        result = await store.create_board_run(*SCOPE, b.id, launch)
        await store.start_board_work(*SCOPE, a.id, USER, "reopen")
        replay = await store.create_board_run(*SCOPE, b.id, launch)
        assert (replay.session_id, replay.worker_id) == (result.session_id, result.worker_id)
        with pytest.raises(BoardDependencyBlocked):
            await store.create_board_run(*SCOPE, b.id, replace(launch, launch_id="new"))
    finally:
        await store.aclose()


async def _admitted_review(store, source, change, request_id):
    review = await store.prepare_relation_review(
        *SCOPE,
        request_id,
        change,
        source,
        AGENT,
        USER,
        project_name="Project",
        agent_name="Agent",
    )
    session = await store.get(source.session_id)
    turn = await store.active_turn_for_session(session.id)
    if turn is None:
        turn = Turn(f"turn-{request_id}", session.id, "running", datetime.now(UTC))
        await store.create_turn(turn)
    request = ToolApprovalRequest(
        request_id,
        session.id,
        turn.id,
        session.agent_participants[0].id,
        f"call-{request_id}",
        "project_board_link",
        "project_board_link",
        False,
        created_at=NOW,
        updated_at=NOW,
        relation_preview=review.preview(),
    )
    await store.create_tool_approval_request(request)
    return review, request


async def test_relation_approval_settles_once_with_the_exact_preview(store_pair):
    store, peer = store_pair
    source = await origin(store)
    a = await card_for(store, "a")
    b = await card_for(store, "b")
    review, request = await _admitted_review(
        store, source, RelationAddition(b.id, relation(RelationKind.DEPENDS_ON, a)), "review"
    )
    assert (review.preview().subject.id, review.preview().object.id) == (b.id, a.id)
    preview = request.relation_preview
    assert (preview.project_name, preview.agent_name, preview.operation) == (
        "Project",
        "Agent",
        "add",
    )
    assert (preview.subject.id, preview.object.id) == (b.id, a.id)
    assert preview.blocking_effect == "adds_prerequisite"
    with pytest.raises(ValueError, match="exact review"):
        await store.resolve_tool_approval_request(source.session_id, request.id, "allow_once", NOW)
    reloaded = await peer.get_tool_approval_request(source.session_id, request.id)
    assert reloaded is not None and reloaded.relation_preview == preview
    assert [
        item.id for item in await peer.list_pending_tool_approval_requests(source.session_id)
    ] == [request.id]

    with pytest.raises(ValueError, match="preview"):
        await store.resolve_relation_approval(
            source.session_id, request.id, USER, "allow_once", None, NOW
        )
    with pytest.raises(ToolApprovalDecisionConflict, match="eligible"):
        await store.resolve_relation_approval(
            source.session_id, request.id, USER, "allow_in_session", request.id, NOW
        )
    assert await store.resolve_relation_approval(
        source.session_id, request.id, USER, "allow_once", request.id, NOW
    ) == RelationApprovalResolution(reloaded.relation_preview, RelationOutcome.APPLIED)
    assert await store.resolve_relation_approval(
        source.session_id, request.id, USER, "allow_once", request.id, NOW
    ) == RelationApprovalResolution(reloaded.relation_preview, RelationOutcome.APPLIED)
    with pytest.raises(ToolApprovalDecisionConflict):
        await store.resolve_relation_approval(
            source.session_id, request.id, USER, "deny", request.id, NOW
        )
    assert len((await store.get_board_relation_graph(*SCOPE)).relations) == 1


async def _approved_dependency(store, source, dependent, prerequisite, request_id):
    review, request = await _admitted_review(
        store,
        source,
        RelationAddition(dependent.id, relation(RelationKind.DEPENDS_ON, prerequisite)),
        request_id,
    )
    resolution = await store.resolve_relation_approval(
        source.session_id, request.id, USER, "allow_once", request.id, NOW
    )
    assert resolution == RelationApprovalResolution(review.preview(), RelationOutcome.APPLIED)
    return next(
        link
        for link in (await store.get_board_relation_graph(*SCOPE)).relations
        if link.subject_id == dependent.id and link.object_id == prerequisite.id
    )


async def test_relation_approval_denial_staleness_and_competing_reviews(store_pair):
    store, _ = store_pair
    source = await origin(store)
    a = await card_for(store, "a")
    b = await card_for(store, "b")
    c = await card_for(store, "c")
    added = await _approved_dependency(store, source, a, b, "seed")
    review, request = await _admitted_review(
        store, source, RelationRemoval(added.id, "The plan changed."), "remove"
    )
    assert request.relation_preview.blocking_effect == "removes_prerequisite"
    assert await store.resolve_relation_approval(
        source.session_id, request.id, USER, "deny", request.id, NOW
    ) == RelationApprovalResolution(request.relation_preview, RelationOutcome.DENIED)
    assert len((await store.get_board_relation_graph(*SCOPE)).relations) == 1

    first, first_request = await _admitted_review(
        store, source, RelationAddition(c.id, relation(RelationKind.DEPENDS_ON, a)), "first"
    )
    second, second_request = await _admitted_review(
        store, source, RelationAddition(a.id, relation(RelationKind.DEPENDS_ON, c)), "second"
    )
    assert await store.resolve_relation_approval(
        source.session_id, first_request.id, USER, "allow_once", first_request.id, NOW
    ) == RelationApprovalResolution(first.preview(), RelationOutcome.APPLIED)
    stale = await store.resolve_relation_approval(
        source.session_id, second_request.id, USER, "allow_once", second_request.id, NOW
    )
    assert stale is not None and stale.outcome == RelationOutcome.STALE and stale.cycle

    edit_review, edit_request = await _admitted_review(
        store, source, RelationAddition(c.id, relation(RelationKind.DEPENDS_ON, b)), "third"
    )
    await store.update_board_card_task_type(*SCOPE, b.id, BoardTaskType.BUG)
    assert await store.resolve_relation_approval(
        source.session_id, edit_request.id, USER, "allow_once", edit_request.id, NOW
    ) == RelationApprovalResolution(edit_review.preview(), RelationOutcome.STALE)

    other = Author("human", "other")
    assert (
        await store.resolve_relation_approval(
            source.session_id, edit_request.id, other, "allow_once", edit_request.id, NOW
        )
        is None
    )


async def test_start_snapshot_keeps_direct_references(store_pair):
    store, _ = store_pair
    source = await origin(store)
    a = await card_for(store, "a")
    b = await card_for(store, "b")
    link = await store.add_board_relation(
        *SCOPE, RelationAddition(a.id, relation(RelationKind.RELATED_TO, b)), source
    )
    session = await store.get(source.session_id)
    turn = Turn("snapshot-turn", session.id, "running", datetime.now(UTC))
    await store.create_turn(turn)
    receipt = await store.start_board_work(
        *SCOPE, a.id, USER, "start", turn_id=turn.id, source=source
    )
    captured = receipt.work.snapshot.relations
    assert [(item.id, item.direction.value, item.peer_id) for item in captured] == [
        (link.id, "related_to", b.id)
    ]
    await store.add_board_relation(
        *SCOPE, RelationAddition(a.id, relation(RelationKind.DERIVED_FROM, b)), source
    )
    assert receipt.work.snapshot.relations == captured
    [persisted] = await store.get_turn_board_work(turn)
    assert persisted.snapshot.relations == captured
