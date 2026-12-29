from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.debate import DebateContinuation
from aodev_core.domain import Agent, Author, Project, SessionAgentMemberConfig
from aodev_core.errors import StorageError
from aodev_core.kanban import (
    BoardDebateConflict,
    BoardDebateNotFound,
    BoardRunConflict,
    BoardRunLaunch,
    BoardTaskType,
    BoardUnavailable,
)
from aodev_core.scenario_runs import ScenarioPhase, ScenarioStatus, ScenarioValidationError
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

SCOPE = ("workspace", "debate-project")
ROSTER = (SessionAgentMemberConfig("agent", "One"), SessionAgentMemberConfig("agent", "Two"))


async def setup_board(store: SqliteSessionStore) -> None:
    await store.create_project(Project(SCOPE[1], SCOPE[0], "Project"))
    await store.set_board_enabled(*SCOPE, True)
    await store.create_agent(Agent("agent", "Agent"))


async def launch_run(store: SqliteSessionStore, task_type: BoardTaskType, **settings):
    card = await store.create_board_card(
        *SCOPE,
        creation_id=task_type.value,
        title=task_type.title(),
        description="Launch brief",
        task_type=task_type,
    )
    launch = BoardRunLaunch(f"{task_type}-launch", task_type, card.description, ROSTER, **settings)
    return card, launch, await store.create_board_run(*SCOPE, card.id, launch)


