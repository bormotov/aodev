"""Board workflow negotiation using public discovery."""

from uuid import uuid4

import httpx
from conftest import v2_url
from test_user_input import assert_json

CAPABILITY = "task-result-history"


def has_task_result_history(client: httpx.Client) -> bool:
    return CAPABILITY in client.get("/info").raise_for_status().json()["capabilities"]


def workflow_url(client: httpx.Client, path: str) -> str | httpx.URL:
    return v2_url(client, path) if has_task_result_history(client) else path


def run_schema(client: httpx.Client) -> str:
    if has_task_result_history(client):
        return "project_board_card_run_v2"
    return "project_board_card_run"


def take_card(client: httpx.Client, card: str) -> httpx.Response:
    path = workflow_url(client, f"{card}/take")
    if isinstance(path, httpx.URL):
        return client.post(path, json={"request_id": uuid4().hex})
    return client.post(path)


def finish_card(client: httpx.Client, card: str, worker_id: str = "missing") -> httpx.Response:
    path = workflow_url(client, f"{card}/finish")
    if isinstance(path, httpx.URL):
        return client.post(
            path,
            json={"request_id": uuid4().hex, "worker_id": worker_id, "summary": "Work complete."},
        )
    return client.post(path)


def action_schema(client: httpx.Client, action: str) -> str:
    if has_task_result_history(client):
        return f"project_board_{action}_receipt"
    return "project_board_card"


def assert_scenario_history(
    client: httpx.Client, card: str, run: dict, status: str, document_id: str | None = None
) -> None:
    """Check task history against the independently read scenario state."""
    if not has_task_result_history(client):
        return
    page = assert_json(client.get(f"{card}/results"), 200, "project_board_card_result_page")
    entries = [item for item in page["items"] if item.get("launch_id") == run["launch_id"]]
    current = assert_json(client.get(card), 200, "project_board_card")
    active = {worker["id"] for worker in current["active_workers"]}
    if status == "running":
        assert not entries
        assert run["worker_id"] in active
        return
    [entry] = entries
    assert entry["worker"]["id"] == run["worker_id"]
    assert entry["outcome"] == status and entry["summary"].strip()
    assert run["worker_id"] not in active
    if document_id is None:
        assert "document" not in entry
    else:
        assert entry["document"] == {"id": document_id, "kind": run["task_type"]}
        assert entry["id"] == document_id
