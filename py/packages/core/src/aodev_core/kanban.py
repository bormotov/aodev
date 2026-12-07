"""Project board models and the shared workflow."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from aodev_core.domain import Author


class ColumnRole(StrEnum):
    BACKLOG = "backlog"
    IN_PROGRESS = "in_progress"
    DONE = "done"


DEFAULT_COLUMNS = (
    (ColumnRole.BACKLOG, "Backlog"),
    (ColumnRole.IN_PROGRESS, "In progress"),
    (ColumnRole.DONE, "Done"),
)


class BoardAction(StrEnum):
    TAKE = "take"
    FINISH = "finish"


_WORKFLOW = {
    (ColumnRole.BACKLOG, BoardAction.TAKE): ColumnRole.IN_PROGRESS,
    (ColumnRole.IN_PROGRESS, BoardAction.FINISH): ColumnRole.DONE,
}


class BoardUnavailable(LookupError):
    """The project has no enabled board."""


class BoardColumnNotFound(LookupError):
    """The column is absent from the selected board."""


class BoardCardNotFound(LookupError):
    """The card is absent from the selected board."""


class BoardMoveConflict(RuntimeError):
    """The requested action is unavailable in the card's current column."""


class BoardCreationConflict(RuntimeError):
    """The creation identifier was already used with different input."""


type BoardTaker = Author


@dataclass(frozen=True, slots=True)
class BoardColumn:
    id: str
    role: ColumnRole
    label: str

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("column label must be nonblank")


@dataclass(frozen=True, slots=True)
class BoardCard:
    id: str
    column_id: str
    title: str
    description: str | None = None
    taker: BoardTaker | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("card title must be nonblank")


@dataclass(frozen=True, slots=True)
class BoardTransition:
    source_column_id: str
    action: BoardAction
    destination_column_id: str


@dataclass(frozen=True, slots=True)
class ProjectBoard:
    project_id: str
    columns: tuple[BoardColumn, ...]
    cards: tuple[BoardCard, ...]

    @property
    def transitions(self) -> tuple[BoardTransition, ...]:
        ids = {column.role: column.id for column in self.columns}
        return tuple(
            BoardTransition(ids[source], action, ids[destination])
            for (source, action), destination in _WORKFLOW.items()
        )


def board_destination(source: ColumnRole, action: BoardAction) -> ColumnRole:
    destination = _WORKFLOW.get((source, action))
    if destination is None:
        raise BoardMoveConflict(f"cannot {action} a card in {source}")
    return destination


@runtime_checkable
class ProjectBoardStore(Protocol):
    async def is_board_enabled(self, workspace_id: str, project_id: str) -> bool: ...

    async def set_board_enabled(
        self, workspace_id: str, project_id: str, enabled: bool
    ) -> None: ...

    async def get_board(self, workspace_id: str, project_id: str) -> ProjectBoard: ...

    async def rename_board_column(
        self, workspace_id: str, project_id: str, column_id: str, label: str
    ) -> BoardColumn: ...

    async def get_board_card(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> BoardCard: ...

    async def create_board_card(
        self,
        workspace_id: str,
        project_id: str,
        *,
        creation_id: str,
        title: str,
        description: str | None = None,
    ) -> BoardCard: ...

    async def take_board_card(
        self, workspace_id: str, project_id: str, card_id: str, taker: BoardTaker
    ) -> BoardCard: ...

    async def finish_board_card(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> BoardCard: ...
