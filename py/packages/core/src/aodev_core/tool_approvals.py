"""Typed, runtime-owned tool approval requests and their durable state."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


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


@dataclass(frozen=True, slots=True)
class ToolApprovalResolution:
    """The stable receipt returned for an accepted user decision."""

    request_id: str
    turn_id: str
    outcome: str
    approval_id: str | None = None
