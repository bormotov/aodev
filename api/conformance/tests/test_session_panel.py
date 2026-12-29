"""Black-box conformance for session panel state and board change events."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from time import monotonic
from uuid import uuid4

import httpx
import pytest
from board_workflow import action_schema, finish_card, run_schema, take_card, workflow_url
from conftest import auth_headers
from test_user_input import assert_json, assert_problem

MERGE_PATCH = "application/merge-patch+json"
DEFAULT_SSE_TIMEOUT = httpx.Timeout(10, read=10)


@pytest.fixture
def panel_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "session-panel" not in info["capabilities"]:
            pytest.skip("implementation does not advertise session-panel")
        yield client


def create_session(client: httpx.Client, project_id: str | None = None) -> dict:
    body: dict[str, object] = {"backend_id": "stub"}
    if project_id is not None:
        body["project_id"] = project_id
    return assert_json(client.post("/sessions", json=body), 201, "session")


def panel_patch(client: httpx.Client, session_id: str, payload: dict) -> httpx.Response:
    return client.patch(
        f"/sessions/{session_id}", json=payload, headers={"Content-Type": MERGE_PATCH}
    )


def frames(response: httpx.Response) -> Iterator[tuple[str, str, dict]]:
    import json

    fields: dict[str, str] = {}
    data: list[str] = []
    for line in response.iter_lines():
        if not line:
            if data:
                yield fields["event"], fields.get("id", ""), json.loads("\n".join(data))
            fields.clear()
            data.clear()
            continue
        name, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if name == "data":
            data.append(value)
        elif name in {"event", "id"}:
            fields[name] = value


@contextmanager
def open_events(
    client: httpx.Client,
    path: str,
    *,
    last_event_id: str | None = None,
    timeout: httpx.Timeout = DEFAULT_SSE_TIMEOUT,
) -> Iterator[httpx.Response]:
    headers = {"Accept": "text/event-stream"}
    if last_event_id is not None:
        headers["Last-Event-ID"] = last_event_id
    with client.stream("GET", path, headers=headers, timeout=timeout) as response:
        assert response.status_code == 200, response.read()
        yield response


def next_event(response: httpx.Response, event_name: str) -> tuple[str, str, dict]:
    deadline = monotonic() + 20
    for event, event_id, data in frames(response):
        assert monotonic() < deadline, f"timed out waiting for {event_name}"
        if event == event_name:
            return event, event_id, data
    pytest.fail(f"stream closed before {event_name}")


def test_panel_defaults_reads_and_rejected_patches(panel_api: httpx.Client) -> None:
    client = panel_api
    session = create_session(client)
    assert session["panel"] == {"open": False, "tab": None}

    patched = assert_json(
        panel_patch(client, session["id"], {"panel": {"open": True, "tab": "board"}}),
        200,
        "session",
    )
    assert patched["panel"] == {"open": True, "tab": "board"}
    assert assert_json(client.get(f"/sessions/{session['id']}"), 200, "session")["panel"] == {
        "open": True,
        "tab": "board",
    }

    for invalid in (
        {"panel": {"open": True, "tab": "board", "extra": True}},
        {"panel": {"open": "yes", "tab": "board"}},
        {"panel": {"open": True}},
        {"panel": "board"},
    ):
        assert_problem(panel_patch(client, session["id"], invalid), 400, "validation_error")
    stored = assert_json(client.get(f"/sessions/{session['id']}"), 200, "session")
    assert stored["panel"] == {"open": True, "tab": "board"}


def test_board_change_events_reach_project_sessions(panel_api: httpx.Client) -> None:
    client = panel_api
    info = assert_json(client.get("/info"), 200, "info")
    if "project-kanban-board" not in info["capabilities"] or "active_workspace_id" not in info:
        pytest.skip("implementation does not advertise project boards")
    workspace = info["active_workspace_id"]
    collection = f"/workspaces/{workspace}/projects"
    first = assert_json(
        client.post(collection, json={"name": f"Panel {uuid4().hex}"}), 201, "project"
    )
    second = assert_json(
        client.post(collection, json={"name": f"Other {uuid4().hex}"}), 201, "project"
    )
    for project in (first, second):
        assert_json(
            client.patch(
                f"{collection}/{project['id']}",
                json={"board_enabled": True},
                headers={"Content-Type": MERGE_PATCH},
            ),
            200,
            "project",
        )
    session = create_session(client, first["id"])
    sibling = create_session(client, first["id"])
    other = create_session(client, second["id"])
    assert session["panel"] == {"open": False, "tab": None}

    board = f"{collection}/{first['id']}/board"
    with open_events(client, f"/sessions/{session['id']}/events") as live:
        card = assert_json(
            client.post(
                f"{board}/cards",
                json={"creation_id": uuid4().hex, "title": "Panel card"},
            ),
            201,
            "project_board_card",
        )
        event, event_id, data = next_event(live, "board.updated")
        assert data == {
            "type": "board.updated",
            "session_id": session["id"],
            "project_id": first["id"],
        }
        assert event_id

    card_path = f"{board}/cards/{card['id']}"
    with open_events(client, f"/sessions/{sibling['id']}/events") as sibling_live:
        receipt = assert_json(take_card(client, card_path), 200, action_schema(client, "take"))
        _, _, sibling_data = next_event(sibling_live, "board.updated")
        assert sibling_data["session_id"] == sibling["id"]

    with open_events(
        client,
        f"/sessions/{other['id']}/events",
        timeout=httpx.Timeout(10, read=2),
    ) as unrelated:
        worker_id = receipt.get("worker", {}).get("id", "missing")
        assert_json(finish_card(client, card_path, worker_id), 200, action_schema(client, "finish"))
        try:
            unrelated_frames = list(frames(unrelated))
        except httpx.ReadTimeout:
            unrelated_frames = []
        assert all(frame[0] != "board.updated" for frame in unrelated_frames)

    with open_events(
        client,
        f"/sessions/{session['id']}/events",
        last_event_id=event_id,
        timeout=httpx.Timeout(10, read=10),
    ) as replay:
        _, _, replayed = next_event(replay, "board.updated")
        assert replayed["project_id"] == first["id"]


def test_board_type_edit_and_run_emit_one_event(panel_api: httpx.Client) -> None:
    client = panel_api
    info = assert_json(client.get("/info"), 200, "info")
    capabilities = set(info["capabilities"])
    if "project-board-runs" not in capabilities:
        pytest.skip("implementation does not advertise project-board-runs")
    workspace = info["active_workspace_id"]
    collection = f"/workspaces/{workspace}/projects"
    project = assert_json(
        client.post(collection, json={"name": f"Panel runs {uuid4().hex}"}), 201, "project"
    )
    detail = f"{collection}/{project['id']}"
    card_session: dict | None = None
    run_session: str | None = None
    agent_id: str | None = None
    try:
        assert_json(
            client.patch(
                detail,
                json={"board_enabled": True},
                headers={"Content-Type": MERGE_PATCH},
            ),
            200,
            "project",
        )
        card_session = create_session(client, project["id"])
        board = f"{detail}/board"
        card = assert_json(
            client.post(
                f"{board}/cards",
                json={
                    "creation_id": uuid4().hex,
                    "title": "Type edit event",
                    "description": "Start this work",
                },
            ),
            201,
            "project_board_card",
        )
        card_path = f"{board}/cards/{card['id']}"

        with open_events(client, f"/sessions/{card_session['id']}/events") as live:
            assert_json(
                client.patch(
                    card_path,
                    json={"task_type": "bug"},
                    headers={"Content-Type": MERGE_PATCH},
                ),
                200,
                "project_board_card",
            )
            _, event_id, data = next_event(live, "board.updated")
            assert data["project_id"] == project["id"]
        with open_events(
            client,
            f"/sessions/{card_session['id']}/events",
            last_event_id=event_id,
            timeout=httpx.Timeout(10, read=0.3),
        ) as replay:
            try:
                duplicate = next_event(replay, "board.updated")
            except httpx.ReadTimeout:
                pass
            else:
                pytest.fail(f"card type edit emitted duplicate board event: {duplicate}")

        from test_agents import create_agent

        backends_response = client.get("/backends")
        assert backends_response.status_code == 200, backends_response.text
        backend_ids = [item["id"] for item in backends_response.json()["backends"]]
        assert backend_ids
        agent = create_agent(
            client, "conformance" if "conformance" in backend_ids else backend_ids[0]
        )
        agent_id = agent["id"]
        launch_body = {
            "launch_id": uuid4().hex,
            "task_type": "bug",
            "agent_id": agent_id,
        }
        with open_events(client, f"/sessions/{card_session['id']}/events") as live:
            started = assert_json(
                client.post(workflow_url(client, f"{card_path}/runs"), json=launch_body),
                201,
                run_schema(client),
            )
            run_session = started["session_id"]
            _, event_id, data = next_event(live, "board.updated")
            assert data["project_id"] == project["id"]
        replayed_launch = assert_json(
            client.post(workflow_url(client, f"{card_path}/runs"), json=launch_body),
            201,
            run_schema(client),
        )
        assert replayed_launch == started
        with open_events(
            client,
            f"/sessions/{card_session['id']}/events",
            last_event_id=event_id,
            timeout=httpx.Timeout(10, read=0.3),
        ) as replay:
            try:
                duplicate = next_event(replay, "board.updated")
            except httpx.ReadTimeout:
                pass
            else:
                pytest.fail(f"card run emitted duplicate board event: {duplicate}")
    finally:
        if run_session is not None:
            client.delete(f"/sessions/{run_session}")
        if card_session is not None:
            client.delete(f"/sessions/{card_session['id']}")
        client.delete(detail)
        if agent_id is not None:
            client.post(f"/agents/{agent_id}/archive")
