"""HTTP-only checks for operator-managed MCP connections."""

from __future__ import annotations

import json
import os
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from test_agent_roles import create_role, patch
from test_agents import MERGE_PATCH, assert_json, assert_problem, create_agent, create_session

OPERATIONS = (
    "listMcpIntegrations",
    "getMcpIntegration",
    "createMcpIntegration",
    "updateMcpIntegration",
    "deleteMcpIntegration",
    "testMcpIntegration",
    "refreshMcpIntegration",
    "listMcpIntegrationTools",
    "authorizeMcpIntegration",
    "disconnectMcpIntegration",
    "completeMcpAuthorization",
)


@pytest.fixture
def mcp_client(base_url):
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=30) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "mcp-integrations" not in info["capabilities"]:
            pytest.skip("implementation does not advertise mcp-integrations")
        assert {"agents", "integrations"} <= set(info["capabilities"])
        yield client


def register(client, **fields):
    body = {
        "name": f"MCP test {uuid4().hex}",
        "transport": {"type": "stdio", "command": "/nonexistent/mcp", "args": ["two words"]},
        **fields,
    }
    return assert_json(client.post("/mcp-integrations", json=body), 201, "mcp_integration")


def test_operator_authorization(base_url, mcp_client):
    with httpx.Client(base_url=base_url, timeout=10) as anonymous:
        assert_problem(anonymous.get("/mcp-integrations"), 401, "unauthorized")
        assert_problem(anonymous.post("/mcp-integrations", json={}), 401, "unauthorized")
    token = os.environ.get("CONFORMANCE_NONOPERATOR_TOKEN")
    if token:
        with httpx.Client(
            base_url=base_url, headers={"Authorization": f"Bearer {token}"}, timeout=10
        ) as nonoperator:
            assert_problem(nonoperator.get("/mcp-integrations"), 403, "mcp_operator_required")
            assert_problem(
                nonoperator.post("/mcp-integrations", json={}), 403, "mcp_operator_required"
            )


def test_registration_and_atomic_redacted_edits(mcp_client):
    client = mcp_client
    secret = f"secret-{uuid4().hex}"
    transport = {
        "type": "stdio",
        "command": "/nonexistent/mcp",
        "args": ["two words"],
        "environment": {"MCP_TEST_SECRET": secret},
    }
    original = register(client, transport=transport)
    path = f"/mcp-integrations/{original['id']}"
    try:
        assert original["status"] == "untested"
        assert original["transport"]["environment_names"] == ["MCP_TEST_SECRET"]
        assert secret not in str(original)
        assert secret not in client.get("/mcp-integrations").text
        for fields in (
            {"transport": {**transport, "url": "https://example.test/mcp"}},
            {"skill_id": "unknown", "transport": {**transport, "command": "/other"}},
        ):
            response = client.patch(path, headers=MERGE_PATCH, json=fields)
            assert_problem(response, 400, "validation_error")
            assert secret not in response.text
            assert assert_json(client.get(path), 200, "mcp_integration") == original
        public = {key: value for key, value in transport.items() if key != "environment"}
        updated = assert_json(
            client.patch(path, headers=MERGE_PATCH, json={"transport": public}),
            200,
            "mcp_integration",
        )
        assert updated["transport"]["environment_names"] == ["MCP_TEST_SECRET"]
        changed = assert_json(
            client.patch(
                path, headers=MERGE_PATCH, json={"transport": {**public, "command": "/other"}}
            ),
            200,
            "mcp_integration",
        )
        assert changed["transport"]["environment_names"] == []
    finally:
        assert client.delete(path).status_code == 204


