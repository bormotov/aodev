import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.board_edits import BoardEditOutcome
from aodev_core.board_relations import (
    BoardDependencyBlocked,
    RelationInput,
    RelationKind,
)
from aodev_core.domain import (
    Agent,
    AgentConfig,
    Author,
    Project,
    SessionAgentMemberConfig,
    TextPart,
)
from aodev_core.errors import AgentNotFound, ProjectNotFound, SessionConflict, StorageError
from aodev_core.kanban import (
    BoardResultNotFound,
    BoardRunLaunch,
    BoardTakeAssignmentConflict,
    BoardTaskType,
    BoardUnavailable,
    BoardWorkerConflict,
    BoardWorkerMember,
    BoardWorkerOrigin,
    BoardWorkOutcome,
    BoardWorkRequestConflict,
    ColumnRole,
)
from aodev_core.scenario_runs import ScenarioPhase, ScenarioStatus
from aodev_core.task_session_links import TaskChatProjectMismatch, TaskLinkSource
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store
from test_board_edit_storage import (
    NOW,
    PROJECT,
    USER,
    WORKSPACE,
    admit,
    approve,
    card_for,
)
from test_task_session_links import admission_for, request_for

SCOPE = (WORKSPACE, PROJECT)
AGENT = Author("agent", "agent")


@pytest.fixture(params=["memory", "sqlite"])
async def work_store(request, tmp_path):
    store = (
        SqliteSessionStore(tmp_path / "board-work.db")
        if request.param == "sqlite"
        else InMemorySessionStore()
    )
    await store.create_project(Project(PROJECT, WORKSPACE, "Project"))
    await store.set_board_enabled(*SCOPE, True)
    try:
        yield store
    finally:
        await store.aclose()


async def test_repeated_start_and_exact_finish_on_both_stores(work_store) -> None:
    store = work_store
    first = await card_for(store, "first")
    second = await card_for(store, "second")
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    source = TaskLinkSource(session.id, "same-call")
    member = BoardWorkerMember(session.agent_participant.id, AGENT.id, "agent")
    first_take = await store.start_board_work(*SCOPE, first.id, AGENT, "same-call", source=source)
    assert first_take.work.worker.roster == (member,)
    assert (
        await store.start_board_work(*SCOPE, first.id, AGENT, "same-call", source=source)
        == first_take
    )
    with pytest.raises(BoardWorkRequestConflict):
        await store.start_board_work(*SCOPE, second.id, AGENT, "same-call", source=source)
    assert (await store.get(session.id)).title == first.title
    manual = await store.start_board_work(*SCOPE, first.id, USER, "manual")
    other = await store.start_board_work(*SCOPE, second.id, USER, "other")
    assert len(manual.card.active_workers) == 2 and manual.card.taker == AGENT
    with pytest.raises(BoardWorkerConflict):
        await store.finish_board_work(*SCOPE, first.id, other.work.worker.id, USER, "wrong", "Bad")
    one, two = await asyncio.gather(
        store.finish_board_work(
            *SCOPE, first.id, manual.work.worker.id, AGENT, "one", " Agent summary. "
        ),
        store.finish_board_work(
            *SCOPE, first.id, first_take.work.worker.id, USER, "two", "Human summary."
        ),
    )
    board = await store.get_board(*SCOPE)
    done = next(col.id for col in board.columns if col.role is ColumnRole.DONE)
    current = await store.get_board_card(*SCOPE, first.id)
    assert current.column_id == done and not current.active_workers
    assert current.result_count == 2 and current.taker == AGENT
    assert one.result.author == AGENT and one.result.worker.actor == USER
    assert two.result.author == USER and two.result.worker.actor == AGENT
    assert one.result.summary == "Agent summary."
    assert (await store.get_board_card(*SCOPE, second.id)).active_workers == (other.work.worker,)
    page = await store.list_card_results(*SCOPE, first.id, limit=1)
    assert page.items[0].sequence == 2 and page.cursor
    restarted = await store.start_board_work(*SCOPE, first.id, USER, "restart")
    assert restarted.card.column_id != done and restarted.card.taker == AGENT
    assert (await store.list_card_results(*SCOPE, first.id, before=int(page.cursor))).items[
        0
    ].sequence == 1


