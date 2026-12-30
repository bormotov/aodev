from dataclasses import replace

import pytest
from aodev_core.domain import Author, SessionAgentMemberConfig
from aodev_core.kanban import (
    BoardRequestedSkill,
    BoardRunLaunch,
    BoardTaskType,
    board_run_opening_message,
)

MEMBER = SessionAgentMemberConfig("agent", "Agent")
REF = "/review"


@pytest.mark.parametrize("reference", [False, 5, "", "review", "/%72eview", "/*/review"])
def test_run_skill_requires_a_canonical_qualified_reference(reference):
    with pytest.raises(ValueError, match="Skill reference"):
        BoardRunLaunch(
            "run",
            BoardTaskType.TASK,
            "Brief",
            (MEMBER,),
            work_actor=Author("human", "user"),
            skill_ref=reference,
        )


def test_run_skill_only_applies_to_single_agent_v2():
    plain = BoardRunLaunch("run", BoardTaskType.TASK, "Brief", (MEMBER,))
    assert plain.skill_ref is None
    with pytest.raises(ValueError, match="single-agent v2"):
        replace(plain, skill_ref=REF)
    v2 = replace(plain, work_actor=Author("human", "user"))
    roster = MEMBER, SessionAgentMemberConfig("agent", "Second")
    for task_type in (
        BoardTaskType.TASK,
        BoardTaskType.IDEAS,
        BoardTaskType.REVIEW,
        BoardTaskType.DEBATE,
    ):
        with pytest.raises(ValueError, match="single-agent v2"):
            replace(v2, task_type=task_type, participants=roster, skill_ref=REF)


def test_opening_message_uses_quoted_metadata_and_the_literal_brief():
    brief = " \t/compact\n@agent ${unchanged}\r\n  "
    request = BoardRequestedSkill(REF, 'Review "résumé"\nNew\tline')
    assert board_run_opening_message(brief) == brief
    assert board_run_opening_message(brief, request) == (
        'Use the Skill "Review \\"résumé\\"\\nNew\\tline" for this task.\n\n' + brief
    )
    assert board_run_opening_message(brief, request, ambiguous_skill_id="skill-2") == (
        'Use the Skill "Review \\"résumé\\"\\nNew\\tline" (skill_id "skill-2") for this task.\n\n'
        + brief
    )
    control_name = replace(request, skill_name="First\u2028Second\x7fThird")
    assert board_run_opening_message(brief, control_name) == (
        'Use the Skill "First\\u2028Second\\u007fThird" for this task.\n\n' + brief
    )
    with pytest.raises(ValueError, match="nonblank"):
        board_run_opening_message(" \t\n", request)
