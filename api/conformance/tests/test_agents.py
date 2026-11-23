"""HTTP conformance for implementations advertising the agents capability."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import httpx
import jsonschema
import pytest
from conftest import auth_headers

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
MERGE_PATCH = {"Content-Type": "application/merge-patch+json"}


def assert_json(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    jsonschema.validate(body, json.loads((SCHEMAS / f"{schema}.json").read_text()))
    return body


def assert_problem(response: httpx.Response, status: int, code: str) -> None:
    assert response.headers["content-type"].split(";")[0] == "application/problem+json"
    problem = assert_json(response, status, "problem")
    assert (problem["status"], problem["code"]) == (status, code)


@pytest.fixture
def agents_client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "agents" not in info["capabilities"]:
            pytest.skip("implementation does not advertise agents")
        yield client


@pytest.fixture
def backend(agents_client: httpx.Client) -> dict:
    response = agents_client.get("/backends")
    assert response.status_code == 200, response.text
    backends = response.json()["backends"]
    assert backends
    return next((backend for backend in backends if backend["id"] == "conformance"), backends[0])


def create_agent(client: httpx.Client, backend_id: str, **config: object) -> dict:
    response = client.post(
        "/agents", json={"name": f"Agent {uuid4().hex}", "backend_id": backend_id, **config}
    )
    agent = assert_json(response, 201, "agent")
    assert response.headers["location"].endswith(f"/agents/{agent['id']}")
    return agent


def create_session(client: httpx.Client, **payload: object) -> dict:
    response = client.post("/sessions", json=payload)
    session = assert_json(response, 201, "session")
    assert response.headers["location"].endswith(f"/sessions/{session['id']}")
    return session


def list_agent_ids(client: httpx.Client, limit: int = 200) -> set[str]:
    params: dict[str, str | int] = {"limit": limit}
    seen: set[str] = set()
    cursors: set[str] = set()
    last_id = ""
    while True:
        page = assert_json(client.get("/agents", params=params), 200, "agent_page")
        ids = [agent["id"] for agent in page["items"]]
        assert len(ids) <= limit
        for agent_id in ids:
            assert agent_id > last_id
            seen.add(agent_id)
            last_id = agent_id
        cursor = page["next_cursor"]
        if cursor is None:
            return seen
        assert cursor not in cursors and ids
        cursors.add(cursor)
        params["cursor"] = cursor


def test_agent_lifecycle(agents_client: httpx.Client, backend: dict) -> None:
    client = agents_client
    agent = create_agent(client, backend["id"])
    path = f"/agents/{agent['id']}"
    assert (agent["model"], agent["system_prompt"], agent["max_steps"], agent["archived"]) == (
        None,
        "",
        100,
        False,
    )
    assert assert_json(client.get(path), 200, "agent") == agent

    patch = {"name": f"  Renamed {uuid4().hex}  ", "system_prompt": "Be concise.", "model": None}
    updated = assert_json(client.patch(path, json=patch, headers=MERGE_PATCH), 200, "agent")
    assert updated == {**agent, **patch, "name": patch["name"].strip()}

    archived = {**updated, "archived": True}
    assert assert_json(client.post(f"{path}/archive"), 200, "agent") == archived
    assert assert_json(client.post(f"{path}/archive"), 200, "agent") == archived
    assert assert_json(client.get(path), 200, "agent") == archived
    replacement = create_agent(client, backend["id"], name=archived["name"])
    assert replacement["id"] != agent["id"]
    assert {agent["id"], replacement["id"]} <= list_agent_ids(client, limit=1)


def test_agent_write_errors(agents_client: httpx.Client, backend: dict) -> None:
    client = agents_client
    first = create_agent(client, backend["id"])
    second = create_agent(client, backend["id"])
    first_path = f"/agents/{first['id']}"
    second_path = f"/agents/{second['id']}"
    existing = list_agent_ids(client)
    valid = {"name": f"Agent {uuid4().hex}", "backend_id": backend["id"]}

    for invalid in (
        {"name": "  "},
        {"max_steps": 0},
        {"max_steps": "8"},
        {"archived": True},
        {"backend_id": f"missing-{uuid4().hex}"},
        {"model": f"missing-{uuid4().hex}"},
    ):
        assert_problem(client.post("/agents", json={**valid, **invalid}), 400, "validation_error")
    assert_problem(
        client.post("/agents", json={**valid, "name": f" {first['name']} "}),
        409,
        "agent_name_conflict",
    )
    assert_problem(
        client.patch(second_path, json={"name": first["name"]}, headers=MERGE_PATCH),
        409,
        "agent_name_conflict",
    )
    assert_problem(
        client.patch(second_path, json={"archived": True}, headers=MERGE_PATCH),
        400,
        "validation_error",
    )
    assert assert_json(client.get(second_path), 200, "agent") == second
    assert list_agent_ids(client) == existing

    missing = f"/agents/missing-{uuid4().hex}"
    assert_problem(client.get(missing), 404, "agent_not_found")
    assert_problem(client.patch(missing, json={}, headers=MERGE_PATCH), 404, "agent_not_found")
    assert_problem(client.post(f"{missing}/archive"), 404, "agent_not_found")

    archived = assert_json(client.post(f"{first_path}/archive"), 200, "agent")
    assert_problem(
        client.patch(first_path, json={"system_prompt": "Change"}, headers=MERGE_PATCH),
        409,
        "agent_archived",
    )
    assert assert_json(client.get(first_path), 200, "agent") == archived


@pytest.mark.parametrize(
    ("operation", "method", "path"),
    [
        ("listAgents", "GET", "/agents"),
        ("createAgent", "POST", "/agents"),
        ("getAgent", "GET", "/agents/missing"),
        ("updateAgent", "PATCH", "/agents/missing"),
        ("archiveAgent", "POST", "/agents/missing/archive"),
    ],
)
def test_agent_operations_require_configured_bearer_auth(
    agents_client: httpx.Client, operation: str, method: str, path: str
) -> None:
    if not auth_headers():
        pytest.skip("CONFORMANCE_TOKEN is not configured")
    with httpx.Client(base_url=agents_client.base_url, timeout=10) as unauthenticated:
        response = unauthenticated.request(method, path)
    assert_problem(response, 401, "unauthorized")
    assert response.headers["www-authenticate"].lower().startswith("bearer"), operation


def test_existing_sessions_resolve_live_agent_configuration(
    agents_client: httpx.Client, backend: dict
) -> None:
    client = agents_client
    agent = create_agent(client, backend["id"], system_prompt="First prompt", max_steps=5)
    agent_id = agent["id"]
    first = create_session(client, agent_id=agent_id, title="First session")
    assert first["title"] == "First session"
    assert first["agent_id"] == agent_id
    assert {
        key: first["agent"][key] for key in ("backend_id", "system_prompt", "max_steps", "model")
    } == {
        "backend_id": backend["id"],
        "system_prompt": "First prompt",
        "max_steps": 5,
        "model": backend.get("model"),
    }

    path = f"/agents/{agent_id}"
    patch = {"system_prompt": "Second prompt", "max_steps": 3}
    assert_json(client.patch(path, json=patch, headers=MERGE_PATCH), 200, "agent")
    fetched = assert_json(client.get(f"/sessions/{first['id']}"), 200, "session")
    assert fetched["agent"] == {**first["agent"], **patch}
    second = create_session(client, agent_id=agent_id)
    assert second["agent_id"] == agent_id
    assert second["agent"] == {**first["agent"], **patch}

    assert_json(client.post(f"{path}/archive"), 200, "agent")
    fetched = assert_json(client.get(f"/sessions/{first['id']}"), 200, "session")
    assert fetched["agent"] == {**first["agent"], **patch}
    assert fetched["agent_id"] == agent_id
    sessions = client.get("/sessions", params={"agent_id": agent_id})
    assert sessions.status_code == 200, sessions.text
    assert {item["id"] for item in sessions.json()["items"]} == {first["id"], second["id"]}
    for item in sessions.json()["items"]:
        jsonschema.validate(item, json.loads((SCHEMAS / "session.json").read_text()))
        assert item["agent_id"] == agent_id

    assert_problem(client.post("/sessions", json={"agent_id": agent_id}), 409, "agent_archived")
    assert_problem(
        client.post("/sessions", json={"agent_id": f"missing-{uuid4().hex}"}),
        404,
        "agent_not_found",
    )


def test_mixed_session_requests_create_no_session(
    agents_client: httpx.Client, backend: dict
) -> None:
    client = agents_client
    agent = create_agent(client, backend["id"])
    for mixed in (
        {"backend_id": backend["id"]},
        {"system_prompt": ""},
        {"model": None},
        {"max_steps": 8},
    ):
        response = client.post("/sessions", json={"agent_id": agent["id"], **mixed})
        assert_problem(response, 400, "validation_error")
    sessions = client.get("/sessions", params={"agent_id": agent["id"]})
    assert sessions.status_code == 200, sessions.text
    assert sessions.json()["items"] == []


def test_archival_keeps_existing_turns_and_inline_creation(
    agents_client: httpx.Client, backend: dict
) -> None:
    # This scenario changes the implicit agent. Run it on a disposable conformance server.
    if backend["id"] != "conformance":
        pytest.skip("requires the deterministic conformance backend")
    client = agents_client
    first = create_session(client, backend_id=backend["id"], model=backend.get("model"))
    original_id = first["agent_id"]
    assert_json(client.post(f"/agents/{original_id}/archive"), 200, "agent")

    path = f"/sessions/{first['id']}/turns"
    turn = assert_json(client.post(path, json={"text": "Hello after archive"}), 202, "turn")
    events = client.get(f"{path}/{turn['id']}/events")
    assert events.status_code == 200, events.text
    assert "event: turn.finished" in events.text

    successor = create_session(client, backend_id=backend["id"])
    assert successor["agent_id"] != original_id
    assert successor["agent"] == first["agent"]