async def test_take_reuses_chat_assignment_without_board_changes(work_store) -> None:
    store = work_store
    project = await store.get_project(PROJECT)
    prerequisite = await card_for(store, "prerequisite")
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    source = TaskLinkSource(session.id, "dependency")
    card = await store.create_board_card(
        *SCOPE,
        creation_id="work",
        title="Work",
        relations=(RelationInput(RelationKind.DEPENDS_ON, prerequisite.id, "Needed"),),
    )
    prior = await store.start_board_work(*SCOPE, prerequisite.id, USER, "prior")
    await store.finish_board_work(
        *SCOPE, prerequisite.id, prior.work.worker.id, USER, "prior", "Ready."
    )
    request = replace(request_for(project, card.id, session.id, "chat"), track_work=True)
    turn, message = admission_for(session.id, "chat")
    await store.admit_task_chat(request, turn, message, expected_count=0)
    [work] = await store.get_turn_board_work(turn)
    await store.start_board_work(*SCOPE, prerequisite.id, USER, "reopen")
    pending, _ = await admit(store, card, "pending", title="New title")
    revision = await store.get_board_card_revision(*SCOPE, card.id)
    links = await store.read_task_session_links(card_ids=(card.id,))
    feed = await store.list_session_feed_events(session.id, USER.id, after=0)

    receipt = await store.start_board_work(*SCOPE, card.id, AGENT, "redundant", source=source)
    assert receipt.reused and receipt.work == work and receipt.card == revision[0]
    assert await store.get_board_card_revision(*SCOPE, card.id) == revision
    assert await store.read_task_session_links(card_ids=(card.id,)) == links
    assert await store.list_session_feed_events(session.id, USER.id, after=0) == feed
    current_review = await store.get_tool_approval_request(pending.session_id, pending.id)
    assert current_review.status == "pending"
    with pytest.raises(BoardDependencyBlocked):
        await store.start_board_work(*SCOPE, card.id, USER, "new-manual")


async def test_agent_take_receipts_across_races_and_finish(work_store) -> None:
    store = work_store
    card = await card_for(store)
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    other_session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    peer = SqliteSessionStore(store.db_path) if isinstance(store, SqliteSessionStore) else store

    async def take(owner, key, chat=session):
        return await owner.start_board_work(
            *SCOPE, card.id, AGENT, key, source=TaskLinkSource(chat.id, key)
        )

    try:
        first, second = await asyncio.gather(take(store, "one"), take(peer, "two"))
        assert first.work == second.work
        assert sorted((first.reused, second.reused)) == [False, True]
        [link] = await store.read_task_session_links(card_ids=(card.id,))
        assert len(link.events) == 1
        with pytest.raises(BoardWorkRequestConflict):
            await take(peer, "one", other_session)
        parallel = await take(peer, "parallel", other_session)
        assert not parallel.reused and parallel.work != first.work
        manual = await store.start_board_work(*SCOPE, card.id, USER, "manual")
        assert not manual.reused and len(manual.card.active_workers) == 3

        worker = first.work.worker
        raced, finished = await asyncio.gather(
            take(peer, "race"),
            store.finish_board_work(*SCOPE, card.id, worker.id, AGENT, "finish", "Complete."),
        )
        assert finished.result.worker == worker
        assert (raced.work.worker == worker) == raced.reused
        if peer is not store:
            await peer.aclose()
            peer = SqliteSessionStore(store.db_path)
        assert await take(peer, "one") == first
        assert await take(peer, "two") == second
        assert await take(peer, "race") == raced
        subsequent = await take(peer, "subsequent")
        assert subsequent.work.worker != worker
        if raced.reused:
            assert not subsequent.reused
        else:
            assert subsequent.reused and subsequent.work.worker == raced.work.worker
    finally:
        if peer is not store:
            await peer.aclose()


async def test_take_returns_all_matching_workers_when_ambiguous(work_store) -> None:
    store = work_store
    started = await card_for(store)
    project = await store.get_project(PROJECT)
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    for count, key in enumerate(("first", "second")):
        request = replace(request_for(project, started.id, session.id, key), track_work=True)
        turn, message = admission_for(session.id, key)
        await store.admit_task_chat(request, turn, message, expected_count=count)
        await store.finish_turn(turn.id, status="finished")
    revision = await store.get_board_card_revision(*SCOPE, started.id)
    with pytest.raises(BoardTakeAssignmentConflict) as conflict:
        await store.start_board_work(
            *SCOPE, started.id, AGENT, "ambiguous", source=TaskLinkSource(session.id, "ambiguous")
        )
    assert conflict.value.reason == "ambiguous_assignment"
    assert conflict.value.candidates == revision[0].active_workers
    assert await store.get_board_card_revision(*SCOPE, started.id) == revision


