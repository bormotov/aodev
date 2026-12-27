from dataclasses import replace

import pytest
from aodev_core.debate import (
    DebateIdeaStatus,
    DebateObjectionStatus,
    DebateProgress,
    DebateStopReason,
    build_debate_result,
    debate_assignments,
    debate_stop_reason,
    settle_debate_batch,
)
from aodev_core.domain import SessionAgentMemberConfig
from aodev_core.kanban import BoardRunLaunch, BoardTaskType
from aodev_core.review import ReviewMember
from aodev_core.scenario_runs import (
    ScenarioPhase,
    ScenarioProgress,
    ScenarioStatus,
    ScenarioValidationError,
)

ROSTER = (
    SessionAgentMemberConfig("same-agent", "One"),
    SessionAgentMemberConfig("same-agent", "Two"),
)


def test_debate_launch_defaults_and_replay_inputs() -> None:
    implicit = BoardRunLaunch("launch", BoardTaskType.DEBATE, "Brief", ROSTER)
    assert implicit.max_rounds == 3
    assert implicit == replace(implicit, max_rounds=3)
    assert implicit != replace(implicit, max_rounds=4)
    assert implicit != replace(implicit, input_result_id="reference")
    assert implicit != replace(implicit, participants=ROSTER[::-1])
    assert implicit.participants == ROSTER
    for limit in (1, 10):
        assert replace(implicit, max_rounds=limit).max_rounds == limit
    for limit in (0, 11, True, 2.5, "3"):
        with pytest.raises(ValueError, match="round limit"):
            replace(implicit, max_rounds=limit)


def test_debate_launch_rejects_incompatible_options() -> None:
    launch = BoardRunLaunch("launch", BoardTaskType.DEBATE, "Brief", ROSTER)
    for roster in ((), ROSTER[:1], ROSTER * 3):
        with pytest.raises(ValueError, match="two to four"):
            replace(launch, participants=roster)
    with pytest.raises(ValueError, match="distinct"):
        replace(launch, participants=(ROSTER[0], replace(ROSTER[1], display_name="ONE")))
    with pytest.raises(ValueError, match="holder"):
        replace(launch, holder_index=0)
    with pytest.raises(ValueError, match="proposal limit"):
        replace(launch, max_proposals=3)
    with pytest.raises(ValueError, match="result identifier"):
        replace(launch, input_result_id=" ")
    with pytest.raises(ValueError, match="round limit"):
        replace(launch, task_type=BoardTaskType.IDEAS)


def test_waiting_debate_preserves_running_status_and_progress() -> None:
    progress = ScenarioProgress(
        "message",
        ScenarioPhase.WAITING,
        2,
        2,
        0,
        ScenarioStatus.RUNNING,
        debate=DebateProgress(1, 3),
    )
    assert progress.debate is not None and progress.debate.round == 1
    assert progress.review is None
    with pytest.raises(ValueError, match="inconsistent"):
        DebateProgress(2, 1)


MEMBERS = (
    ReviewMember("one", "same-agent", "One"),
    ReviewMember("two", "same-agent", "Two"),
    ReviewMember("three", "third-agent", "Three"),
)


def settle(progress, phase, **responses):
    return settle_debate_batch(progress, phase, MEMBERS, responses)


def seeds(max_rounds=3):
    return settle(
        DebateProgress(1, max_rounds), ScenarioPhase.SEED, one=[" Same "], two=["Same"], three=[]
    ).progress


def critique(*objections):
    return {"objections": list(objections), "answers": []}


def test_independent_duplicate_seeds_and_new_idea_deduplication() -> None:
    progress = seeds(1)
    first, second = progress.ideas
    assert first.id != second.id and first.author != second.author
    assert (first.original_text, second.original_text) == (" Same ", "Same")
    progress = settle(
        progress, ScenarioPhase.CRITIQUE, one=critique(), two=critique(), three=critique()
    ).progress
    additions = settle(
        progress, ScenarioPhase.NEW_IDEAS, one=["Same", "New"], two=[" New ", "new"], three=[]
    ).progress
    result = build_debate_result(additions)
    assert result.stop_reason == DebateStopReason.ROUND_LIMIT
    assert [idea.text for idea in result.survivors] == [" Same ", "Same", "New", "new"]
    assert [idea.unexamined for idea in result.survivors] == [False, False, True, True]
    empty = settle(DebateProgress(1, 3), ScenarioPhase.SEED, one=[], two=[], three=[])
    assert empty.failed and not empty.progress.ideas
    assert empty.progress.failures == ("No initial ideas were accepted.",)


def test_invalid_critique_is_atomic_and_same_agent_memberships_can_critique() -> None:
    progress = seeds()
    objection = {"idea_id": "idea-1", "argument": "Cost", "criterion": "Quote"}
    outcome = settle(
        progress,
        ScenarioPhase.CRITIQUE,
        one=critique(objection),  # Own card.
        two=critique(objection),
        three=critique(objection, {"idea_id": "idea-2", "argument": "No criterion"}),
    )
    assert not outcome.failed
    [accepted] = outcome.progress.objections
    assert accepted.critic == MEMBERS[1] and len(outcome.progress.failures) == 2
    assert all("No criterion" not in failure for failure in outcome.progress.failures)
    assert settle(progress, ScenarioPhase.CRITIQUE).failed
    with pytest.raises(ScenarioValidationError, match="unscheduled"):
        settle(progress, ScenarioPhase.CRITIQUE, intruder=critique(objection))


