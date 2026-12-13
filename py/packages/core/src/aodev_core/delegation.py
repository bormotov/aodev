"""Agent delegation configuration."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

_AGENT_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


@dataclass(frozen=True, slots=True)
class DelegationExecutor:
    id: str
    description: str

    def __post_init__(self) -> None:
        if not _AGENT_ID.fullmatch(self.id):
            raise ValueError("executor ID must be an opaque agent ID")
        if not self.description.strip() or len(self.description) > 256:
            raise ValueError("executor description must contain 1 to 256 characters")


@dataclass(frozen=True, slots=True)
class DelegationSettings:
    executors: tuple[DelegationExecutor, ...] = ()
    max_active: int = 3
    max_depth: int = 2

    def __post_init__(self) -> None:
        if len({executor.id for executor in self.executors}) != len(self.executors):
            raise ValueError("executor IDs must be unique")
        if type(self.max_active) is not int or self.max_active < 0:
            raise ValueError("maximum active assignments must be a nonnegative integer")
        if type(self.max_depth) is not int or self.max_depth < 0:
            raise ValueError("maximum depth must be a nonnegative integer")


class AssignmentStatus(StrEnum):
    active = "active"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


@dataclass(frozen=True, slots=True)
class AssignmentDisposition:
    """A worker tool's explicit finish, failure or yield decision."""

    status: AssignmentStatus | None
    result: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class DelegatedAssignment:
    id: str
    parent_session_id: str
    child_session_id: str
    executor_id: str
    depth: int
    status: AssignmentStatus = AssignmentStatus.active
    result: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.depth < 1:
            raise ValueError("assignment depth must be positive")
        if (self.status is AssignmentStatus.completed) != bool(self.result):
            raise ValueError("only a completed assignment has a result")
        if (self.status in (AssignmentStatus.failed, AssignmentStatus.cancelled)) != bool(
            self.reason
        ):
            raise ValueError("failed and cancelled assignments have a reason")

    @classmethod
    def from_record(cls, data: dict) -> DelegatedAssignment:
        return cls(**{**data, "status": AssignmentStatus(data["status"])})


@dataclass(frozen=True, slots=True)
class AssignmentOutcome:
    assignment: DelegatedAssignment
    sequence: int

    def __post_init__(self) -> None:
        if self.assignment.status is AssignmentStatus.active:
            raise ValueError("an active assignment has no outcome")
