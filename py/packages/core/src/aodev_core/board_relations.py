"""Canonical task links and their board-scoped graph rules."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, runtime_checkable

from aodev_core.domain import Author
from aodev_core.errors import ToolApprovalDecisionConflict
from aodev_core.kanban import BoardCard, BoardCardNotFound, ProjectBoard
from aodev_core.task_session_links import TaskLinkSource


class RelationKind(StrEnum):
    DERIVED_FROM = "derived_from"
    DEPENDS_ON = "depends_on"
    RELATED_TO = "related_to"


class RelationDirection(StrEnum):
    DERIVED_FROM = "derived_from"
    PRODUCED = "produced"
    DEPENDS_ON = "depends_on"
    BLOCKS = "blocks"
    RELATED_TO = "related_to"


_INVERSE = {
    RelationKind.DERIVED_FROM: RelationDirection.PRODUCED,
    RelationKind.DEPENDS_ON: RelationDirection.BLOCKS,
    RelationKind.RELATED_TO: RelationDirection.RELATED_TO,
}


def relation_reason(reason: str) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("relation reason must be nonblank")
    return reason.strip()


@dataclass(frozen=True, slots=True)
class RelationInput:
    kind: RelationKind
    target_card_id: str
    reason: str
    source_result_id: str | None = None
    source_worker_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", RelationKind(self.kind))
        object.__setattr__(self, "reason", relation_reason(self.reason))
        for value in (self.target_card_id, self.source_result_id, self.source_worker_id):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError("relation identifiers must be nonblank")
        if not self.target_card_id:
            raise ValueError("relation requires a target")
        if self.source_result_id and self.source_worker_id:
            raise ValueError("select either a source result or a source worker")
        if self.kind != RelationKind.DERIVED_FROM and (
            self.source_result_id or self.source_worker_id
        ):
            raise ValueError("source selectors require derived_from")


@dataclass(frozen=True, slots=True)
class CardReference:
    id: str
    title: str
    column_id: str

    @classmethod
    def from_card(cls, card: BoardCard) -> CardReference:
        return cls(card.id, card.title, card.column_id)


class BoardDependencyCycle(ValueError):
    """The proposed dependency closes a directed cycle."""

    def __init__(self, cycle: tuple[CardReference, ...]) -> None:
        self.cycle = cycle
        super().__init__("dependency would create a cycle")


class BoardDependencyBlocked(ValueError):
    """An unfinished direct prerequisite prevents a fresh admission."""

    def __init__(self, blockers: tuple[CardReference, ...]) -> None:
        self.blockers = blockers
        super().__init__("task has unfinished prerequisites")


@dataclass(frozen=True, slots=True)
class BoardRelation:
    id: str
    project_id: str
    subject_id: str
    kind: RelationKind
    object_id: str
    reason: str
    created_at: str
    origin: TaskLinkSource | None = None
    source_worker_id: str | None = None
    source_result_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", RelationKind(self.kind))
        object.__setattr__(self, "reason", relation_reason(self.reason))
        if self.subject_id == self.object_id:
            raise ValueError("relations require two distinct cards")
        if self.kind == RelationKind.RELATED_TO and self.subject_id > self.object_id:
            subject, peer = self.object_id, self.subject_id
            object.__setattr__(self, "subject_id", subject)
            object.__setattr__(self, "object_id", peer)
        if self.kind != RelationKind.DERIVED_FROM and (
            self.source_worker_id is not None or self.source_result_id is not None
        ):
            raise ValueError("source selectors require derived_from")

    @property
    def occurrence(self) -> str:
        if self.source_worker_id is not None:
            return f"worker:{self.source_worker_id}"
        if self.source_result_id is not None:
            return f"result:{self.source_result_id}"
        return ""

    @property
    def identity(self) -> tuple[RelationKind, str, str, str]:
        return (self.kind, self.subject_id, self.object_id, self.occurrence)

    def resolve(
        self, project_id: str, card_id: str, worker_id: str, result_id: str
    ) -> BoardRelation:
        if (
            self.project_id == project_id
            and self.object_id == card_id
            and self.source_worker_id == worker_id
            and self.source_result_id is None
        ):
            return replace(self, source_result_id=result_id)
        return self


@dataclass(frozen=True, slots=True)
class RelationProjection:
    id: str
    kind: RelationKind
    direction: RelationDirection
    peer: CardReference
    reason: str
    created_at: str
    origin: TaskLinkSource | None
    source_worker_id: str | None
    source_result_id: str | None


def project_relation(
    relation: BoardRelation, card_id: str, cards: Mapping[str, BoardCard]
) -> RelationProjection:
    if card_id == relation.subject_id:
        direction, peer = RelationDirection(relation.kind), relation.object_id
    elif card_id == relation.object_id:
        direction, peer = _INVERSE[relation.kind], relation.subject_id
    else:
        raise BoardCardNotFound("card is not an endpoint of the relation")
    return RelationProjection(
        relation.id,
        relation.kind,
        direction,
        CardReference.from_card(cards[peer]),
        relation.reason,
        relation.created_at,
        relation.origin,
        relation.source_worker_id if relation.source_result_id is None else None,
        relation.source_result_id,
    )


def validate_relation(
    project_id: str,
    subject: str,
    target: str,
    kind: RelationKind,
    cards: Mapping[str, BoardCard],
    relations: Iterable[BoardRelation],
) -> None:
    if subject not in cards or target not in cards:
        raise BoardCardNotFound("card does not belong to the project board")
    if kind != RelationKind.DEPENDS_ON:
        if subject == target:
            raise ValueError("relations require two distinct cards")
        return
    prerequisites: dict[str, list[str]] = defaultdict(list)
    for edge in relations:
        if edge.project_id == project_id and edge.kind == RelationKind.DEPENDS_ON:
            prerequisites[edge.subject_id].append(edge.object_id)
    visited: dict[str, str | None] = {target: None}
    pending = deque([target])
    while pending:
        current = pending.popleft()
        if current == subject:
            path = []
            while current is not None:
                path.append(CardReference.from_card(cards[current]))
                current = visited[current]
            raise BoardDependencyCycle((CardReference.from_card(cards[subject]), *reversed(path)))
        for neighbor in sorted(prerequisites[current]):
            if neighbor not in visited and neighbor in cards:
                visited[neighbor] = current
                pending.append(neighbor)


def unresolved_prerequisites(
    project_id: str,
    card_id: str,
    done_id: str,
    cards: Mapping[str, BoardCard],
    relations: Iterable[BoardRelation],
) -> tuple[CardReference, ...]:
    return tuple(
        CardReference.from_card(cards[peer_id])
        for peer_id in sorted(
            {
                edge.object_id
                for edge in relations
                if edge.project_id == project_id
                and edge.subject_id == card_id
                and edge.kind == RelationKind.DEPENDS_ON
            }
        )
        if cards[peer_id].column_id != done_id
    )


@dataclass(frozen=True, slots=True)
class RelationAddition:
    card_id: str
    relation: RelationInput


@dataclass(frozen=True, slots=True)
class RelationRemoval:
    relation_id: str
    reason: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", relation_reason(self.reason))


type RelationChange = RelationAddition | RelationRemoval


class RelationOutcome(StrEnum):
    APPLIED = "applied"
    DENIED = "denied"
    STALE = "stale"
    CANCELLED = "cancelled"
    FAILED = "failed"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class BoardRelationPreview:
    """The exact server-prepared comparison bound to one decision."""

    kind: str
    preview_id: str
    project_id: str
    project_name: str
    agent_id: str
    agent_name: str
    operation: str
    subject: CardReference
    object: CardReference
    subject_revision: int
    object_revision: int
    relation_kind: str
    direction: str
    reason: str
    blocking_effect: str
    relation_id: str | None = None
    source_result_id: str | None = None
    source_worker_id: str | None = None


@dataclass(frozen=True, slots=True)
class RelationReview:
    id: str
    workspace_id: str
    actor: Author
    user: Author
    change: RelationChange
    relation: BoardRelation
    source: TaskLinkSource
    subject: CardReference
    peer: CardReference
    subject_revision: int
    object_revision: int
    project_name: str = ""
    agent_name: str = ""

    def preview(self) -> BoardRelationPreview:
        addition = isinstance(self.change, RelationAddition)
        blocking = (
            "adds_prerequisite"
            if addition
            else "removes_prerequisite"
            if self.relation.kind == RelationKind.DEPENDS_ON
            else "none"
        )
        reason = self.relation.reason if addition else self.change.reason
        return BoardRelationPreview(
            "board_relation",
            self.id,
            self.relation.project_id,
            self.project_name,
            self.actor.id,
            self.agent_name,
            "add" if addition else "remove",
            self.subject,
            self.peer,
            self.subject_revision,
            self.object_revision,
            self.relation.kind.value,
            self.relation.kind.value,
            reason,
            blocking,
            None if addition else self.relation.id,
            self.relation.source_result_id,
            self.relation.source_worker_id,
        )


@dataclass(frozen=True, slots=True)
class RelationResolution:
    outcome: RelationOutcome
    cycle: tuple[CardReference, ...] = ()


@dataclass(frozen=True, slots=True)
class RelationApprovalResolution:
    preview: BoardRelationPreview
    outcome: RelationOutcome
    cycle: tuple[CardReference, ...] = ()


@dataclass(frozen=True, slots=True)
class BoardWorkRelation:
    """One direct link captured when a worker starts."""

    id: str
    kind: RelationKind
    direction: RelationDirection
    peer_id: str
    reason: str
    source_worker_id: str | None = None
    source_result_id: str | None = None


def snapshot_relations(
    card_id: str, relations: Iterable[BoardRelation]
) -> tuple[BoardWorkRelation, ...]:
    """Project a card's incident links without importing peer content."""
    items = []
    for link in relations:
        if card_id == link.subject_id:
            direction, peer = RelationDirection(link.kind), link.object_id
        elif card_id == link.object_id:
            direction, peer = _INVERSE[link.kind], link.subject_id
        else:
            continue
        items.append(
            BoardWorkRelation(
                link.id,
                link.kind,
                direction,
                peer,
                link.reason,
                link.source_worker_id if link.source_result_id is None else None,
                link.source_result_id,
            )
        )
    return tuple(sorted(items, key=lambda item: item.id))