async def test_sqlite_work_receipts_races_and_rollback(work_store, monkeypatch) -> None:
    store = work_store
    if not isinstance(store, SqliteSessionStore):
        pytest.skip("uses a second database connection and injected SQL failure")
    card = await card_for(store)
    stale = await admit(store, card, "stale", description="Proposed")
    started = await store.start_board_work(*SCOPE, card.id, USER, "take")
    assert (await store.list_board_edit_reviews(stale[0].session_id, 1, None)).items[0].outcome is (
        BoardEditOutcome.stale
    )
    revision = await store.get_board_card_revision(*SCOPE, card.id)
    events = await event_count(store)

    async def fail_event(*args):
        raise RuntimeError("injected event failure")

    worker = started.work.worker
    with monkeypatch.context() as patch:
        patch.setattr(store, "_record_board_event", fail_event)
        with pytest.raises(RuntimeError, match="injected"):
            await store.finish_board_work(*SCOPE, card.id, worker.id, USER, "one", "Complete.")
    assert await store.get_board_card_revision(*SCOPE, card.id) == revision
    assert not (await store.list_card_results(*SCOPE, card.id)).items
    assert await event_count(store) == events
    other = SqliteSessionStore(store.db_path)

    async def finish(owner, key):
        return await owner.finish_board_work(*SCOPE, card.id, worker.id, USER, key, "Complete.")

    race = await asyncio.gather(finish(store, "one"), finish(other, "two"), return_exceptions=True)
    assert sum(isinstance(outcome, BoardWorkerConflict) for outcome in race) == 1
    accepted = next(
        index for index, outcome in enumerate(race) if not isinstance(outcome, Exception)
    )
    assert await event_count(store) == events + 1
    await other.aclose()
    async with store._agent_transaction() as connection:
        await connection.execute(
            """UPDATE project_board_work_receipts
               SET receipt_json = json_remove(receipt_json, '$.reused')
               WHERE operation = 'take' AND request_id = 'take'"""
        )
    reopened = SqliteSessionStore(store.db_path)
    assert await finish(reopened, ("one", "two")[accepted]) == race[accepted]
    assert await reopened.start_board_work(*SCOPE, card.id, USER, "take") == started
    assert len((await reopened.list_card_results(*SCOPE, card.id)).items) == 1
    await reopened.aclose()


async def event_count(store: SqliteSessionStore) -> int:
    async with store._connect() as connection:
        row = await (
            await connection.execute("SELECT COUNT(*) FROM project_board_events")
        ).fetchone()
        return row[0]


