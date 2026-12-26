from dataclasses import replace

import pytest
from aodev_core.domain import SessionAgentMemberConfig
from aodev_core.kanban import (
    BoardAction,
    BoardCard,
    BoardColumn,
    BoardMoveConflict,
    BoardRunHistoryRef,
    BoardRunLaunch,
    BoardTaskType,
    BoardTransition,
    ColumnRole,
    ProjectBoard,
    board_destination,
)


@pytest.mark.parametrize(
    ("source", "action", "destination"),
    [
        (ColumnRole.BACKLOG, BoardAction.TAKE, ColumnRole.IN_PROGRESS),
        (ColumnRole.IN_PROGRESS, BoardAction.FINISH, ColumnRole.DONE),
    ],
)
def test_board_workflow(source: ColumnRole, action: BoardAction, destination: ColumnRole) -> None:
    assert board_destination(source, action) == destination


@pytest.mark.parametrize(
    ("source", "action"),
    [
        (ColumnRole.BACKLOG, BoardAction.FINISH),
        (ColumnRole.IN_PROGRESS, BoardAction.TAKE),
        (ColumnRole.DONE, BoardAction.TAKE),
        (ColumnRole.DONE, BoardAction.FINISH),
    ],
)
def test_board_rejects_other_moves(source: ColumnRole, action: BoardAction) -> None:
    with pytest.raises(BoardMoveConflict):
        board_destination(source, action)


@pytest.mark.parametrize("blank", ["", " \t", "\u00a0"])
def test_board_titles_and_labels_are_nonblank(blank: str) -> None:
    with pytest.raises(ValueError, match="title"):
        BoardCard("card", "backlog", blank)
    with pytest.raises(ValueError, match="label"):
        BoardColumn("backlog", ColumnRole.BACKLOG, blank)


def test_board_rename_preserves_role_and_transitions() -> None:
    backlog = BoardColumn("column-a", ColumnRole.BACKLOG, "Backlog")
    doing = BoardColumn("column-b", ColumnRole.IN_PROGRESS, "In progress")
    done = BoardColumn("column-c", ColumnRole.DONE, "Done")
    card = BoardCard("card", doing.id, "Shared work")
    board = ProjectBoard("project", (backlog, doing, done), (card,))
    renamed = replace(board, columns=(backlog, replace(doing, label="Building"), done))

    assert renamed.columns[1].role == doing.role
    assert renamed.cards[0].column_id == renamed.columns[1].id
    assert (
        renamed.transitions
        == board.transitions
        == (
            BoardTransition(backlog.id, BoardAction.TAKE, doing.id),
            BoardTransition(doing.id, BoardAction.FINISH, done.id),
        )
    )


def test_board_card_defaults_and_validates_task_type() -> None:
    assert BoardCard("card", "backlog", "Do work").task_type is BoardTaskType.TASK
    assert BoardCard("card", "backlog", "Fix", task_type="bug").task_type is BoardTaskType.BUG
    with pytest.raises(ValueError, match="task type"):
        BoardCard("card", "backlog", "Do work", task_type="unknown")


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_board_run_launch_accepts_one_to_four_memberships(count: int) -> None:
    members = tuple(SessionAgentMemberConfig("agent", f"Member {index}") for index in range(count))
    launch = BoardRunLaunch("launch", BoardTaskType.FEATURE, "  Keep literal  ", members)

    assert launch.task_type is BoardTaskType.FEATURE
    assert launch.description == "  Keep literal  "
    assert len(launch.participants) == count


@pytest.mark.parametrize("count", [0, 5])
def test_board_run_launch_rejects_membership_counts_outside_bounds(count: int) -> None:
    members = tuple(SessionAgentMemberConfig("agent", f"Member {index}") for index in range(count))
    with pytest.raises(ValueError, match="one and four"):
        BoardRunLaunch("launch", BoardTaskType.TASK, "Do work", members)


def test_ideas_run_requires_two_to_four_memberships() -> None:
    for count in (1, 5):
        members = tuple(
            SessionAgentMemberConfig("same-agent", f"Member {index}") for index in range(count)
        )
        with pytest.raises(ValueError, match="Ideas launch"):
            BoardRunLaunch("launch", BoardTaskType.IDEAS, "Compare ideas", members)

    repeated_agent_memberships = (
        SessionAgentMemberConfig("same-agent", "First"),
        SessionAgentMemberConfig("same-agent", "Second"),
    )
    launch = BoardRunLaunch(
        "launch", BoardTaskType.IDEAS, "Compare ideas", repeated_agent_memberships
    )
    assert len(launch.participants) == 2
    assert launch.max_proposals == 3
    assert (
        BoardRunLaunch(
            "bounded", BoardTaskType.IDEAS, "Compare ideas", repeated_agent_memberships, 10
        ).max_proposals
        == 10
    )
    for invalid_limit in (0, 11, True):
        with pytest.raises(ValueError, match="proposal limit"):
            BoardRunLaunch(
                "invalid",
                BoardTaskType.IDEAS,
                "Compare ideas",
                repeated_agent_memberships,
                invalid_limit,
            )
    with pytest.raises(ValueError, match="only valid for Ideas"):
        BoardRunLaunch("ordinary", BoardTaskType.TASK, "Do work", repeated_agent_memberships, 3)


def test_board_run_launch_rejects_blank_description_and_history_is_typed() -> None:
    member = SessionAgentMemberConfig("agent", "Member")
    with pytest.raises(ValueError, match="description"):
        BoardRunLaunch("launch", BoardTaskType.TASK, " \t", (member,))

    reference = BoardRunHistoryRef("launch", "session", "turn", "bug", "2026-01-01T00:00:00Z", True)
    assert reference.task_type is BoardTaskType.BUG
