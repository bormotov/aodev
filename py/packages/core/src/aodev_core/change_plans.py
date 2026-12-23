"""Shared data for durable change plans."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath

from aodev_core.agent_roles import AgentRole
from aodev_core.domain import Agent, Project, Session, Skill
from aodev_core.integrations import IntegrationSettings

PLAN_ITEM_LIMIT = 64
PLAN_BYTE_LIMIT = 256 * 1024
PLAN_ITEM_KEY = r"^[A-Za-z0-9_-]{1,128}$"


def relative_directory(value: str) -> str:
    """Require a canonical, portable path strictly below its assigned root."""
    if (
        PurePosixPath(value).is_absolute()
        or PureWindowsPath(value).drive
        or "\\" in value
        or any(not part.strip() or part in {".", ".."} for part in value.split("/"))
        or re.search(r"[\x00-\x1f\x7f]", value)
    ):
        raise ValueError("expected a workspace-relative directory")
    return value


@dataclass(frozen=True, slots=True)
class DirectoryIdentity:
    device: int
    inode: int


@dataclass(frozen=True, slots=True)
class RegisteredWorkspace:
    id: str
    name: str
    directory: str
    parent_path: str
    parent_identity: DirectoryIdentity
    directory_identity: DirectoryIdentity

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.name.strip():
            raise ValueError("workspace ID and name are required")
        if not PurePosixPath(self.parent_path).is_absolute():
            raise ValueError("workspace parent must be absolute")
        relative_directory(self.directory)


@dataclass(frozen=True, slots=True)
class PendingChangePlan:
    id: str
    session_id: str
    turn_id: str
    proposer_id: str
    reviewer_id: str
    payload_json: str
    created_at: str
    review_json: str | None = None
    revisions_json: str | None = None


@dataclass(frozen=True, slots=True)
class ConfigurationSnapshot:
    """Configuration data captured under a single store read transaction."""

    session: Session | None
    agents: tuple[Agent, ...]
    roles: tuple[AgentRole, ...]
    skills: tuple[Skill, ...]
    projects: tuple[Project, ...]
    workspaces: tuple[RegisteredWorkspace, ...]
    integrations: dict[str, IntegrationSettings]
    mcp_integration_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChangePlanApproval:
    plan_id: str
    reviewer_id: str
    approved_at: str


class ChangePlanStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    APPLYING = "applying"
    APPLIED = "applied"
    DECLINED = "declined"


@dataclass(frozen=True, slots=True)
class ChangePlanMetadata:
    id: str
    session_id: str
    turn_id: str
    proposer_id: str
    created_at: str
    status: ChangePlanStatus


class PlanItemState(StrEnum):
    IN_PROGRESS = "in_progress"
    CREATED = "created"
    UPDATED = "updated"
    CONFLICT = "conflict"
    FAILED = "failed"
    SKIPPED_DEPENDENCY = "skipped_dependency"


@dataclass(frozen=True, slots=True)
class PlanJournalEntry:
    plan_id: str
    item_key: str
    sequence: int
    state: PlanItemState
    details_json: str


@dataclass(frozen=True, slots=True)
class ChangePlanDetail:
    plan: PendingChangePlan
    status: ChangePlanStatus
    approval: ChangePlanApproval | None
    items: tuple[PlanJournalEntry, ...]


@dataclass(frozen=True, slots=True)
class ChangePlanEvent:
    sequence: int
    plan_id: str
    session_id: str
    turn_id: str
    status: ChangePlanStatus
    configuration: bool = False
    participant_id: str | None = None