@dataclass(frozen=True, slots=True)
class BoardRelationGraph:
    board: ProjectBoard
    relations: tuple[BoardRelation, ...]

    def for_card(self, card_id: str) -> tuple[RelationProjection, ...]:
        cards = {card.id: card for card in self.board.cards}
        if card_id not in cards:
            raise BoardCardNotFound("card does not belong to the project board")
        return tuple(
            project_relation(link, card_id, cards)
            for link in self.relations
            if card_id in (link.subject_id, link.object_id)
        )


@runtime_checkable
class BoardRelationStore(Protocol):
    async def get_board_relation_graph(
        self, workspace_id: str, project_id: str
    ) -> BoardRelationGraph: ...

    async def add_board_relation(
        self,
        workspace_id: str,
        project_id: str,
        addition: RelationAddition,
        source: TaskLinkSource,
    ) -> BoardRelation: ...

    async def prepare_relation_review(
        self,
        workspace_id: str,
        project_id: str,
        preview_id: str,
        change: RelationChange,
        source: TaskLinkSource,
        actor: Author,
        user: Author,
        *,
        project_name: str = "",
        agent_name: str = "",
    ) -> RelationReview: ...

    async def get_relation_review(
        self, session_id: str, preview_id: str, user: Author
    ) -> RelationReview | None: ...

    async def resolve_relation_review(
        self, session_id: str, preview_id: str, user: Author, decision: str
    ) -> RelationResolution | None: ...

    async def resolve_relation_approval(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
    ) -> RelationApprovalResolution | None: ...


def validate_relation_decision(decision: str) -> None:
    if decision == "allow_in_session":
        raise ToolApprovalDecisionConflict(
            "relation reviews are not eligible for reusable approvals"
        )
    if decision not in ("allow_once", "deny"):
        raise ValueError("invalid relation decision")
