"""Typed, runtime-owned tool approval requests and their durable state."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, runtime_checkable

from aodev_core.board_artifacts import ArtifactRemovalPreview
from aodev_core.board_edits import BoardEditOutcome, BoardEditPreview, BoardEditReceipt
from aodev_core.board_relations import BoardRelationPreview, CardReference, RelationOutcome
from aodev_core.domain import Author
from aodev_core.errors import ToolApprovalDecisionConflict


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
    artifact_preview: ArtifactRemovalPreview | None = None
    artifact_outcome: BoardEditOutcome | None = None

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
        previews = (self.preview, self.relation_preview, self.artifact_preview)
        if sum(value is not None for value in previews) > 1:
            raise ValueError("approval previews are mutually exclusive")
        if any(value is not None for value in previews) and self.eligible_for_reuse:
            raise ValueError("board review requests cannot be reused")
        if self.artifact_preview is not None and self.artifact_preview.preview_id != self.id:
            raise ValueError("approval and artifact preview identities must match")

    @property
    def artifact_terminal_outcome(self) -> BoardEditOutcome | None:
        if self.artifact_outcome is not None or self.artifact_preview is None:
            return self.artifact_outcome
        if self.status in (
            ToolApprovalRequestStatus.cancelled,
            ToolApprovalRequestStatus.failed,
            ToolApprovalRequestStatus.expired,
        ):
            return BoardEditOutcome(self.status.value)
        return None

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
    artifact_preview: ArtifactRemovalPreview | None = None
    artifact_outcome: BoardEditOutcome | None = None


def validate_artifact_decision(
    request: ToolApprovalRequest, decision: str, preview_id: str | None
) -> bool:
    if decision == "allow_in_session":
        raise ToolApprovalDecisionConflict("tool is not eligible for reusable approval")
    if decision not in ("allow_once", "deny") or preview_id != request.id:
        raise ValueError("the answer must match the artifact preview")
    if request.status is ToolApprovalRequestStatus.pending:
        return True
    if request.status is ToolApprovalRequestStatus.answered and request.decision == decision:
        return False
    raise ToolApprovalDecisionConflict(request.status.value)


def settle_artifact_decision(
    request: ToolApprovalRequest, decision: str, applied: bool, updated_at: str
) -> ToolApprovalRequest:
    outcome = (
        BoardEditOutcome.denied
        if decision == "deny"
        else (BoardEditOutcome.applied if applied else BoardEditOutcome.stale)
    )
    pending_conflict = outcome is BoardEditOutcome.stale
    return replace(
        request,
        status=ToolApprovalRequestStatus.failed
        if pending_conflict
        else ToolApprovalRequestStatus.answered,
        decision=None if pending_conflict else decision,
        updated_at=updated_at,
        artifact_outcome=outcome,
    )


@runtime_checkable
class ArtifactApprovalStore(Protocol):
    async def resolve_artifact_approval(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
        *,
        current: bool,
    ) -> ToolApprovalRequest | None: ...
