from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.domain import Agent, Author, Project, SessionAgentMemberConfig
from aodev_core.kanban import (
    BoardReviewCommentConflict,
    BoardRunConflict,
    BoardRunLaunch,
    BoardTaskType,
    BoardUnavailable,
)
from aodev_core.review import ReviewOutcome
from aodev_core.scenario_runs import ScenarioPhase, ScenarioStatus
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store


async def test_review_migration_preserves_disabled_board_and_published_ideas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed_legacy_ideas_result,
    use_legacy_board_result_reads,
) -> None:
    path = tmp_path / "sessions.db"
    scope = ("workspace", "project")
    old_version = sqlite_store.MCP_CALL_TIMEOUT_SCHEMA_VERSION
    with monkeypatch.context() as legacy:
        use_legacy_board_result_reads(legacy)
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", old_version)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= old_version),
        )
        old = SqliteSessionStore(path)
        await old.create_project(Project(scope[1], scope[0], "Project"))
        await old.set_board_enabled(*scope, True)
        agent = await old.create_agent(Agent("agent", "Agent"))
        card = await old.create_board_card(
            *scope,
            creation_id="ideas",
            title="Ideas",
            description="Original",
            task_type=BoardTaskType.IDEAS,
        )
        launch = BoardRunLaunch(
            "ideas-run",
            BoardTaskType.IDEAS,
            "Original",
            (SessionAgentMemberConfig(agent.id, "One"), SessionAgentMemberConfig(agent.id, "Two")),
        )
        admission = await old.create_board_run(*scope, card.id, launch)
        await seed_legacy_ideas_result(
            old, admission.session_id, "result", datetime.now(UTC).isoformat()
        )
        document = await old.get_board_result(*scope, "result")
        await old.delete(admission.session_id)
        await old.set_board_enabled(*scope, False)

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await SqliteSessionStore(path).schema_version() == sqlite_store.SCHEMA_VERSION
    with pytest.raises(BoardUnavailable):
        await upgraded.get_board(*scope)
    await upgraded.set_board_enabled(*scope, True)
    assert (await upgraded.get_board(*scope)).cards == (replace(card, result_count=1),)
    history = await upgraded.list_board_card_runs(*scope, card.id)
    assert history[0].available is False and history[0].result_id == "result"
    assert (await upgraded.create_board_run(*scope, card.id, launch)).replayed
    assert await upgraded.get_board_result(*scope, "result") == document

    with closing(sqlite3.connect(f"{path}.bak-{old_version}")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (old_version,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA foreign_key_check").fetchall() == []
        assert backup.execute("SELECT id FROM project_board_results").fetchone() == ("result",)
    async with upgraded._connect() as conn:
        assert await (await conn.execute("PRAGMA foreign_key_check")).fetchall() == []
        indexes = await (
            await conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
        ).fetchall()
        assert {
            "project_board_cards_column",
            "project_board_runs_card_created",
            "project_board_results_project_created",
            "project_board_review_session",
        } <= {row["name"] for row in indexes}
        assert await (await conn.execute("SELECT * FROM project_board_review")).fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            await conn.execute(
                "UPDATE project_board_runs SET scenario_phase = 'review' WHERE launch_id = ?",
                (launch.launch_id,),
            )


@pytest.fixture
async def review_run(tmp_path: Path, request: pytest.FixtureRequest):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    scope = ("workspace", "review-project")
    await store.create_project(Project(scope[1], scope[0], "Review"))
    await store.set_board_enabled(*scope, True)
    agent = await store.create_agent(Agent("agent", "Agent"))
    card = await store.create_board_card(
        *scope,
        creation_id="review-card",
        title="Review",
        task_type=BoardTaskType.REVIEW,
        description="  Original draft.\n",
    )
    launch = BoardRunLaunch(
        "review-launch",
        BoardTaskType.REVIEW,
        card.description,
        (SessionAgentMemberConfig(agent.id, "First"), SessionAgentMemberConfig(agent.id, "Second")),
        holder_index=0,
        max_rounds=2,
        work_actor=Author("human", "viewer") if getattr(request, "param", False) else None,
    )
    run = await store.create_board_run(*scope, card.id, launch)
    return store, scope, card, launch, run


async def settle(store: SqliteSessionStore, session_id: str, response: object):
    work = await store.get_board_review_turn(session_id)
    assert work is not None and work.progress.review is not None
    return await store.settle_board_review_turn(
        session_id, work.turn.id, work.progress.review.round, work.progress.phase, response
    )


async def test_review_admission_and_stale_turn_guards(review_run) -> None:
    store, scope, card, launch, run = review_run
    assert run.session is not None and run.session.scenario is not None
    holder, reviewer = run.session.agent_participants
    assert holder.agent_id == reviewer.agent_id and holder.id != reviewer.id
    assert run.session.scenario.review.holder.membership_id == holder.id
    assert run.session.messages[0].content[0].text == card.description
    assert run.turn is not None and run.turn.participant_id == reviewer.id
    assert (await store.get(run.session_id)).scenario == run.session.scenario
    assert (await store.create_board_run(*scope, card.id, launch)).replayed
    with pytest.raises(BoardRunConflict):
        await store.create_board_run(*scope, card.id, replace(launch, holder_index=1))
    other = await store.create_board_run(*scope, card.id, replace(launch, launch_id="other"))
    assert other.session_id != run.session_id
    assert other.session.scenario.review.holder.membership_id != holder.id
    assert (
        await store.settle_board_review_turn(
            run.session_id, run.turn_id, 2, ScenarioPhase.REVIEW, []
        )
        is None
    )
    reviewed = await settle(store, run.session_id, [{"classification": "blocking", "text": "Risk"}])
    [comment] = reviewed.review.threads
    assert comment.author.membership_id == reviewer.id
    revision = await store.get_board_review_turn(run.session_id)
    assert revision.turn.id != run.turn_id
    assert revision.turn.participant_id == holder.id
    assert revision.turn.input_message_id == run.turn.input_message_id
    assert (
        await store.settle_board_review_turn(
            run.session_id, run.turn_id, 1, ScenarioPhase.REVIEW, []
        )
        is None
    )
    decided = await settle(
        store,
        run.session_id,
        {
            "draft": "Updated",
            "replies": [{"comment_id": comment.id, "text": "Explained"}],
        },
    )
    assert decided.phase == ScenarioPhase.DECISION
    next_round = await settle(
        store, run.session_id, [{"comment_id": comment.id, "decision": "keep"}]
    )
    assert next_round.review.round == 2 and next_round.phase == ScenarioPhase.REVIEW
    assert next_round.review.draft == "Updated"
    assert next_round.review.threads[0].id == comment.id
    second_review = await store.get_board_review_turn(run.session_id)
    assert (
        await store.settle_board_review_turn(
            run.session_id, second_review.turn.id, 1, ScenarioPhase.REVIEW, []
        )
        is None
    )
    assert (await store.get(other.session_id)).scenario.review.draft == card.description
    assert (await store.get_board_card(*scope, card.id)).description == card.description

    defaulted = replace(launch, launch_id="default", max_rounds=None)
    default_run = await store.create_board_run(*scope, card.id, defaulted)
    retry = await store.create_board_run(*scope, card.id, replace(defaulted, max_rounds=3))
    assert retry.replayed and retry.session_id == default_run.session_id


@pytest.mark.parametrize("review_run", [False, True], indirect=True)
async def test_review_failure_leaves_no_partial_draft(review_run) -> None:
    store, scope, card, _, run = review_run
    review = await settle(store, run.session_id, [{"classification": "suggestion", "text": "Edit"}])
    assert review.phase == ScenarioPhase.REVISION
    failed = await settle(store, run.session_id, {"draft": "Would overwrite", "replies": []})
    assert failed.status == ScenarioStatus.FAILED
    assert failed.review.draft == card.description
    assert failed.review.failures
    assert await store.get_board_review_turn(run.session_id) is None
    assert not await store.publish_board_review_result(
        run.session_id, 1, "unpublished", datetime.now(UTC).isoformat()
    )
    assert await store.list_board_results(*scope) == []
    if run.worker_id is not None:
        [result] = (await store.list_card_results(*scope, card.id)).items
        assert result.outcome == "failed" and result.worker.id == run.worker_id
        assert "revision" in result.summary and result.document_json is None
        assert not (await store.get_board_card(*scope, card.id)).active_workers


@pytest.mark.parametrize("review_run", [True], indirect=True)
@pytest.mark.parametrize("competing", ["duplicate", "stop", "restart"])
async def test_review_close_retries_and_atomic_result_attachment(
    review_run, competing, board_event_count, check_publication_rollback
) -> None:
    store, scope, card, launch, run = review_run
    review = await settle(
        store,
        run.session_id,
        [
            {"classification": "blocking", "text": "First risk"},
            {"classification": "blocking", "text": "Second risk"},
        ],
    )
    accepted, unresolved = review.review.threads
    actor = Author("human", "viewer")
    closed = await store.close_board_review_comment(
        *scope, card.id, launch.launch_id, accepted.id, actor, "Viewer"
    )
    assert closed.decision.outcome == ReviewOutcome.ACCEPTED_RISK
    async with store._connect() as conn:
        before = await (await conn.execute("SELECT COUNT(*) FROM project_board_events")).fetchone()
    assert (
        await store.close_board_review_comment(
            *scope, card.id, launch.launch_id, accepted.id, actor, "Changed name"
        )
        == closed
    )
    async with store._connect() as conn:
        after = await (await conn.execute("SELECT COUNT(*) FROM project_board_events")).fetchone()
    assert before[0] == after[0]
    assert {
        thread.id for thread in (await store.get_board_review_turn(run.session_id)).assigned
    } == {accepted.id, unresolved.id}
    await settle(
        store,
        run.session_id,
        {
            "draft": "Published draft",
            "replies": [
                {"comment_id": accepted.id, "text": "Acknowledged"},
                {"comment_id": unresolved.id, "text": "Explained"},
            ],
        },
    )
    next_round = await settle(
        store, run.session_id, [{"comment_id": unresolved.id, "decision": "keep"}]
    )
    assert next_round.review.round == 2
    await settle(store, run.session_id, [])
    await settle(
        store,
        run.session_id,
        {
            "draft": "Published draft",
            "replies": [{"comment_id": unresolved.id, "text": "Still open"}],
        },
    )
    publication = await settle(
        store, run.session_id, [{"comment_id": unresolved.id, "decision": "keep"}]
    )
    assert publication.phase == ScenarioPhase.PUBLICATION
    when = datetime.now(UTC).isoformat()

    async def publish(result_id="result"):
        return await store.publish_board_review_result(run.session_id, 2, result_id, when)

    if competing == "restart":
        await check_publication_rollback(store, scope, card.id, run.session_id, publish)
        return

    events = await board_event_count(store, scope[1])
    other = (
        store.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED)
        if competing == "stop"
        else publish("duplicate")
    )
    first, second = await asyncio.gather(publish(), other)
    assert first != second
    assert not await publish("late")
    assert not await store.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED)
    assert await board_event_count(store, scope[1]) == events + 1
    assert await store.active_turn_for_session(run.session_id) is None
    scenario = (await store.get(run.session_id)).scenario
    [card_result] = (await store.list_card_results(*scope, card.id)).items
    assert card_result.worker.id == run.worker_id
    assert not (await store.get_board_card(*scope, card.id)).active_workers
    if competing == "stop" and second:
        assert card_result.outcome == "cancelled" and card_result.document_json is None
        assert scenario.status is ScenarioStatus.CANCELLED and scenario.result_id is None
        assert await store.list_board_results(*scope) == []
        return
    assert scenario.status is ScenarioStatus.COMPLETED
    [summary] = await store.list_board_results(*scope)
    assert summary["kind"] == "review"
    result_id = summary["id"]
    assert result_id == scenario.result_id == card_result.id
    assert "Open blocker: Second risk" in card_result.summary
    assert "Accepted risk: First risk" in card_result.summary
    result = await store.get_board_result(*scope, result_id)
    assert result["review"]["accepted_risk_ids"] == [accepted.id]
    assert result["review"]["open_disagreement_ids"] == [unresolved.id]
    with pytest.raises(BoardReviewCommentConflict):
        await store.close_board_review_comment(
            *scope, card.id, launch.launch_id, unresolved.id, actor, "Viewer"
        )
    await store.delete(run.session_id)
    assert await store.get_board_result(*scope, result_id) == result
    [history] = await store.list_board_card_runs(*scope, card.id)
    assert history.available is False and history.result_id == result_id
    attached = await store.create_board_run(
        *scope, card.id, replace(launch, launch_id="attached", input_result_id=result_id)
    )
    assert json.loads(attached.input_result_document) == result
    assert attached.session.scenario.review.draft == card.description
    paths = ("project_board_review", "project_board_review_decisions", "project_board_results")
    await store.terminate_board_run(attached.session_id, ScenarioStatus.CANCELLED)
    await store.delete(attached.session_id)
    await store.delete_project(*scope)
    async with store._connect() as conn:
        for table in paths:
            assert await (await conn.execute(f"SELECT * FROM {table}")).fetchall() == []


