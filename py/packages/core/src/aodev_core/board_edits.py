"""Validated card edits and the immutable comparison bound to a decision."""

from __future__ import annotations

import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from difflib import unified_diff
from enum import Enum, StrEnum, auto
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from aodev_core.domain import Author, Page
from aodev_core.errors import ToolApprovalDecisionConflict, ToolArgumentError
from aodev_core.kanban import BoardCard, BoardTaskType

if TYPE_CHECKING:
    from aodev_core.tool_approvals import ToolApprovalRequest


class Omitted(Enum):
    field = auto()


class BoardEditField(StrEnum):
    title = "title"
    task_type = "task_type"
    description = "description"


class BoardEditOutcome(StrEnum):
    applied = "applied"
    denied = "denied"
    stale = "stale"
    cancelled = "cancelled"
    failed = "failed"
    expired = "expired"


class StaleBoardEdit(RuntimeError):
    """The card changed since the proposal was prepared."""


def validate_board_edit_decision(
    preview: BoardEditPreview, decision: str, preview_id: str | None
) -> None:
    if decision == "allow_in_session":
        raise ToolApprovalDecisionConflict("tool is not eligible for reusable approval")
    if decision not in ("allow_once", "deny"):
        raise ValueError("invalid board edit decision")
    if (decision == "allow_once" or preview_id is not None) and preview_id != preview.preview_id:
        raise ValueError("the answer must match the board edit preview")


@dataclass(frozen=True, slots=True)
class BoardCardEdit:
    card_id: str
    reason: str
    title: str | Omitted = Omitted.field
    task_type: BoardTaskType | Omitted = Omitted.field
    description: str | None | Omitted = Omitted.field

    @classmethod
    def from_arguments(
        cls, arguments: object, allowed_types: Collection[BoardTaskType]
    ) -> BoardCardEdit:
        if not isinstance(arguments, Mapping):
            raise ToolArgumentError("arguments must be an object")
        if arguments.keys() - {"card_id", "reason", *BoardEditField}:
            raise ToolArgumentError("unexpected board edit arguments")
        card_id = arguments.get("card_id")
        reason = arguments.get("reason")
        for name, value in (("card_id", card_id), ("reason", reason)):
            if not isinstance(value, str) or not value.strip():
                raise ToolArgumentError(f"{name} must be nonblank text")
        title = arguments.get("title", Omitted.field)
        if title is not Omitted.field and (not isinstance(title, str) or not title.strip()):
            raise ToolArgumentError("title must be nonblank text")
        task_type = arguments.get("task_type", Omitted.field)
        if task_type is not Omitted.field:
            if not isinstance(task_type, str):
                raise ToolArgumentError("task_type must be a supported type")
            try:
                task_type = BoardTaskType(task_type)
            except ValueError:
                raise ToolArgumentError("task_type must be a supported type") from None
            if task_type not in allowed_types:
                raise ToolArgumentError("task_type must be a supported type")
        description = arguments.get("description", Omitted.field)
        if (
            description is not Omitted.field
            and description is not None
            and not isinstance(description, str)
        ):
            raise ToolArgumentError("description must be text or null")
        if title is task_type is description is Omitted.field:
            raise ToolArgumentError("at least one editable field is required")
        return cls(card_id, reason, title, task_type, description)


def _display_lines(value: str | None) -> list[str]:
    if value is None:
        return []
    # Keep empty lines, including the one after a trailing newline. Escape
    # controls visibly and escape backslashes to distinguish literal sequences.
    return [
        "".join(
            repr(character)[1:-1]
            if character == "\\"
            or unicodedata.category(character).startswith("C")
            or character in "\u2028\u2029"
            else character
            for character in line
        )
        for line in value.split("\n")
    ]


@dataclass(frozen=True, slots=True)
class BoardEditChange:
    field: BoardEditField
    before: str | None
    after: str | None
    diff: str


@dataclass(frozen=True, slots=True)
class BoardEditPreview:
    preview_id: str
    project_id: str
    project_name: str
    card_id: str
    card_title: str
    revision: int
    reason: str
    changes: tuple[BoardEditChange, ...]
    kind: Literal["board_card_edit"] = "board_card_edit"

    def apply(self, card: BoardCard, revision: int) -> BoardCard:
        if (
            card.id != self.card_id
            or revision != self.revision
            or any(getattr(card, change.field) != change.before for change in self.changes)
        ):
            raise StaleBoardEdit("the reviewed card has changed")
        return replace(card, **{change.field.value: change.after for change in self.changes})

    @classmethod
    def prepare(
        cls,
        edit: BoardCardEdit,
        card: BoardCard,
        revision: int,
        *,
        preview_id: str,
        project_id: str,
        project_name: str,
    ) -> BoardEditPreview:
        if edit.card_id != card.id or revision < 1:
            raise ValueError("preview must bind the reviewed card revision")
        changes = []
        for field in BoardEditField:
            before = getattr(card, field)
            after = getattr(edit, field)
            if after is Omitted.field or before == after:
                continue
            diff = "\n".join(
                unified_diff(
                    _display_lines(before),
                    _display_lines(after),
                    fromfile=f"before/{field}",
                    tofile=f"after/{field}",
                    n=3,
                    lineterm="",
                )
            )
            changes.append(BoardEditChange(field, before, after, diff + "\n"))
        if not changes:
            raise ToolArgumentError("the board edit does not change the card")
        return cls(
            preview_id,
            project_id,
            project_name,
            card.id,
            card.title,
            revision,
            edit.reason,
            tuple(changes),
        )


@dataclass(frozen=True, slots=True)
class BoardEditReceipt:
    request_id: str
    tool_call_id: str
    card: BoardCard


@dataclass(frozen=True, slots=True)
class BoardEditReview:
    request_id: str
    turn_id: str
    participant_id: str
    tool_call_id: str
    preview: BoardEditPreview
    resolved_at: str
    outcome: BoardEditOutcome


@dataclass(frozen=True, slots=True)
class BoardEditResolution:
    request: ToolApprovalRequest
    outcome: BoardEditOutcome
    receipt: BoardEditReceipt | None
    changed: bool
    invalidated: tuple[ToolApprovalRequest, ...] = ()


@runtime_checkable
class BoardEditStore(Protocol):
    async def get_board_card_revision(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> tuple[BoardCard, int]: ...

    async def create_board_edit_request(
        self,
        request: ToolApprovalRequest,
        workspace_id: str,
        intended_user: Author,
        preview: BoardEditPreview,
    ) -> None: ...

    async def resolve_board_edit_request(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
        allowed_types: Collection[BoardTaskType],
    ) -> BoardEditResolution | None: ...

    async def list_board_edit_reviews(
        self, session_id: str, limit: int, cursor: str | None
    ) -> Page[BoardEditReview]: ...