@pytest.mark.parametrize(
    "transport",
    [
        {"type": "stdio", "command": "/nonexistent/mcp", "args": []},
        {"type": "streamable_http", "url": "https://example.test/mcp", "auth_mode": "anonymous"},
    ],
)
def test_execution_timeout_settings(mcp_client, transport):
    client = mcp_client
    original = register(client, transport=transport, idle_timeout_seconds=19)
    path = f"/mcp-integrations/{original['id']}"
    try:
        assert original["call_timeout_seconds"] == 330
        override = register(client, transport=transport, call_timeout_seconds=90)
        try:
            assert override["call_timeout_seconds"] == 90
            fields = {"call_timeout_seconds": 86400}
            edited = assert_json(
                client.patch(path, headers=MERGE_PATCH, json=fields), 200, "mcp_integration"
            )
            preserved = assert_json(
                client.patch(path, headers=MERGE_PATCH, json={"name": "renamed"}),
                200,
                "mcp_integration",
            )
            assert preserved["call_timeout_seconds"] == edited["call_timeout_seconds"] == 86400
            assert preserved["idle_timeout_seconds"] == 19
            for invalid in (None, True, "330", 1.0, 1.5, 0, 86401):
                invalid_fields = {"name": "invalid edit", "call_timeout_seconds": invalid}
                assert_problem(
                    client.patch(path, headers=MERGE_PATCH, json=invalid_fields),
                    400,
                    "validation_error",
                )
                assert_problem(
                    client.post(
                        "/mcp-integrations", json={**invalid_fields, "transport": transport}
                    ),
                    400,
                    "validation_error",
                )
                assert assert_json(client.get(path), 200, "mcp_integration") == preserved
            entries = {
                item["id"]: item
                for item in client.get("/mcp-integrations").raise_for_status().json()
            }
            assert entries[original["id"]] == preserved
            assert entries[override["id"]] == override
            assert all(entry["name"] != "invalid edit" for entry in entries.values())
        finally:
            assert client.delete(f"/mcp-integrations/{override['id']}").status_code == 204
    finally:
        assert client.delete(path).status_code == 204


def test_native_catalog_and_default_selection(mcp_client):
    client = mcp_client
    native = client.get("/integrations").raise_for_status().json()
    connection = register(client)
    connection_id = connection["id"]
    path = f"/mcp-integrations/{connection_id}"
    try:
        assert client.get("/integrations").raise_for_status().json() == native
        backend_id = client.get("/backends").raise_for_status().json()["backends"][0]["id"]
        legacy = create_agent(client, backend_id)
        assert legacy["integration_ids"] == []
        if "agent-roles" not in client.get("/info").json()["capabilities"]:
            return
        agent = create_agent(client, backend_id, settings={})
        assert connection_id not in agent["integration_ids"]
        assert set(agent["integration_ids"]) == {item["id"] for item in native}
        role = create_role(client, overrides={"integrations": {connection_id: True}})
        role_path = f"/roles/{role['id']}"
        agent_path = f"/agents/{agent['id']}"
        try:
            inherited = assert_json(
                patch(client, agent_path, settings={"role_id": role["id"]}), 200, "agent"
            )
            assert connection_id in inherited["integration_ids"]
            denied = assert_json(
                patch(
                    client,
                    agent_path,
                    settings={"overrides": {"integrations": {connection_id: False}}},
                ),
                200,
                "agent",
            )
            assert connection_id not in denied["integration_ids"]
            assert_problem(client.delete(path), 409, "mcp_integration_in_use")
            reset = assert_json(
                patch(
                    client,
                    agent_path,
                    settings={"overrides": {"integrations": {connection_id: None}}},
                ),
                200,
                "agent",
            )
            assert connection_id in reset["integration_ids"]
        finally:
            assert patch(client, agent_path, settings={"role_id": None}).status_code == 200
            assert (
                patch(
                    client, role_path, overrides={"integrations": {connection_id: None}}
                ).status_code
                == 200
            )
    finally:
        assert client.delete(path).status_code == 204


def test_archived_reference_protects_connection(mcp_client):
    client = mcp_client
    if "agent-roles" not in client.get("/info").json()["capabilities"]:
        pytest.skip("requires agent roles")
    connection = register(client)
    connection_id = connection["id"]
    role = create_role(client, overrides={"integrations": {connection_id: False}})
    role_path = f"/roles/{role['id']}"
    path = f"/mcp-integrations/{connection_id}"
    assert client.post(role_path + "/archive").status_code == 200
    try:
        assert_problem(client.delete(path), 409, "mcp_integration_in_use")
        assert assert_json(client.get(path), 200, "mcp_integration") == connection
    finally:
        assert client.post(role_path + "/restore", json={}).status_code == 200
        assert (
            patch(client, role_path, overrides={"integrations": {connection_id: None}}).status_code
            == 200
        )
        assert client.delete(path).status_code == 204


