"""Shared store policy for task relation writes and review receipts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from aodev_core.board_relations import (
    BoardRelation,
    CardReference,
    RelationAddition,
    RelationChange,
    RelationInput,
    RelationKind,
    RelationRemoval,
    RelationResolution,
    RelationReview,
    validate_relation,
)
from aodev_core.domain import Author
from aodev_core.errors import ToolApprovalDecisionConflict
from aodev_core.kanban import BoardCard
from aodev_core.task_session_links import TaskLinkSource


def new_relation(
    relation_id: str,
    now: str,
    project_id: str,
    card: BoardCard,
    target: BoardCard,
    requested: RelationInput,
    origin: TaskLinkSource | None,
    cards: Mapping[str, BoardCard],
    links: Sequence[BoardRelation],
    *,
    result_worker_id: str | None,
) -> BoardRelation:
    validate_relation(project_id, card.id, target.id, requested.kind, cards, links)
    return BoardRelation(
        relation_id,
        project_id,
        card.id,
        requested.kind,
        target.id,
        requested.reason,
        now,
        origin,
        requested.source_worker_id or result_worker_id,
        requested.source_result_id,
    )


def make_review(
    preview_id: str,
    workspace_id: str,
    actor: Author,
    user: Author,
    change: RelationChange,
    link: BoardRelation,
    source: TaskLinkSource,
    subject: tuple[BoardCard, int],
    peer: tuple[BoardCard, int],
    *,
    project_name: str = "",
    agent_name: str = "",
) -> RelationReview:
    return RelationReview(
        preview_id,
        workspace_id,
        actor,
        user,
        change,
        link,
        source,
        CardReference.from_card(subject[0]),
        CardReference.from_card(peer[0]),
        subject[1],
        peer[1],
        project_name,
        agent_name,
    )


@dataclass(frozen=True, slots=True)
class StoredRelationReview:
    preview: RelationReview
    decision: str | None = None
    resolution: RelationResolution | None = None

    def replay(self, decision: str) -> RelationResolution | None:
        if self.resolution is not None and self.decision != decision:
            raise ToolApprovalDecisionConflict("a relation review is already closed")
        return self.resolution


def read_relation(data: dict) -> BoardRelation:
    fields = {**data, "kind": RelationKind(data["kind"])}
    if (origin := fields.get("origin")) is not None:
        fields["origin"] = TaskLinkSource(**origin)
    return BoardRelation(**fields)


def read_relation_review(data: dict) -> RelationReview:
    change = data["change"]
    command = (
        RelationAddition(change["card_id"], RelationInput(**change["relation"]))
        if "card_id" in change
        else RelationRemoval(**change)
    )
    return RelationReview(
        **{
            **data,
            "actor": Author(**data["actor"]),
            "user": Author(**data["user"]),
            "change": command,
            "relation": read_relation(data["relation"]),
            "source": TaskLinkSource(**data["source"]),
            "subject": CardReference(**data["subject"]),
            "peer": CardReference(**data["peer"]),
        }
    )


class MemoryRelationIndex:
    """One board's links indexed by stable identity, canonical pair and either endpoint."""

    def __init__(self) -> None:
        self.links: dict[str, BoardRelation] = {}
        self.by_identity: dict[tuple[RelationKind, str, str, str], str] = {}
        self.by_card: dict[str, dict[str, None]] = {}

    def insert(self, link: BoardRelation) -> tuple[BoardRelation, bool]:
        if id := self.by_identity.get(link.identity):
            return self.links[id], False
        self.links[link.id] = link
        self.by_identity[link.identity] = link.id
        for card_id in (link.subject_id, link.object_id):
            self.by_card.setdefault(card_id, {})[link.id] = None
        return link, True

    def remove(self, link: BoardRelation) -> None:
        del self.links[link.id]
        del self.by_identity[link.identity]
        for card_id in (link.subject_id, link.object_id):
            del self.by_card[card_id][link.id]

    def incident(self, card_id: str) -> tuple[BoardRelation, ...]:
        return tuple(self.links[id] for id in self.by_card.get(card_id, ()))