async def test_review_author_closure_and_stop_races(review_run) -> None:
    store, scope, card, launch, run = review_run
    review = await settle(store, run.session_id, [{"classification": "blocking", "text": "Risk"}])
    [comment] = review.review.threads
    await settle(
        store,
        run.session_id,
        {
            "draft": "Updated",
            "replies": [{"comment_id": comment.id, "text": "Resolved"}],
        },
    )
    actor = Author("human", "viewer")

    async def close():
        return await store.close_board_review_comment(
            *scope, card.id, launch.launch_id, comment.id, actor, "Viewer"
        )

    async def author():
        return await settle(
            store, run.session_id, [{"comment_id": comment.id, "decision": "close"}]
        )

    human, completed = await asyncio.gather(close(), author(), return_exceptions=True)
    assert not isinstance(completed, BaseException)
    decision = (await store.get(run.session_id)).scenario.review.threads[0].decision
    if isinstance(human, BoardReviewCommentConflict):
        assert decision.outcome == ReviewOutcome.RESOLVED
        assert decision.actor_id == comment.author.membership_id
    else:
        assert not isinstance(human, BaseException)
        assert human.decision == decision
        assert decision.outcome == ReviewOutcome.ACCEPTED_RISK
        assert decision.actor_id == actor.id
    async with store._connect() as conn:
        [row] = await (
            await conn.execute("SELECT outcome FROM project_board_review_decisions")
        ).fetchall()
        assert row["outcome"] == decision.outcome

    published, stopped = await asyncio.gather(
        store.publish_board_review_result(
            run.session_id, 1, "result", datetime.now(UTC).isoformat()
        ),
        store.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED),
    )
    assert published != stopped


async def test_review_stop_rejects_late_revision(review_run) -> None:
    store, scope, _, _, run = review_run
    await settle(store, run.session_id, [{"classification": "blocking", "text": "Risk"}])
    active = await store.get_board_review_turn(run.session_id)
    assert await store.terminate_board_run(run.session_id, ScenarioStatus.CANCELLED)
    assert (
        await store.settle_board_review_turn(
            run.session_id,
            active.turn.id,
            1,
            ScenarioPhase.REVISION,
            {"draft": "Late", "replies": [{"comment_id": active.assigned[0].id, "text": "Late"}]},
        )
        is None
    )
    assert (await store.get(run.session_id)).scenario.status == ScenarioStatus.CANCELLED
    assert await store.list_board_results(*scope) == []
