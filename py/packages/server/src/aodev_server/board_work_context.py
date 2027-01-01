"""Project task context presented independently of transcript messages."""

import json
from dataclasses import asdict

from aodev_core.board_results import BoardResult, BoardWorkStore
from aodev_core.domain import Turn
from aodev_core.kanban import BoardAssignment, BoardWorker, BoardWorkerConflict

_HISTORY_BUDGET_BYTES = 12000


def worker_responsibility(
    worker: BoardWorker, session_id: str, participant_id: str | None, finish_available: bool
) -> dict[str, bool]:
    return {
        "assigned_to_you": worker.is_assigned_to(session_id, participant_id),
        "can_finish": finish_available and not worker.scenario_controlled,
    }


def assignment_payload(
    assignment: BoardAssignment, *, admitted_for_input: bool, finish_available: bool
) -> dict:
    worker = assignment.worker
    return {
        "card_id": assignment.card_id,
        "worker_id": worker.id,
        "title": assignment.title,
        "task_type": assignment.task_type,
        "column": asdict(assignment.column),
        "origin": worker.origin,
        "started_at": worker.started_at,
        "initiator": asdict(worker.actor) if worker.actor is not None else None,
        "executors": [asdict(member) for member in worker.roster],
        "participant_id": worker.participant_id,
        "scenario_controlled": worker.scenario_controlled,
        "assigned_to_you": True,
        "can_finish": finish_available and not worker.scenario_controlled,
        "admitted_for_input": admitted_for_input,
    }


def task_result_reference(result: BoardResult) -> dict:
    data = {
        "id": result.id,
        "created_at": result.created_at,
        "outcome": result.outcome,
    }
    if result.author is not None:
        data["author"] = asdict(result.author)
    if result.summary is not None:
        data["summary"] = result.summary
    if result.is_published_document:
        data["document"] = {"id": result.id, "kind": result.kind}
    if result.source is not None:
        data["launch_id"] = result.source.launch_id
        data["session_id"] = result.source.session_id
    if result.worker is not None:
        data["worker"] = asdict(result.worker)
        if result.worker.session_id is not None:
            data["session_id"] = result.worker.session_id
    return data


async def admitted_task_context(
    store: BoardWorkStore,
    turn: Turn,
    *,
    assigned_ids: frozenset[str] | None = None,
    board_scope: tuple[str, str] | None = None,
) -> list[dict]:
    work_items = await store.get_turn_board_work(turn)
    remaining = _HISTORY_BUDGET_BYTES
    context = []
    for work in work_items:
        if assigned_ids is not None and work.worker.id not in assigned_ids:
            continue
        try:
            page = await store.list_board_work_results(
                turn.session_id, work.worker.id, newest=True, limit=100, board_scope=board_scope
            )
        except BoardWorkerConflict:
            # An explicit finish may commit between the worker and history reads.
            continue
        snapshot = work.snapshot
        item = {
            "worker_id": work.worker.id,
            "title": snapshot.title,
            "description": snapshot.description,
            "prior_results": [],
            "relations": [
                {
                    "id": link.id,
                    "kind": link.kind.value,
                    "direction": link.direction.value,
                    "peer_id": link.peer_id,
                    "reason": link.reason,
                    **(
                        {"source_worker_id": link.source_worker_id}
                        if link.source_worker_id is not None
                        else {}
                    ),
                    **(
                        {"source_result_id": link.source_result_id}
                        if link.source_result_id is not None
                        else {}
                    ),
                }
                for link in snapshot.relations
            ],
        }
        suffix = []
        for result in page.items:
            entry = task_result_reference(result)
            size = len(json.dumps(entry, ensure_ascii=False).encode("utf-8"))
            if size > remaining:
                break
            suffix.append(entry)
            remaining -= size
        item["prior_results"] = list(reversed(suffix))
        if len(suffix) < len(page.items) or page.cursor is not None:
            item["history_note"] = (
                "Earlier results are omitted from this context. Read the fixed snapshot with "
                "project_board_inspect using worker_id and, for further pages, cursor."
            )
        context.append(item)
    return context
