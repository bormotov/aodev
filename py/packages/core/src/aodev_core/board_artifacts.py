"""Project board artifact ownership and the store boundary."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from aodev_core.authors import HUMAN_KIND
from aodev_core.board_relations import CardReference
from aodev_core.domain import Author
from aodev_core.openspec import is_openspec_reference_name
from aodev_core.task_session_links import TaskLinkSource

if TYPE_CHECKING:
    from aodev_core.kanban import ProjectBoard


@dataclass(frozen=True, slots=True)
class OpenSpecReference:
    change: str
    archived: bool
    artifact: Literal["proposal", "design", "tasks", "specs"] | None = None
    capability: str | None = None
    section: str | None = None

    def __post_init__(self) -> None:
        if not is_openspec_reference_name(self.change) or type(self.archived) is not bool:
            raise ValueError("invalid OpenSpec change selector")
        if self.artifact not in (None, "proposal", "design", "tasks", "specs"):
            raise ValueError("invalid OpenSpec artifact selector")
        if self.capability is not None and (
            self.artifact != "specs" or not is_openspec_reference_name(self.capability)
        ):
            raise ValueError("a capability requires an exact Specs selector")
        if self.section is not None and (
            self.artifact != "tasks"
            or not isinstance(self.section, str)
            or not self.section.strip()
        ):
            raise ValueError("a section requires an exact Tasks selector")


@dataclass(frozen=True, slots=True)
class ArtifactInput:
    reference: OpenSpecReference
    reason: str | None = None
    kind: Literal["openspec"] = "openspec"

    def __post_init__(self) -> None:
        if self.kind != "openspec" or not isinstance(self.reference, OpenSpecReference):
            raise ValueError("an artifact must be an OpenSpec reference")
        if self.reason is not None:
            if not isinstance(self.reason, str) or not self.reason.strip():
                raise ValueError("artifact reason must be nonblank")
            object.__setattr__(self, "reason", self.reason.strip())


@dataclass(frozen=True, slots=True)
class PreparedArtifact:
    """An exact target checked against the owning project's OpenSpec tree."""

    project_id: str
    requested: ArtifactInput
    change_created: date | None
    archive_baseline: tuple[str, ...] = ()


class ArtifactStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class BoardArtifact:
    id: str
    project_id: str
    card_id: str
    result_id: str | None
    prepared: PreparedArtifact
    reference: OpenSpecReference
    created_at: datetime
    origin: TaskLinkSource | None

    def __post_init__(self) -> None:
        if self.project_id != self.prepared.project_id:
            raise ValueError("artifact must belong to the owner's project")

    @property
    def occurrence(self) -> tuple[OpenSpecReference, date | None, tuple[str, ...]]:
        return (
            self.reference,
            self.prepared.change_created,
            () if self.reference.archived else self.prepared.archive_baseline,
        )

    def archive(self, name: str) -> BoardArtifact:
        if self.reference.archived:
            raise ValueError("an exact archived reference is fixed")
        return replace(self, reference=replace(self.reference, change=name, archived=True))

    def visible_origin(self, allows: Callable[[TaskLinkSource], bool]) -> TaskLinkSource | None:
        return self.origin if self.origin is not None and allows(self.origin) else None


@dataclass(frozen=True, slots=True)
class ArtifactMove:
    before: BoardArtifact
    archive_name: str


ArtifactBatch = tuple[ArtifactInput, ...] | tuple[PreparedArtifact, ...]


@dataclass(frozen=True, slots=True)
class ArtifactReconciliation:
    directory: str
    moves: tuple[ArtifactMove, ...]


class ArtifactPreparationRequired(LookupError):
    """A fresh mutation must resolve the normalized references before committing."""


def artifact_requests(artifacts: ArtifactBatch) -> tuple[ArtifactInput, ...]:
    return tuple(
        item.requested if isinstance(item, PreparedArtifact) else item for item in artifacts
    )


def require_prepared_artifacts(
    project_id: str, artifacts: ArtifactBatch
) -> tuple[PreparedArtifact, ...]:
    links = []
    for artifact in artifacts:
        if not isinstance(artifact, PreparedArtifact):
            raise ArtifactPreparationRequired("resolve the references before creating links")
        if artifact.project_id != project_id:
            raise ValueError("artifact must belong to the owner's project")
        links.append(artifact)
    return tuple(links)


def duplicate_artifact(
    existing: Iterable[BoardArtifact], candidate: BoardArtifact
) -> BoardArtifact | None:
    for link in existing:
        if link.reference != candidate.reference:
            continue
        if link.occurrence == candidate.occurrence:
            return link
        if link.reference.archived and (
            link.prepared.change_created is None or candidate.prepared.change_created is None
        ):
            return link
        raise ValueError("the reference conflicts with an unresolved occurrence")
    return None


@runtime_checkable
class BoardArtifactStore(Protocol):
    async def list_board_artifacts(
        self, workspace_id: str, project_id: str, *, card_id: str | None = None
    ) -> tuple[BoardArtifact, ...]: ...

    async def get_board_artifact_snapshot(
        self, workspace_id: str, project_id: str, change: str, *, archived: bool
    ) -> tuple[ProjectBoard, tuple[BoardArtifact, ...]]: ...

    async def attach_board_artifact(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        artifact: ArtifactInput | PreparedArtifact,
        origin: TaskLinkSource,
    ) -> BoardArtifact: ...

    async def reconcile_board_artifacts(
        self, workspace_id: str, project_id: str, moves: tuple[ArtifactMove, ...], *, directory: str
    ) -> bool: ...

    async def remove_board_input_artifact(
        self, workspace_id: str, expected: BoardArtifact, *, card_revision: int
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class ArtifactRemovalPreview:
    preview_id: str
    workspace_id: str
    project_name: str
    agent_id: str
    agent_name: str
    reviewer: Author
    card: CardReference
    card_revision: int
    link: BoardArtifact
    status: ArtifactStatus
    section_heading: str | None
    reason: str

    def __post_init__(self) -> None:
        if (
            self.link.result_id is not None
            or self.link.card_id != self.card.id
            or self.reviewer.kind != HUMAN_KIND
            or not self.reason.strip()
        ):
            raise ValueError("removal review requires an input, reviewer and reason")


@dataclass(frozen=True, slots=True)
class BoardWorkArtifact:
    id: str
    result_id: str | None
    reference: OpenSpecReference
    reason: str | None

    @classmethod
    def capture(cls, link: BoardArtifact) -> BoardWorkArtifact:
        return cls(link.id, link.result_id, link.reference, link.prepared.requested.reason)