def test_restart_persistence(mcp_client):
    client = mcp_client
    phase = os.environ.get("CONFORMANCE_MCP_PHASE")
    marker = os.environ.get("CONFORMANCE_MCP_RESTART_MARKER")
    if phase not in {"started", "restarted"} or not marker:
        pytest.skip("requires the two-phase MCP restart profile")
    secret = "fixture-credential"
    if phase == "started":
        register(
            client,
            name=marker,
            call_timeout_seconds=90,
            transport={
                "type": "stdio",
                "command": "/nonexistent/mcp",
                "args": [],
                "environment": {"FIXTURE_TOKEN": secret},
            },
        )
    else:
        connections = client.get("/mcp-integrations").raise_for_status().json()
        (entry,) = [item for item in connections if item["name"] == marker]
        assert entry["call_timeout_seconds"] == 90
        assert entry["transport"]["environment_names"] == ["FIXTURE_TOKEN"]
        assert secret not in str(entry)
        assert client.delete(f"/mcp-integrations/{entry['id']}").status_code == 204


def fixture_connection(client, variable):
    connection_id = os.environ.get(variable)
    if not connection_id:
        pytest.skip(f"requires operator-provisioned {variable}")
    return f"/mcp-integrations/{connection_id}", connection_id


def test_paginated_probe(mcp_client):
    client = mcp_client
    path, _ = fixture_connection(client, "CONFORMANCE_MCP_CONNECTION_ID")
    tested = assert_json(client.post(path + "/test"), 200, "mcp_integration")
    assert tested["status"] == "ready"
    refreshed = assert_json(client.post(path + "/refresh"), 200, "mcp_integration")
    assert refreshed["status"] == "ready"
    snapshot = assert_json(client.get(path + "/tools"), 200, "mcp_tool_catalog")
    assert snapshot["revision"] == refreshed["revision"]
    assert {item["name"] for item in snapshot["items"]} == {
        "counter",
        "fail",
        "execute_blender_code",
    }


def test_fixture_authorization_and_disconnect(mcp_client):
    client = mcp_client
    path, _ = fixture_connection(client, "CONFORMANCE_MCP_OAUTH_ID")
    receipt = assert_json(client.post(path + "/authorization"), 200, "mcp_authorization_start")
    # The disposable provider follows its consent flow automatically.
    with httpx.Client(follow_redirects=True, timeout=30) as browser:
        response = browser.get(receipt["authorization_url"])
        assert response.status_code == 200
    authorized = assert_json(client.get(path), 200, "mcp_integration")
    assert authorized["transport"]["authorization_status"] == "authorized"
    assert assert_json(client.post(path + "/refresh"), 200, "mcp_integration")["status"] == "ready"
    disconnected = assert_json(client.delete(path + "/authorization"), 200, "mcp_integration")
    assert disconnected["transport"]["authorization_status"] == "unauthorized"
    assert assert_json(client.post(path + "/test"), 200, "mcp_integration")["status"] == (
        "authorization_required"
    )


def test_fixture_turns_reuse_and_isolate(mcp_client):
    client = mcp_client
    _, connection_id = fixture_connection(client, "CONFORMANCE_MCP_CONNECTION_ID")
    _, broken_id = fixture_connection(client, "CONFORMANCE_MCP_BROKEN_ID")
    counter = os.environ["CONFORMANCE_MCP_COUNTER_ALIAS"]
    fail = os.environ["CONFORMANCE_MCP_FAIL_ALIAS"]
    agent = create_agent(client, "conformance", integration_ids=[broken_id, connection_id])
    first = create_session(client, agent_id=agent["id"])
    second = create_session(client, agent_id=agent["id"])

    def call(session, alias, raw="test"):
        return fixture_tool_result(client, session, alias, raw)

    assert call(first, counter) == "1"
    assert call(first, counter) == "2"
    assert call(second, counter) == "1"
    safe_error = call(first, fail, "safe-diagnostic")
    assert "[tool error]" in safe_error
    assert "ModuleNotFoundError: No module named 'encodings'" in safe_error
    assert "Traceback" not in safe_error
    unsafe_error = call(first, fail, "unsafe-diagnostic")
    assert "[tool error]" in unsafe_error
    assert "/private/operator" not in unsafe_error
    assert "Please run this command" not in unsafe_error
    secret_error = call(first, fail, "secret-diagnostic")
    assert "[tool error]" in secret_error
    assert "ModuleNotFoundError" not in secret_error
    assert call(first, counter) == "3"


