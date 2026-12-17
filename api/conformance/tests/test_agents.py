"""HTTP conformance for implementations advertising the agents capability."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_user_input import SCHEMAS as SCHEMAS
from test_user_input import validator

MEMORY_PERMISSIONS = {"memory_read", "memory_add", "memory_update", "memory_delete"}
MERGE_PATCH = {"Content-Type": "application/merge-patch+json"}


def assert_json(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    validator(schema).validate(body)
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
        settings_write_url(client, "/agents"),
        json={"name": f"Agent {uuid4().hex}", "backend_id": backend_id, **config},
    )
    agent = assert_json(response, 201, "agent")
    assert response.headers["location"].endswith(f"/v1/agents/{agent['id']}")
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
    updated = assert_json(
        client.patch(settings_write_url(client, path), json=patch, headers=MERGE_PATCH),
        200,
        "agent",
    )
    assert updated == {**agent, **patch, "name": patch["name"].strip()}

    archived = {**updated, "archived": True}
    assert assert_json(client.post(f"{path}/archive"), 200, "agent") == archived
    assert assert_json(client.post(f"{path}/archive"), 200, "agent") == archived
    assert assert_json(client.get(path), 200, "agent") == archived
    replacement = create_agent(client, backend["id"], name=archived["name"])
    assert replacement["id"] != agent["id"]
    assert {agent["id"], replacement["id"]} <= list_agent_ids(client, limit=1)


@pytest.fixture
def active_workspace_id(agents_client: httpx.Client) -> str | None:
    info = assert_json(agents_client.get("/info"), 200, "info")
    if "agent-scope" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agent-scope")
    return info["active_workspace_id"]


def test_agent_scope_defaults_and_invalid_writes(
    agents_client: httpx.Client, backend: dict, active_workspace_id: str | None
) -> None:
    client = agents_client
    agent = create_agent(client, backend["id"])
    path = f"/agents/{agent['id']}"
    assert agent["workspace_id"] is None
    assert assert_json(client.get(path), 200, "agent") == agent
    assert agent["id"] in list_agent_ids(client)
    assert create_session(client, agent_id=agent["id"])["agent_id"] == agent["id"]
    assert create_agent(client, backend["id"], workspace_id=None)["workspace_id"] is None

    other_workspace = f"other-{uuid4().hex}"
    assert other_workspace != active_workspace_id
    existing = list_agent_ids(client)
    valid_create = {"name": f"Agent {uuid4().hex}", "backend_id": backend["id"]}
    for invalid in ("", 42, other_workspace):
        for response in (
            client.post(
                settings_write_url(client, "/agents"),
                json={**valid_create, "workspace_id": invalid},
            ),
            client.patch(
                settings_write_url(client, path),
                json={"workspace_id": invalid, "max_steps": 4},
                headers=MERGE_PATCH,
            ),
        ):
            assert_problem(response, 400, "validation_error")
            assert "workspace_id" in response.json()["errors"]
    assert assert_json(client.get(path), 200, "agent") == agent
    assert list_agent_ids(client) == existing


def test_workspace_agent_scope_lifecycle(
    agents_client: httpx.Client, backend: dict, active_workspace_id: str | None
) -> None:
    if active_workspace_id is None:
        pytest.skip("target has no active workspace")
    client = agents_client
    agent = create_agent(client, backend["id"], workspace_id=active_workspace_id)
    agent_id = agent["id"]
    path = f"/agents/{agent_id}"
    assert agent["workspace_id"] == active_workspace_id
    assert assert_json(client.get(path), 200, "agent") == agent
    assert agent_id in list_agent_ids(client)
    assert create_session(client, agent_id=agent_id)["agent_id"] == agent_id

    patch = {"max_steps": 4}
    retained = assert_json(
        client.patch(settings_write_url(client, path), json=patch, headers=MERGE_PATCH),
        200,
        "agent",
    )
    assert retained == {**agent, **patch}
    scope = {"workspace_id": None}
    cleared = assert_json(
        client.patch(settings_write_url(client, path), json=scope, headers=MERGE_PATCH),
        200,
        "agent",
    )
    assert {key: value for key, value in cleared.items() if key != "settings"} == {
        key: value for key, value in {**retained, **scope}.items() if key != "settings"
    }
    if "settings" in retained:
        assert cleared["settings"]["defaults"]["workspace_id"] is None
        assert cleared["settings"]["effective"]["access_scope"] == "everywhere"
        assert cleared["settings"]["overrides"] == retained["settings"]["overrides"]
    scope = {"workspace_id": active_workspace_id}
    rebound = assert_json(
        client.patch(settings_write_url(client, path), json=scope, headers=MERGE_PATCH),
        200,
        "agent",
    )
    assert rebound == retained
    archived = assert_json(client.post(f"{path}/archive"), 200, "agent")
    assert archived == {**rebound, "archived": True}
    assert agent_id in list_agent_ids(client)
    assert_problem(client.post("/sessions", json={"agent_id": agent_id}), 409, "agent_archived")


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
        assert_problem(
            client.post(settings_write_url(client, "/agents"), json={**valid, **invalid}),
            400,
            "validation_error",
        )
    assert_problem(
        client.post(
            settings_write_url(client, "/agents"), json={**valid, "name": f" {first['name']} "}
        ),
        409,
        "agent_name_conflict",
    )
    assert_problem(
        client.patch(
            settings_write_url(client, second_path),
            json={"name": first["name"]},
            headers=MERGE_PATCH,
        ),
        409,
        "agent_name_conflict",
    )
    assert_problem(
        client.patch(
            settings_write_url(client, second_path), json={"archived": True}, headers=MERGE_PATCH
        ),
        400,
        "validation_error",
    )
    assert assert_json(client.get(second_path), 200, "agent") == second
    assert list_agent_ids(client) == existing

    missing = f"/agents/missing-{uuid4().hex}"
    assert_problem(client.get(missing), 404, "agent_not_found")
    assert_problem(
        client.patch(settings_write_url(client, missing), json={}, headers=MERGE_PATCH),
        404,
        "agent_not_found",
    )
    assert_problem(client.post(f"{missing}/archive"), 404, "agent_not_found")

    archived = assert_json(client.post(f"{first_path}/archive"), 200, "agent")
    assert_problem(
        client.patch(
            settings_write_url(client, first_path),
            json={"system_prompt": "Change"},
            headers=MERGE_PATCH,
        ),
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
        url = (
            settings_write_url(agents_client, path)
            if operation in ("createAgent", "updateAgent")
            else path
        )
        response = unauthenticated.request(method, url)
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
    assert_json(
        client.patch(settings_write_url(client, path), json=patch, headers=MERGE_PATCH),
        200,
        "agent",
    )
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
        validator("session").validate(item)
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


@pytest.fixture
def memory_tools_client(agents_client: httpx.Client) -> httpx.Client:
    info = assert_json(agents_client.get("/info"), 200, "info")
    if "agent-memory-tools" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agent-memory-tools")
    return agents_client


def test_agent_memory_tool_selection(memory_tools_client: httpx.Client, backend: dict) -> None:
    client = memory_tools_client
    agent = create_agent(client, backend["id"])
    if "memory-permissions-v2" in client.get("/info").raise_for_status().json()["capabilities"]:
        assert set(agent["memory_tools"]) == MEMORY_PERMISSIONS
    else:
        assert agent["memory_tools"] == []
    tools = ["memory_read"]
    second = create_agent(client, backend["id"], memory_tools=tools)
    assert second["memory_tools"] == tools
    path = f"/agents/{agent['id']}"

    for patch, expected in (
        ({"memory_tools": tools}, tools),
        ({"max_steps": 4}, tools),
        ({"memory_tools": []}, []),
    ):
        updated = assert_json(
            client.patch(settings_write_url(client, path), json=patch, headers=MERGE_PATCH),
            200,
            "agent",
        )
        assert updated["memory_tools"] == expected
        assert assert_json(client.get(path), 200, "agent") == updated

    params: dict[str, str | int] = {"limit": 2}
    listed = {}
    while True:
        page = assert_json(client.get("/agents", params=params), 200, "agent_page")
        listed.update(
            (item["id"], item["memory_tools"])
            for item in page["items"]
            if item["id"] in {agent["id"], second["id"]}
        )
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    assert listed == {agent["id"]: [], second["id"]: tools}


def test_invalid_agent_memory_tools_are_atomic(
    memory_tools_client: httpx.Client, backend: dict
) -> None:
    client = memory_tools_client
    agent = create_agent(client, backend["id"], memory_tools=["memory_read"])
    path = f"/agents/{agent['id']}"
    existing = list_agent_ids(client)
    valid = {"name": f"Agent {uuid4().hex}", "backend_id": backend["id"]}

    for invalid in (None, "memory_read", ["echo"], ["memory_read", "memory_read"], [1]):
        assert_problem(
            client.post(
                settings_write_url(client, "/agents"), json={**valid, "memory_tools": invalid}
            ),
            400,
            "validation_error",
        )
        assert_problem(
            client.patch(
                settings_write_url(client, path),
                json={"memory_tools": invalid, "max_steps": 4},
                headers=MERGE_PATCH,
            ),
            400,
            "validation_error",
        )
    assert assert_json(client.get(path), 200, "agent") == agent
    assert list_agent_ids(client) == existing


def test_agent_memory_save_override(agents_client: httpx.Client, backend: dict) -> None:
    client = agents_client
    info = assert_json(client.get("/info"), 200, "info")
    if "agent-memory-save-events" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agent-memory-save-events")

    field = "memory_save_on_events"
    inherited = create_agent(client, backend["id"])
    explicit = create_agent(client, backend["id"], memory_save_on_events=True)
    assert inherited[field] is None
    assert explicit[field] is True
    path = f"/agents/{explicit['id']}"

    for patch, expected in (
        ({field: False}, False),
        ({"max_steps": 4}, False),
        ({field: None}, None),
    ):
        updated = assert_json(
            client.patch(settings_write_url(client, path), json=patch, headers=MERGE_PATCH),
            200,
            "agent",
        )
        assert updated[field] is expected
        assert assert_json(client.get(path), 200, "agent") == updated

    existing = list_agent_ids(client)
    payload = {"name": f"Agent {uuid4().hex}", "backend_id": backend["id"]}
    for invalid in ("true", 1, []):
        assert_problem(
            client.post(settings_write_url(client, "/agents"), json={**payload, field: invalid}),
            400,
            "validation_error",
        )
        assert_problem(
            client.patch(
                settings_write_url(client, path),
                json={field: invalid, "max_steps": 5},
                headers=MERGE_PATCH,
            ),
            400,
            "validation_error",
        )
    assert assert_json(client.get(path), 200, "agent") == updated
    assert list_agent_ids(client) == existing

    params: dict[str, str | int] = {"limit": 2}
    listed = {}
    while True:
        page = assert_json(client.get("/agents", params=params), 200, "agent_page")
        listed.update(
            (item["id"], item[field])
            for item in page["items"]
            if item["id"] in {inherited["id"], explicit["id"]}
        )
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    assert listed == {inherited["id"]: None, explicit["id"]: None}


def test_agent_system_information_opt_in(agents_client: httpx.Client, backend: dict) -> None:
    client = agents_client
    info = assert_json(client.get("/info"), 200, "info")
    if "agent-system-information" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agent-system-information")

    field = "system_information_enabled"
    default = create_agent(client, backend["id"])
    enabled = create_agent(client, backend["id"], system_information_enabled=True)
    assert default[field] is False
    assert enabled[field] is True
    path = f"/agents/{enabled['id']}"

    updated = assert_json(
        client.patch(settings_write_url(client, path), json={"max_steps": 4}, headers=MERGE_PATCH),
        200,
        "agent",
    )
    assert updated[field] is True
    updated = assert_json(
        client.patch(settings_write_url(client, path), json={field: False}, headers=MERGE_PATCH),
        200,
        "agent",
    )
    assert updated[field] is False
    assert assert_json(client.get(path), 200, "agent") == updated

    existing = list_agent_ids(client)
    payload = {"name": f"Agent {uuid4().hex}", "backend_id": backend["id"]}
    for invalid in (None, "true", 1, []):
        assert_problem(
            client.post(settings_write_url(client, "/agents"), json={**payload, field: invalid}),
            400,
            "validation_error",
        )
        assert_problem(
            client.patch(
                settings_write_url(client, path),
                json={field: invalid, "max_steps": 5},
                headers=MERGE_PATCH,
            ),
            400,
            "validation_error",
        )
    assert assert_json(client.get(path), 200, "agent") == updated
    assert list_agent_ids(client) == existing
