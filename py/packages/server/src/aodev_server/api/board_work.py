"""Wire projections for task work and immutable card results."""

from dataclasses import asdict

from aodev_core.board_results import BoardResult, BoardResultPreview
from aodev_core.kanban import BoardSessionState

from aodev_server.board_work_context import task_result_reference


def card_work_sessions(cards: list[dict]) -> set[str]:
    return {
        worker["session_id"]
        for card in cards
        for worker in card["active_workers"]
        if worker["session_id"] is not None
    }


def _session_link(payload: dict, sessions: dict[str, BoardSessionState], project: str) -> None:
    if (session_id := payload.get("session_id")) is not None:
        state = sessions.get(session_id)
        payload["session_available"] = state is not None and state.project_id == project


def worker_payload(
    values: dict, sessions: dict[str, BoardSessionState] | None = None, project: str = ""
) -> dict:
    payload = {key: value for key, value in values.items() if value is not None}
    if not payload["roster"]:
        del payload["roster"]
    if sessions is not None:
        _session_link(payload, sessions, project)
    return payload


def history_result_payload(result: BoardResult) -> dict:
    payload = task_result_reference(result)
    if result.requested_skill is not None:
        payload.update(asdict(result.requested_skill))
    if "worker" in payload:
        payload["worker"] = worker_payload(payload["worker"])
    return payload


def result_preview_payload(preview: BoardResultPreview) -> dict:
    payload = {
        "id": preview.id,
        "created_at": preview.created_at,
        "outcome": preview.outcome,
    }
    if preview.summary_excerpt is not None:
        payload["summary_excerpt"] = preview.summary_excerpt
    if preview.author is not None:
        payload["author"] = asdict(preview.author)
    if preview.worker is not None:
        payload["worker"] = worker_payload(asdict(preview.worker))
    return payload


def project_worker_links(
    result: dict, sessions: dict[str, BoardSessionState], project: str
) -> None:
    _session_link(result, sessions, project)
    if "worker" in result:
        _session_link(result["worker"], sessions, project)