async def test_literal_chat_snapshot_and_terminal_work_binding(work_store) -> None:
    store = work_store
    project = await store.get_project(PROJECT)
    card = await store.create_board_card(
        *SCOPE, creation_id="literal", title="/literal @Tester", description="Original brief"
    )
    first = await store.start_board_work(*SCOPE, card.id, USER, "first")
    first_result = await store.finish_board_work(
        *SCOPE, card.id, first.work.worker.id, USER, "finish-first", "Prior advice."
    )
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    request = replace(request_for(project, card.id, session.id, "chat"), track_work=True)
    turn, input_message = admission_for(session.id, "chat")
    admission = await store.admit_task_chat(request, turn, input_message, expected_count=0)
    assert admission.receipt.worker_id
    assert admission.message.content == (TextPart("/literal @Tester\n\nOriginal brief"),)
    assert (await store.get(session.id)).title == card.title
    assert (
        await store.admit_task_chat(request, turn, input_message, expected_count=0)
    ).receipt == (admission.receipt)
    rejected = replace(request, request_id="busy")
    other_turn, other_message = admission_for(session.id, "busy")
    with pytest.raises(SessionConflict):
        await store.admit_task_chat(rejected, other_turn, other_message, expected_count=1)
    [work] = await store.get_turn_board_work(turn)
    assert work.worker.origin is BoardWorkerOrigin.TAKE_INTO_CHAT
    draft = await admit(store, card, "later", title="Edited", description="Edited brief")
    assert (await approve(store, draft)).outcome == BoardEditOutcome.applied
    other = await store.start_board_work(*SCOPE, card.id, USER, "parallel")
    await store.finish_board_work(*SCOPE, card.id, other.work.worker.id, USER, "parallel", "Later.")
    assert await store.finish_turn(turn.id, status="finished")
    unrelated, message = admission_for(session.id, "unrelated")
    await store.admit_turn(unrelated, message, expected_count=1)
    await store.finish_turn(unrelated.id, status="failed")
    [remaining] = (await store.get_board_card(*SCOPE, card.id)).active_workers
    assert remaining.id == work.worker.id
    history = await store.list_board_work_results(session.id, work.worker.id)
    assert work.snapshot.title == card.title and work.snapshot.description == card.description
    assert history.items == (first_result.result,)
    assert not await store.get_turn_board_work(unrelated)
    current = await store.get_board_card(*SCOPE, card.id)
    doing = await store.rename_board_column(*SCOPE, current.column_id, "Underway")
    [assignment] = await store.list_board_assignments(*SCOPE, session.id, AGENT.id, None)
    assert (assignment.card_id, assignment.title, assignment.column) == (card.id, "Edited", doing)
    assert assignment.column.role == ColumnRole.IN_PROGRESS
    assert assignment.worker == work.worker
    assert assignment.worker.actor == USER
    assert [entry.membership_id for entry in assignment.worker.roster] == [
        session.agent_participant.id
    ]
    assert await store.list_board_assignments(*SCOPE, session.id, AGENT.id, "outsider") == ()
    with pytest.raises(ProjectNotFound):
        await store.list_board_assignments("other", PROJECT, session.id, AGENT.id, None)
    if isinstance(store, SqliteSessionStore):
        reopened = SqliteSessionStore(store.db_path)
        try:
            assert await reopened.list_board_assignments(*SCOPE, session.id, AGENT.id, None) == (
                assignment,
            )
        finally:
            await reopened.aclose()
    await store.set_board_enabled(*SCOPE, False)
    with pytest.raises(BoardUnavailable):
        await store.list_board_assignments(*SCOPE, session.id, AGENT.id, None)
    await store.set_board_enabled(*SCOPE, True)
    await store.update_session(
        session.id, project_id=None, update_project=True, workspace_id=WORKSPACE
    )
    with pytest.raises(TaskChatProjectMismatch):
        await store.list_board_assignments(*SCOPE, session.id, AGENT.id, None)


@pytest.mark.parametrize("outcome", ["failed", "cancelled"])
async def test_chat_termination_stays_bound_across_session_move(work_store, outcome) -> None:
    store = work_store
    project = await store.get_project(PROJECT)
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    card = await card_for(store)
    request = replace(request_for(project, card.id, session.id, "chat"), track_work=True)
    turn, message = admission_for(session.id, "chat")
    admission = await store.admit_task_chat(request, turn, message, expected_count=0)
    await store.finish_turn(turn.id, status=outcome)
    await store.update_session(
        session.id, project_id=None, update_project=True, workspace_id=WORKSPACE
    )
    assert not await store.finish_turn(turn.id, status=outcome)
    [result] = (await store.list_card_results(*SCOPE, card.id)).items
    assert result.outcome == outcome and result.worker.id == admission.receipt.worker_id
    assert result.worker.session_id == session.id and result.source is None
    current = await store.get_board_card(*SCOPE, card.id)
    assert current.is_stalled(ColumnRole.IN_PROGRESS) and not current.active_workers


async def scenario_card(store, kind=BoardTaskType.IDEAS, *, tracked=True):
    card = await store.create_board_card(
        *SCOPE,
        creation_id=f"scenario-{kind}",
        title=kind.title(),
        description="Original task",
        task_type=kind,
    )
    launch = BoardRunLaunch(
        f"run-{kind}",
        kind,
        card.description,
        (SessionAgentMemberConfig("agent", "One"), SessionAgentMemberConfig("agent", "Two")),
        holder_index=0 if kind == BoardTaskType.REVIEW else None,
        work_actor=USER if tracked else None,
    )
    admission = await store.create_board_run(*SCOPE, card.id, launch)
    return card, launch, admission


