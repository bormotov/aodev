from dataclasses import replace

import pytest
from aodev_core.kanban import (
    BoardAction,
    BoardCard,
    BoardColumn,
    BoardMoveConflict,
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