def test_revision_failed_verdict_and_later_resolution() -> None:
    progress = seeds(2)
    objection = {"idea_id": "idea-1", "argument": "Cost", "criterion": "Quote"}
    progress = settle(
        progress,
        ScenarioPhase.CRITIQUE,
        one=critique(),
        two=critique(objection),
        three=critique(objection),
    ).progress
    reply = {
        "replies": [
            {"objection_id": item.id, "reason": "Quote received", "argument": "In budget"}
            for item in progress.objections
        ],
        "revisions": [{"idea_id": "idea-1", "text": "Revised"}],
        "withdrawals": [],
    }
    progress = settle(progress, ScenarioPhase.REPLY, one=reply).progress
    verdict = {"objection_id": "objection-1", "outcome": "resolved", "reason": "Satisfied"}
    partial = settle(progress, ScenarioPhase.VERDICT, two=[verdict], three=[verdict])
    assert not partial.failed and len(partial.progress.failures) == 1
    revised = partial.progress.ideas[0]
    assert revised.status == DebateIdeaStatus.DISPUTED and revised.text == "Revised"
    first, second = partial.progress.objections
    assert first.status == DebateObjectionStatus.RESOLVED and len(second.exchanges) == 1
    assert second.status == DebateObjectionStatus.OUTSTANDING
    assert debate_stop_reason(partial.progress) is None

    next_round = replace(partial.progress, round=2)
    reply = {
        "replies": [
            {"objection_id": second.id, "reason": "Quote received", "argument": "In budget"}
        ],
        "revisions": [],
        "withdrawals": [],
    }
    next_round = settle(next_round, ScenarioPhase.REPLY, one=reply).progress
    finished = settle(
        next_round, ScenarioPhase.VERDICT, three=[{**verdict, "objection_id": second.id}]
    ).progress
    [first_idea, _] = build_debate_result(finished).survivors
    assert first_idea.status == DebateIdeaStatus.REVISED and first_idea.original_text == " Same "
    assert first_idea.revisions[0].author == MEMBERS[0]
    assert build_debate_result(finished).disputes == ()


def test_withdrawals_archive_threads_and_leave_empty_survivors() -> None:
    progress = settle(
        seeds(),
        ScenarioPhase.CRITIQUE,
        one=critique({"idea_id": "idea-2", "argument": "Cost", "criterion": "Quote"}),
        two=critique({"idea_id": "idea-1", "argument": "Risk", "criterion": "Mitigation"}),
        three=critique(),
    ).progress

    def withdrawal(idea_id):
        return {
            "replies": [],
            "revisions": [],
            "withdrawals": [{"idea_id": idea_id, "reason": "Budget"}],
        }

    progress = settle(
        progress, ScenarioPhase.REPLY, one=withdrawal("idea-1"), two=withdrawal("idea-2")
    ).progress
    assert debate_assignments(progress, ScenarioPhase.VERDICT, MEMBERS) == ()
    assert debate_assignments(progress, ScenarioPhase.CRITIQUE, MEMBERS) == ()
    assert len(debate_assignments(progress, ScenarioPhase.NEW_IDEAS, MEMBERS)) == 3
    assert all(item.status == DebateObjectionStatus.ARCHIVED for item in progress.objections)
    result = build_debate_result(replace(progress, round=2))
    assert result.stop_reason == DebateStopReason.NO_NEW_ARGUMENTS_OR_IDEAS
    assert result.survivors == result.disputes == ()
    assert [idea.withdrawal.actor_id for idea in result.withdrawals] == ["one", "two"]


def test_repeated_reasoning_and_revision_alone_do_not_count_as_progress() -> None:
    progress = settle(
        seeds(),
        ScenarioPhase.CRITIQUE,
        one=critique(),
        two=critique({"idea_id": "idea-1", "argument": "Cost", "criterion": "Budget"}),
        three=critique(),
    ).progress
    progress = replace(progress, round=2)
    reply = {
        "replies": [{"objection_id": "objection-1", "reason": "A repeat", "argument": "  Cost\n"}],
        "revisions": [{"idea_id": "idea-1", "text": "New wording"}],
        "withdrawals": [],
    }
    outcome = settle(progress, ScenarioPhase.REPLY, one=reply)
    assert not outcome.failed
    assert debate_stop_reason(outcome.progress) == DebateStopReason.NO_NEW_ARGUMENTS_OR_IDEAS
    reply["replies"][0]["argument"] = "cost"
    assert debate_stop_reason(settle(progress, ScenarioPhase.REPLY, one=reply).progress) is None
    assert build_debate_result(outcome.progress).disputes == ("objection-1",)