async def test_scenario_summary_and_failure_keep_document_identity_and_filtering(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "scenarios.db")
    await store.create_project(Project(PROJECT, WORKSPACE, "Project"))
    await store.set_board_enabled(*SCOPE, True)
    await store.create_agent(Agent("agent", "Agent"))
    card, launch, run = await scenario_card(store)
    assert run.worker_id is not None
    session = await store.get(run.session_id)
    revision = await store.get_board_card_revision(*SCOPE, card.id)
    with pytest.raises(BoardTakeAssignmentConflict) as conflict:
        await store.start_board_work(
            *SCOPE,
            card.id,
            AGENT,
            "controlled",
            source=TaskLinkSource(session.id, "controlled"),
            participant_id=session.agent_participants[1].id,
        )
    assert conflict.value.reason == "scenario_controlled"
    assert [worker.id for worker in conflict.value.candidates] == [run.worker_id]
    assert await store.get_board_card_revision(*SCOPE, card.id) == revision
    for before, after in (
        (ScenarioPhase.PROPOSAL, ScenarioPhase.GROUPING),
        (ScenarioPhase.GROUPING, ScenarioPhase.PUBLICATION),
    ):
        await store.update_board_run_progress(
            run.session_id,
            expected_phase=before,
            phase=after,
            completed_steps=0,
            total_steps=1,
            failure_count=1,
        )
    document = {
        "options": [
            {"id": "a", "text": "First idea", "rank": 1},
            {"id": "b", "text": "Other option", "rank": None},
        ],
        "failures": ["Scoring incomplete."],
        "unscored_option_ids": ["b"],
    }
    assert await store.publish_board_run_result(
        run.session_id, "document", NOW, json.dumps(document)
    )
    assert (await store.get_board_result(*SCOPE, "document"))["options"] == document["options"]
    failed = await store.create_board_run(
        *SCOPE, card.id, replace(launch, launch_id="failed", input_result_id="document")
    )
    assert failed.input_result_document
    assert await store.terminate_board_run(failed.session_id, ScenarioStatus.FAILED)
    assert not await store.terminate_board_run(failed.session_id, ScenarioStatus.CANCELLED)
    failure, published = (await store.list_card_results(*SCOPE, card.id)).items
    assert published.id == "document" and published.is_published_document
    assert (
        "Rank 1: First idea" in published.summary and "Unscored: Other option" in published.summary
    )
    assert failure.outcome is BoardWorkOutcome.FAILED and failure.document_json is None
    assert (await store.get(failed.session_id)).scenario.result_id is None
    assert [item["id"] for item in await store.list_board_results(*SCOPE)] == ["document"]
    assert {
        row.launch_id: row.result_id for row in await store.list_board_card_runs(*SCOPE, card.id)
    } == {
        launch.launch_id: "document",
        failed.launch_id: None,
    }
    assert (await store.get_board_card(*SCOPE, card.id)).is_stalled(ColumnRole.IN_PROGRESS)
    with pytest.raises(BoardResultNotFound):
        await store.create_board_run(
            *SCOPE,
            card.id,
            replace(launch, launch_id="invalid-reference", input_result_id=failure.id),
        )
    with pytest.raises(AgentNotFound):
        await store.create_board_run(
            *SCOPE,
            card.id,
            replace(
                launch,
                launch_id="invalid-agent",
                participants=(
                    launch.participants[0],
                    SessionAgentMemberConfig("missing", "Missing"),
                ),
            ),
        )
    assert not (await store.get_board_card(*SCOPE, card.id)).active_workers
    cancelled = await store.create_board_run(
        *SCOPE, card.id, replace(launch, launch_id="cancelled")
    )
    await store.terminate_board_run(cancelled.session_id, ScenarioStatus.CANCELLED)
    later = await store.create_board_run(
        *SCOPE, card.id, replace(launch, launch_id="later", input_result_id=published.id)
    )
    assert later.input_result_document == published.document_json
    assert (await store.get(later.session_id)).messages[0].content == (TextPart(card.description),)
    page = await store.list_board_work_results(later.session_id, later.worker_id)
    assert [item.outcome for item in page.items] == ["completed", "failed", "cancelled"]
    assert page.items[0].id == published.id and page.items[1].summary == failure.summary
    assert page.items[2].document_json is None
    preview = (await store.list_board_previews(*SCOPE, card_ids=(card.id,)))[card.id]
    history = (await store.list_card_results(*SCOPE, card.id)).items
    assert [item.id for item in preview.recent_results] == [item.id for item in history[:3]]
    assert [item.outcome for item in preview.recent_results] == [
        BoardWorkOutcome.CANCELLED,
        BoardWorkOutcome.FAILED,
        BoardWorkOutcome.COMPLETED,
    ]
    assert preview.recent_results[2].id == published.id
    assert all(item.summary_excerpt for item in preview.recent_results)
    assert preview.output_artifact_count == 0 and preview.recent_outputs == ()


