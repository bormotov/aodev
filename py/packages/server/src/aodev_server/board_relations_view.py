"""HTTP and agent-tool projections of the task relation graph."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict

from aodev_core.board_relations import (
    BoardDependencyBlocked,
    BoardDependencyCycle,
    BoardRelationGraph,
    BoardRelationPreview,
    CardReference,
    RelationProjection,
    unresolved_prerequisites,
)
from aodev_core.kanban import ColumnRole
from aodev_core.task_session_links import TaskLinkSource

OriginVisible = Callable[[TaskLinkSource], bool]


def card_reference(reference: CardReference) -> dict[str, str]:
    return {"id": reference.id, "title": reference.title, "column_id": reference.column_id}


def relation_preview_payload(preview: BoardRelationPreview) -> dict:
    return {key: value for key, value in asdict(preview).items() if value is not None}


def relation_origin(origin: TaskLinkSource | None, visible: OriginVisible) -> dict[str, str] | None:
    if origin is None or not visible(origin):
        return None
    payload = {"session_id": origin.session_id}
    if origin.message_id is not None:
        payload["message_id"] = origin.message_id
    return payload


def relation_payload(link: RelationProjection, visible: OriginVisible) -> dict:
    payload: dict = {
        "id": link.id,
        "kind": link.kind.value,
        "direction": link.direction.value,
        "peer": card_reference(link.peer),
        "reason": link.reason,
        "created_at": link.created_at,
    }
    if (origin := relation_origin(link.origin, visible)) is not None:
        payload["origin"] = origin
    if link.source_worker_id is not None:
        payload["source_worker_id"] = link.source_worker_id
    if link.source_result_id is not None:
        payload["source_result_id"] = link.source_result_id
    return payload


def done_column_id(graph: BoardRelationGraph) -> str:
    return next(column.id for column in graph.board.columns if column.role is ColumnRole.DONE)


def card_relations(
    graph: BoardRelationGraph,
    card_id: str,
    visible: OriginVisible = lambda origin: True,
) -> dict:
    cards = {card.id: card for card in graph.board.cards}
    return {
        "relations": [relation_payload(link, visible) for link in graph.for_card(card_id)],
        "blockers": [
            card_reference(blocker)
            for blocker in unresolved_prerequisites(
                graph.board.project_id,
                card_id,
                done_column_id(graph),
                cards,
                graph.relations,
            )
        ],
    }


def blocked_payload(error: BoardDependencyBlocked) -> dict:
    return {
        "code": "board_dependency_blocked",
        "blockers": [card_reference(blocker) for blocker in error.blockers],
    }


def cycle_payload(error: BoardDependencyCycle) -> dict:
    return {
        "code": "board_dependency_cycle",
        "cycle": [{"id": step.id, "title": step.title} for step in error.cycle],
    }
