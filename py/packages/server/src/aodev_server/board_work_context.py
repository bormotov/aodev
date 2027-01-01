"""Project task context presented independently of transcript messages."""

import json
from dataclasses import asdict

from aodev_core.board_artifacts import BoardWorkArtifact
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


def snapshot_artifact_payload(
    links: tuple[BoardWorkArtifact, ...], result_id: str | None = None
) -> list[dict]:
    return [
        {
            "id": link.id,
            "kind": "openspec",
            "reference": {
                key: value for key, value in asdict(link.reference).items() if value is not None
            },
            **({"reason": link.reason} if link.reason is not None else {}),
        }
        for link in links
        if link.result_id == result_id
    ]


def snapshot_result_reference(
    result: BoardResult, artifacts: tuple[BoardWorkArtifact, ...]
) -> dict:
    entry = task_result_reference(result)
    outputs = snapshot_artifact_payload(artifacts, result.id)
    if outputs:
        entry["output_artifacts"] = outputs
    return entry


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
        inputs = snapshot_artifact_payload(snapshot.artifacts)
        if inputs:
            included = []
            for reference in inputs:
                size = len(json.dumps(reference, ensure_ascii=False).encode("utf-8"))
                if size > remaining:
                    item["artifact_note"] = (
                        "More input references are available in the worker snapshot."
                    )
                    break
                included.append(reference)
                remaining -= size
            item["input_artifacts"] = included
        suffix = []
        for result in page.items:
            entry = snapshot_result_reference(result, page.artifacts)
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