async def test_v51_recovery_builds_only_confirmed_workers_and_retries_atomically(
    tmp_path, monkeypatch
):
    path = tmp_path / "v51.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 51)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple((version, sql) for version, sql in sqlite_store.MIGRATIONS if version <= 51),
        )
        old = SqliteSessionStore(path)
        await old.create_project(Project(PROJECT, WORKSPACE, "Project"))
        await old.set_board_enabled(*SCOPE, True)
        await old.create_agent(Agent("agent", "Agent"))
        stalled = await old.create_board_card(
            *SCOPE, creation_id="stalled", title="Historical taker"
        )
        stalled = await old.take_board_card(*SCOPE, stalled.id, USER)
        card, launch, prior = await scenario_card(old, tracked=False)
        for before, after in (
            (ScenarioPhase.PROPOSAL, ScenarioPhase.GROUPING),
            (ScenarioPhase.GROUPING, ScenarioPhase.PUBLICATION),
        ):
            await old.update_board_run_progress(
                prior.session_id,
                expected_phase=before,
                phase=after,
                completed_steps=0,
                total_steps=1,
                failure_count=0,
            )
        await old.publish_board_run_result(
            prior.session_id, "legacy-document", NOW, '{"options":[]}'
        )
        run = await old.create_board_run(
            *SCOPE,
            card.id,
            replace(launch, launch_id="live", input_result_id="legacy-document"),
        )
        assert run.input_result_document
        await old.aclose()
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
    backup = Path(f"{path}.bak-51")
    saved = await asyncio.to_thread(backup.read_bytes)
    with closing(sqlite3.connect(backup)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (51,)
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute(
            "SELECT title FROM sessions WHERE id = ?", (run.session_id,)
        ).fetchone() == (card.title,)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (51,)
    store = SqliteSessionStore(path)
    assert (await store.get_board_card(*SCOPE, stalled.id)) == stalled
    active = await store.get_board_card(*SCOPE, card.id)
    [worker] = active.active_workers
    assert worker.scenario_controlled and worker.session_id == run.session_id
    assert [member.name for member in worker.roster] == ["One", "Two"]
    replay = await store.create_board_run(
        *SCOPE, card.id, replace(launch, launch_id="live", input_result_id="legacy-document")
    )
    assert (
        replay.worker_id == worker.id and replay.input_result_document == run.input_result_document
    )
    await store.interrupt_ideas_runs()
    await store.aclose()
    reopened = SqliteSessionStore(path)
    await reopened.interrupt_ideas_runs()
    result, previous = (await reopened.list_card_results(*SCOPE, card.id)).items
    assert (
        previous.id == "legacy-document"
        and previous.summary is None
        and previous.is_published_document
    )
    assert result.worker == worker and "interrupted by service restart" in result.summary
    assert (await reopened.get_board_card(*SCOPE, card.id)).is_stalled(ColumnRole.IN_PROGRESS)
    assert await asyncio.to_thread(backup.read_bytes) == saved
    with closing(sqlite3.connect(path)) as connection, connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        newer = sqlite_store.SCHEMA_VERSION + 1
        connection.execute(f"PRAGMA user_version = {newer}")
    with pytest.raises(StorageError, match=f"schema version {newer} is newer"):
        await SqliteSessionStore(path).schema_version()


@pytest.mark.parametrize(
    "statuses, expected",
    [
        (("failed", "finished"), None),
        (("failed", "failed"), "failed"),
        (("cancelled", "failed"), "cancelled"),
        (("cancelled", "finished"), None),
        (("failed", "stop"), "cancelled"),
        (("finished", "stop"), "cancelled"),
    ],
)
async def test_group_worker_settles_at_the_group_boundary(work_store, statuses, expected) -> None:
    store = work_store
    project = await store.get_project(PROJECT)
    await store.create_agent(Agent("agent-group", "Agent"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig("agent-group", "First"),
            SessionAgentMemberConfig("agent-group", "Second"),
        ),
        project_id=PROJECT,
        workspace_id=WORKSPACE,
    )
    card = await card_for(store)
    initial, queued = (member.id for member in session.agent_participants)
    request = replace(request_for(project, card.id, session.id, "group"), track_work=True)
    one, message = admission_for(session.id, "initial")
    one = replace(one, participant_id=initial)
    two, _ = admission_for(session.id, "queued")
    two = replace(
        two, participant_id=queued, status="pending", input_message_id=one.input_message_id
    )
    admission = await store.admit_task_chat(
        request,
        one,
        message,
        expected_count=0,
        selected_recipients=(initial, queued),
        queued_turns=(two,),
    )
    [worker] = (await store.get_board_card(*SCOPE, card.id)).active_workers
    assert worker.id == admission.receipt.worker_id
    assert [member.membership_id for member in worker.roster] == [initial, queued]
    assert await store.handoff_group_turn(
        one.id, status=statuses[0], finished_at=NOW, next_started_at=NOW
    )
    assert not (await store.list_card_results(*SCOPE, card.id)).items
    if statuses[1] == "stop":
        assert await store.stop_group_message(
            session.id, message.id, two.id, partial_message=None, finished_at=NOW
        )
    else:
        assert (
            await store.handoff_group_turn(
                two.id, status=statuses[1], finished_at=NOW, next_started_at=NOW
            )
            is None
        )
    results = (await store.list_card_results(*SCOPE, card.id)).items
    current = await store.get_board_card(*SCOPE, card.id)
    if expected is None:
        assert results == () and current.active_workers == (worker,)
    else:
        [result] = results
        assert result.outcome == expected and result.worker == worker
        assert current.is_stalled(ColumnRole.IN_PROGRESS)


async def test_explicit_finish_wins_over_a_late_failure(work_store) -> None:
    store = work_store
    project = await store.get_project(PROJECT)
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    card = await card_for(store)
    request = replace(request_for(project, card.id, session.id, "race"), track_work=True)
    turn, message = admission_for(session.id, "race")
    admission = await store.admit_task_chat(request, turn, message, expected_count=0)
    receipt = await store.finish_board_work(
        *SCOPE, card.id, admission.receipt.worker_id, USER, "finished-first", "Task is ready."
    )
    await store.finish_turn(turn.id, status="failed")
    assert (await store.list_card_results(*SCOPE, card.id)).items == (receipt.result,)


async def test_waiting_for_input_keeps_the_worker_until_explicit_stop(work_store) -> None:
    from aodev_core.domain import AssistantMessage, ToolCall
    from test_user_input_storage import QUESTIONS, _request

    store = work_store
    project = await store.get_project(PROJECT)
    card = await card_for(store)
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    request = replace(request_for(project, card.id, session.id, "wait"), track_work=True)
    turn, message = admission_for(session.id, "wait")
    admission = await store.admit_task_chat(request, turn, message, expected_count=0)
    call = ToolCall("ask", "ask_user", QUESTIONS)
    await store.append(
        session.id,
        [AssistantMessage("question", (), tool_calls=(call,), turn_id=turn.id)],
        expected_count=1,
    )
    await store.publish_user_input(
        turn.id,
        session_id=session.id,
        request=_request(),
        call_id=call.id,
        actor=USER,
        history_position=2,
    )
    assert await store.get_user_input(turn.id) is not None
    assert (await store.get_board_card(*SCOPE, card.id)).active_workers[
        0
    ].id == admission.receipt.worker_id
    assert not (await store.list_card_results(*SCOPE, card.id)).items
    assert await store.cancel_user_input(turn.id, finished_at=NOW)
    assert not await store.cancel_user_input(turn.id, finished_at=NOW)
    [result] = (await store.list_card_results(*SCOPE, card.id)).items
    assert result.worker.id == admission.receipt.worker_id
    assert result.outcome == "cancelled"


async def test_manual_work_survives_deletion_of_a_finished_source_chat(work_store) -> None:
    store = work_store
    project = await store.get_project(PROJECT)
    session = await store.create(
        AgentConfig("agent", "Agent"), project_id=PROJECT, workspace_id=WORKSPACE
    )
    card = await card_for(store)
    request = replace(request_for(project, card.id, session.id, "deleted"), track_work=True)
    turn, message = admission_for(session.id, "deleted")
    chat = await store.admit_task_chat(request, turn, message, expected_count=0)
    await store.finish_turn(turn.id, status="finished")
    await store.delete(session.id)
    assert not (await store.list_card_results(*SCOPE, card.id)).items
    finished = await store.finish_board_work(
        *SCOPE, card.id, chat.receipt.worker_id, USER, "complete-deleted", "Done independently."
    )
    assert finished.result.worker.session_id == session.id and not finished.card.active_workers
    assert not await store.finish_turn(turn.id, status="failed")