async def test_debate_migration_preserves_legacy_runs_and_retries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed_legacy_ideas_result,
    use_legacy_board_result_reads,
) -> None:
    path = tmp_path / "sessions.db"
    legacy_version = sqlite_store.REVIEW_SCHEMA_VERSION
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        use_legacy_board_result_reads(legacy)
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", legacy_version)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in migrations if m[0] <= legacy_version)
        )
        old = SqliteSessionStore(path)
        await setup_board(old)
        ideas, ideas_launch, ideas_run = await launch_run(old, BoardTaskType.IDEAS)
        await seed_legacy_ideas_result(
            old, ideas_run.session_id, "ideas-result", "2026-12-29T12:00:00Z"
        )
        document = await old.get_board_result(*SCOPE, "ideas-result")
        await old.delete(ideas_run.session_id)

        review, review_launch, review_run = await launch_run(
            old, BoardTaskType.REVIEW, holder_index=0, input_result_id="ideas-result"
        )
        work = await old.get_board_review_turn(review_run.session_id)
        assert work is not None
        reviewed = await old.settle_board_review_turn(
            review_run.session_id,
            work.turn.id,
            1,
            ScenarioPhase.REVIEW,
            [{"classification": "blocking", "text": "Risk"}],
        )
        assert reviewed is not None and reviewed.review is not None
        [thread] = reviewed.review.threads
        closed = await old.close_board_review_comment(
            *SCOPE,
            review.id,
            review_launch.launch_id,
            thread.id,
            Author("human", "viewer"),
            "Viewer",
        )
        await old.set_board_enabled(*SCOPE, False)

    version, sql = migrations[-1]
    with monkeypatch.context() as broken:
        broken.setattr(
            sqlite_store, "MIGRATIONS", (*migrations[:-1], (version, sql + "INVALID SQL;"))
        )
        with pytest.raises(sqlite3.OperationalError):
            await SqliteSessionStore(path).schema_version()
    backup_path = Path(f"{path}.bak-{legacy_version}")
    backup_before = await asyncio.to_thread(backup_path.read_bytes)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (legacy_version,)

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await SqliteSessionStore(path).schema_version() == sqlite_store.SCHEMA_VERSION
    assert await asyncio.to_thread(backup_path.read_bytes) == backup_before
    with closing(sqlite3.connect(backup_path)) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (legacy_version,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(BoardUnavailable):
        await store.get_board(*SCOPE)
    await store.set_board_enabled(*SCOPE, True)
    [history] = await store.list_board_card_runs(*SCOPE, ideas.id)
    assert not history.available and history.result_id == "ideas-result"
    assert await store.get_board_result(*SCOPE, "ideas-result") == document
    assert (await store.create_board_run(*SCOPE, ideas.id, ideas_launch)).replayed
    replay = await store.create_board_run(*SCOPE, review.id, review_launch)
    assert replay.replayed and replay.input_result_id == "ideas-result"
    assert replay.input_result_document is not None
    restored = await store.get(review_run.session_id)
    assert restored.scenario.review.threads == (closed,)
    assert await store.list_board_card_runs(*SCOPE, review.id)
    debate = await store.create_board_card(
        *SCOPE, creation_id="debate", title="Debate", task_type=BoardTaskType.DEBATE
    )
    assert (await store.get_board_card(*SCOPE, debate.id)).task_type is BoardTaskType.DEBATE
    async with store._connect() as conn:
        assert await (await conn.execute("PRAGMA foreign_key_check")).fetchall() == []
        assert await (await conn.execute("SELECT * FROM project_board_debate")).fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute(
                "UPDATE project_board_runs SET scenario_phase = 'waiting' WHERE launch_id = ?",
                (review_launch.launch_id,),
            )
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute("UPDATE project_board_cards SET task_type = 'unsupported'")


async def test_debate_schema_refuses_newer_database(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(f"PRAGMA user_version = {sqlite_store.SCHEMA_VERSION + 1}")
    with pytest.raises(StorageError, match="newer"):
        await SqliteSessionStore(path).schema_version()


VIEWER = Author("human", "viewer")


@pytest.fixture
async def debate_store(tmp_path: Path) -> SqliteSessionStore:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await setup_board(store)
    return store


async def settle(
    store: SqliteSessionStore, session_id: str, phase: ScenarioPhase, response: object
):
    work = await store.get_board_debate_turn(session_id)
    assert work is not None and work.progress.debate is not None and work.progress.phase == phase
    return await store.settle_board_debate_turn(
        session_id, work.turn.id, work.progress.debate.round, phase, response
    )


async def first_round(store: SqliteSessionStore, session_id: str) -> None:
    await settle(store, session_id, ScenarioPhase.SEED, ["One seed"])
    await settle(store, session_id, ScenarioPhase.SEED, ["Two seed"])
    objection = {"idea_id": "idea-2", "argument": "Cost", "criterion": "Quote"}
    await settle(
        store, session_id, ScenarioPhase.CRITIQUE, {"objections": [objection], "answers": []}
    )
    await settle(store, session_id, ScenarioPhase.CRITIQUE, {"objections": [], "answers": []})
    await settle(
        store,
        session_id,
        ScenarioPhase.REPLY,
        {
            "replies": [{"objection_id": "objection-1", "reason": "Quote requested"}],
            "revisions": [],
            "withdrawals": [],
        },
    )
    await settle(
        store,
        session_id,
        ScenarioPhase.VERDICT,
        [{"objection_id": "objection-1", "outcome": "disputed", "reason": "No quote yet"}],
    )
    await settle(store, session_id, ScenarioPhase.NEW_IDEAS, [])


async def board_event_count(store: SqliteSessionStore) -> int:
    async with store._connect() as conn:
        row = await (await conn.execute("SELECT COUNT(*) FROM project_board_events")).fetchone()
        return row[0]


async def test_debate_seed_snapshots_replay_and_stale_turns(debate_store) -> None:
    store = debate_store
    card, launch, run = await launch_run(store, BoardTaskType.DEBATE)
    original = await store.get_board_debate_turn(run.session_id)
    assert original.turn.id == run.turn_id
    first, second = run.session.agent_participants
    assert first.agent_id == second.agent_id and first.id != second.id
    assert original.assignment.member.membership_id == first.id
    assert original.progress == run.session.scenario
    assert run.session.messages[0].content[0].text == card.description
    replay = await store.create_board_run(*SCOPE, card.id, replace(launch, max_rounds=3))
    assert replay.replayed and replay.turn_id == original.turn.id
    for modified in (
        replace(launch, max_rounds=4),
        replace(launch, participants=ROSTER[::-1]),
        replace(launch, input_result_id="other"),
    ):
        with pytest.raises(BoardRunConflict):
            await store.create_board_run(*SCOPE, card.id, modified)
    assert (
        await store.settle_board_debate_turn(
            run.session_id, original.turn.id, 1, ScenarioPhase.CRITIQUE, ["wrong phase"]
        )
        is None
    )
    assert (
        await store.settle_board_debate_turn(
            run.session_id, original.turn.id, 2, ScenarioPhase.SEED, ["wrong round"]
        )
        is None
    )
    assert await settle(store, run.session_id, ScenarioPhase.SEED, ["same"])
    restored = SqliteSessionStore(store.db_path)
    next_turn = await restored.get_board_debate_turn(run.session_id)
    assert next_turn.turn.id != original.turn.id
    assert next_turn.turn.input_message_id == original.turn.input_message_id
    assert next_turn.assignment.member.membership_id == second.id
    assert not next_turn.progress.debate.ideas
    assert (
        await restored.settle_board_debate_turn(
            run.session_id, original.turn.id, 1, ScenarioPhase.SEED, ["late"]
        )
        is None
    )
    critique = await settle(restored, run.session_id, ScenarioPhase.SEED, ["same"])
    assert critique.phase == ScenarioPhase.CRITIQUE
    assert [idea.author.membership_id for idea in critique.debate.ideas] == [first.id, second.id]
    assert (await restored.get(run.session_id)).scenario == critique


async def test_debate_concurrent_continuation_persists_once(debate_store) -> None:
    store = debate_store
    card, launch, run = await launch_run(store, BoardTaskType.DEBATE)
    await first_round(store, run.session_id)
    waiting = await settle(store, run.session_id, ScenarioPhase.NEW_IDEAS, [])
    assert waiting.phase == ScenarioPhase.WAITING and waiting.completed_steps == waiting.total_steps
    other = SqliteSessionStore(store.db_path)
    assert (await other.get(run.session_id)).scenario == waiting
    assert await other.get_board_debate_turn(run.session_id) is None
    before = await board_event_count(store)
    scope = (*SCOPE, card.id, launch.launch_id)
    request = DebateContinuation(1, (("idea-2", "Budget"),), ("Reuse parts",), ("How much?",))
    with pytest.raises(PermissionError):
        await store.continue_board_debate(*scope, request, Author("agent", "agent"), "Agent")
    with pytest.raises(ScenarioValidationError):
        await store.continue_board_debate(
            *scope, DebateContinuation(1, (("missing", "Invalid"),)), VIEWER, "Viewer"
        )
    assert (await store.get(run.session_id)).scenario == waiting
    assert await board_event_count(store) == before

    first, second = await asyncio.gather(
        store.continue_board_debate(*scope, request, VIEWER, "Viewer"),
        other.continue_board_debate(*scope, request, VIEWER, "Viewer"),
    )
    assert first.replayed != second.replayed and first.progress == second.progress
    assert await board_event_count(store) == before + 1
    with pytest.raises(BoardDebateConflict):
        await store.continue_board_debate(*scope, DebateContinuation(1), VIEWER, "Viewer")
    with pytest.raises(BoardDebateConflict):
        await store.continue_board_debate(*scope, request, Author("human", "other"), "Other")
    assert first.progress.debate.round == 2
    [user_input] = first.progress.debate.user_input
    [question] = user_input.questions
    assert user_input.constraints == ("Reuse parts",)
    withdrawal = first.progress.debate.ideas[1].withdrawal
    assert withdrawal.actor_kind == "user" and withdrawal.actor_id == VIEWER.id
    assert first.progress.debate.objections[0].status == "archived"

    work = await store.get_board_debate_turn(run.session_id)
    assert work.assignment.idea_ids == () and work.assignment.question_ids == (question.id,)
    for _ in range(2):
        progress = await settle(
            store,
            run.session_id,
            ScenarioPhase.CRITIQUE,
            {"objections": [], "answers": [{"question_id": question.id, "text": "Ten"}]},
        )
    assert progress.phase == ScenarioPhase.NEW_IDEAS
    assert [
        answer.author.name for answer in progress.debate.user_input[0].questions[0].answers
    ] == ["One", "Two"]
    await store.set_board_enabled(*SCOPE, False)
    with pytest.raises(BoardDebateNotFound):
        await other.continue_board_debate(*scope, request, VIEWER, "Viewer")


@pytest.mark.parametrize("restart", [False, True])
async def test_debate_pause_cancellation_and_restart_reject_late_continue(
    debate_store, restart
) -> None:
    store = debate_store
    card, launch, run = await launch_run(store, BoardTaskType.DEBATE)
    await first_round(store, run.session_id)
    wait = await settle(store, run.session_id, ScenarioPhase.NEW_IDEAS, [])
    assert wait.phase == ScenarioPhase.WAITING
    reopened = SqliteSessionStore(store.db_path)
    if restart:
        await reopened.interrupt_ideas_runs()
    else:
        assert await reopened.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED)
    with pytest.raises(BoardDebateConflict):
        await reopened.continue_board_debate(
            *SCOPE, card.id, launch.launch_id, DebateContinuation(1), VIEWER, "Viewer"
        )
    assert await reopened.get_board_debate_turn(run.session_id) is None
    assert await reopened.list_board_results(*SCOPE) == []


@pytest.mark.parametrize("competing", ["duplicate", "stop", "restart"])
async def test_debate_publication_is_single_and_atomic(
    debate_store, competing, board_event_count, check_publication_rollback
) -> None:
    store = debate_store
    card, launch, run = await launch_run(
        store, BoardTaskType.DEBATE, max_rounds=1, work_actor=VIEWER
    )
    await first_round(store, run.session_id)
    assert not (await store.list_card_results(*SCOPE, card.id)).items
    assert (await store.get_board_card(*SCOPE, card.id)).active_workers[0].id == run.worker_id
    final = await store.get_board_debate_turn(run.session_id)
    other = SqliteSessionStore(store.db_path)
    args = (run.session_id, final.turn.id, 1, ScenarioPhase.NEW_IDEAS, ["Last idea"])

    async def publish():
        return await store.settle_board_debate_turn(*args)

    if competing == "restart":
        await check_publication_rollback(store, SCOPE, card.id, run.session_id, publish)
        return

    events = await board_event_count(store, SCOPE[1])
    race = (
        other.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED)
        if competing == "stop"
        else other.settle_board_debate_turn(*args)
    )
    results = await asyncio.gather(publish(), race)
    assert await publish() is None
    assert not await store.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED)
    assert await board_event_count(store, SCOPE[1]) == events + 1
    assert await store.active_turn_for_session(run.session_id) is None
    successful = [result for result in results if result]
    assert len(successful) == 1
    [entry] = await store.list_board_card_runs(*SCOPE, card.id)
    summaries = await store.list_board_results(*SCOPE)
    [card_result] = (await store.list_card_results(*SCOPE, card.id)).items
    assert card_result.worker.id == run.worker_id
    assert not (await store.get_board_card(*SCOPE, card.id)).active_workers
    if successful == [True]:
        assert card_result.outcome == "cancelled" and card_result.document_json is None
        assert entry.scenario_status == ScenarioStatus.CANCELLED
        assert entry.result_id is None and summaries == []
    else:
        [summary] = summaries
        assert card_result.id == summary["id"]
        assert "unexamined" in card_result.summary and "Last idea" in card_result.summary
        assert "Outstanding disputes:" in card_result.summary
        assert (
            entry.result_id == summary["id"] and entry.scenario_status == ScenarioStatus.COMPLETED
        )
        document = await store.get_board_result(*SCOPE, summary["id"])
        assert document["kind"] == "debate" and document["debate"]["stop_reason"] == "round_limit"
        assert [idea["text"] for idea in document["debate"]["survivors"] if idea["unexamined"]] == [
            "Last idea"
        ]
        assert await store.settle_board_debate_turn(*args) is None
        await store.delete(run.session_id)
        [deleted] = await store.list_board_card_runs(*SCOPE, card.id)
        assert not deleted.available and deleted.result_id == summary["id"]
        assert await store.get_board_result(*SCOPE, summary["id"]) == document
        assert (await store.create_board_run(*SCOPE, card.id, launch)).replayed


async def test_debate_inline_failure_settles_history_worker(debate_store) -> None:
    store = debate_store
    card, _, run = await launch_run(store, BoardTaskType.DEBATE, work_actor=VIEWER)
    await settle(store, run.session_id, ScenarioPhase.SEED, ["One seed"])
    await settle(store, run.session_id, ScenarioPhase.SEED, ["Two seed"])
    ongoing = await settle(store, run.session_id, ScenarioPhase.CRITIQUE, None)
    assert ongoing.status == ScenarioStatus.RUNNING
    assert not (await store.list_card_results(*SCOPE, card.id)).items
    outcome = await settle(store, run.session_id, ScenarioPhase.CRITIQUE, None)
    assert outcome.status == ScenarioStatus.FAILED
    [result] = (await store.list_card_results(*SCOPE, card.id)).items
    assert result.worker.id == run.worker_id
    assert result.outcome == "failed" and "critique" in result.summary
    assert not await store.list_board_results(*SCOPE)
    assert not (await store.get_board_card(*SCOPE, card.id)).active_workers
    assert not await store.terminate_board_run(run.session_id, ScenarioStatus.FAILED)