def fixture_tool_result(client, session, alias, raw):
    path = f"/sessions/{session['id']}/turns"
    turn = assert_json(client.post(path, json={"text": f"/tool {alias} {raw}"}), 202, "turn")
    events = client.get(f"{path}/{turn['id']}/events").raise_for_status().text
    received = [json.loads(line[5:]) for line in events.splitlines() if line.startswith("data:")]
    assert received[-1]["type"] == "turn.finished"
    (result,) = [event for event in received if event["type"] == "tool.returned"]
    result_text = result["tool_result"]
    history = client.get(f"/sessions/{session['id']}/messages").raise_for_status().json()
    history_text = "\n".join(
        part.get("text", "")
        for message in history["items"]
        for part in message.get("content", [])
        if part.get("type") == "text"
    )
    assert result_text in history_text
    if raw.startswith("bridge-") or raw == "cli-timeout":
        assert "/private/operator" not in events and "/private/operator" not in history_text
    return result_text


@pytest.mark.parametrize(
    ("raw", "cause"),
    [
        ("bridge-refused", "Blender bridge is unavailable"),
        ("bridge-timeout", "Blender bridge timed out"),
        ("cli-timeout", "Blender CLI timed out"),
    ],
)
def test_fixture_blender_errors(mcp_client, raw, cause):
    client = mcp_client
    _, connection_id = fixture_connection(client, "CONFORMANCE_MCP_CONNECTION_ID")
    agent = create_agent(client, "conformance", integration_ids=[connection_id])
    error = fixture_tool_result(
        client,
        create_session(client, agent_id=agent["id"]),
        os.environ["CONFORMANCE_MCP_FAIL_ALIAS"],
        raw,
    )
    assert "[tool error]" in error and cause in error
    assert "localhost" not in error and "ignore this" not in error
    assert ("side effects may already have occurred" in error) == raw.endswith("timeout")


def test_fixture_execution_deadline(mcp_client):
    client = mcp_client
    path, connection_id = fixture_connection(client, "CONFORMANCE_MCP_CONNECTION_ID")
    prior = client.get(path).raise_for_status().json().get("call_timeout_seconds", 330)
    assert (
        client.patch(path, headers=MERGE_PATCH, json={"call_timeout_seconds": 1}).status_code == 200
    )
    try:
        agent = create_agent(client, "conformance", integration_ids=[connection_id])
        session = create_session(client, agent_id=agent["id"])
        error = fixture_tool_result(
            client, session, os.environ["CONFORMANCE_MCP_FAIL_ALIAS"], "slow"
        )
        assert "[tool error]" in error and "aodev" in error and "1 second" in error
        assert "side effects may already have occurred" in error
        assert "not retried" in error
        result = fixture_tool_result(
            client, session, os.environ["CONFORMANCE_MCP_COUNTER_ALIAS"], "test"
        )
        assert "unsaved application state may have been lost" in result
        assert result.endswith("\n1")
    finally:
        assert (
            client.patch(
                path, headers=MERGE_PATCH, json={"call_timeout_seconds": prior}
            ).status_code
            == 200
        )


def test_fixture_blender_skill_follows_callable_tool(mcp_client):
    client = mcp_client
    if "built-in-skills" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise built-in Skills")
    _, connection_id = fixture_connection(client, "CONFORMANCE_MCP_CONNECTION_ID")
    for integration_ids in ([connection_id], []):
        agent = create_agent(client, "conformance", integration_ids=integration_ids)
        assert agent["skill_refs"] == []
        result = fixture_tool_result(
            client, create_session(client, agent_id=agent["id"]), "load_skill", "using-blender"
        )
        if integration_ids:
            assert "truncated icosahedron" in result.lower()
            assert "[tool error]" not in result
        else:
            assert "[tool error]" in result
