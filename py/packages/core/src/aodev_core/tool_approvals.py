"""Typed, runtime-owned tool approval requests and their durable state."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from aodev_core.board_edits import BoardEditOutcome, BoardEditPreview, BoardEditReceipt
from aodev_core.board_relations import BoardRelationPreview, CardReference, RelationOutcome


class ToolApprovalRequestStatus(StrEnum):
    pending = "pending"
    answered = "answered"
    cancelled = "cancelled"
    failed = "failed"
    expired = "expired"


@dataclass(frozen=True, slots=True)
class ToolApprovalRequest:
    """An exact tool call waiting for an authenticated user decision."""

    id: str
    session_id: str
    turn_id: str
    participant_id: str
    tool_call_id: str
    tool_id: str
    tool_name: str
    eligible_for_reuse: bool
    status: ToolApprovalRequestStatus = ToolApprovalRequestStatus.pending
    decision: str | None = None
    approval_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    preview: BoardEditPreview | None = None
    edit_outcome: BoardEditOutcome | None = None
    edit_receipt: BoardEditReceipt | None = None
    relation_preview: BoardRelationPreview | None = None
    relation_outcome: RelationOutcome | None = None
    relation_cycle: tuple[CardReference, ...] = ()

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value
            for value in (
                self.id,
                self.session_id,
                self.turn_id,
                self.participant_id,
                self.tool_call_id,
                self.tool_id,
                self.tool_name,
            )
        ):
            raise ValueError("tool approval request identity and tool name are required")
        if not isinstance(self.eligible_for_reuse, bool):
            raise ValueError("tool approval reuse eligibility must be boolean")
        if not isinstance(self.status, ToolApprovalRequestStatus):
            raise ValueError("tool approval request status must be typed")
        if self.decision not in (None, "allow_once", "allow_in_session", "deny"):
            raise ValueError("invalid tool approval decision")
        if self.preview is not None and self.relation_preview is not None:
            raise ValueError("edit and relation previews are mutually exclusive")
        if (self.preview is not None or self.relation_preview is not None) and (
            self.eligible_for_reuse
        ):
            raise ValueError("board edit requests cannot be reused")

    @property
    def board_edit_outcome(self) -> BoardEditOutcome | None:
        if self.edit_outcome is not None or self.preview is None:
            return self.edit_outcome
        if self.status in (
            ToolApprovalRequestStatus.cancelled,
            ToolApprovalRequestStatus.failed,
            ToolApprovalRequestStatus.expired,
        ):
            return BoardEditOutcome(self.status.value)
        return None


@dataclass(frozen=True, slots=True)
class ToolApprovalResolution:
    """The stable receipt returned for an accepted user decision."""

    request_id: str
    turn_id: str
    outcome: str
    approval_id: str | None = None
    edit_outcome: BoardEditOutcome | None = None
    relation_preview: BoardRelationPreview | None = None
    relation_outcome: RelationOutcome | None = None
    cycle: tuple[CardReference, ...] = ()
