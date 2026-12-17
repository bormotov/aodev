"""Black-box coverage for the deterministic integration in a conformance deployment."""

from __future__ import annotations

import json
from uuid import uuid4

import httpx
import jsonschema
import pytest
from conftest import auth_headers, settings_write_url
from test_agents import MERGE_PATCH, SCHEMAS, assert_json, assert_problem, create_agent

OPERATIONS = ("listIntegrations", "getIntegration", "updateIntegration")


@pytest.fixture
def integration_client(base_url: str):
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        if "integrations" not in assert_json(client.get("/info"), 200, "info")["capabilities"]:
            pytest.skip("implementation does not advertise integrations")
        yield client


@pytest.fixture
def connection(integration_client):
    response = integration_client.get("/integrations")
    assert response.status_code == 200
    entries = response.json()
    schema = json.loads((SCHEMAS / "integration.json").read_text())
    for entry in entries:
        jsonschema.validate(entry, schema)
        assert (
            assert_json(integration_client.get(f"/integrations/{entry['id']}"), 200, "integration")
            == entry
        )
    connection = next((entry for entry in entries if entry["id"] == "conformance"), None)
    if connection is None:
        pytest.skip("requires the deterministic integration")
    return connection


def test_integration_authorization(base_url, integration_client, connection):
    if not auth_headers():
        pytest.skip("requires an authenticated server")
    path = f"/integrations/{connection['id']}"
    with httpx.Client(base_url=base_url, timeout=10) as client:
        for response in (
            client.get("/integrations"),
            client.get(path),
            client.patch(path, json={}, headers=MERGE_PATCH),
        ):
            assert_problem(response, 401, "unauthorized")
            assert response.headers["www-authenticate"].startswith("Bearer")


def test_connection_updates(integration_client, connection):
    client = integration_client
    path = f"/integrations/{connection['id']}"
    skill = assert_json(
        client.post(
            "/skills",
            json={
                "name": f"Integration {uuid4().hex}",
                "description": "Integration test",
                "body": "Test.",
            },
        ),
        201,
        "skill",
    )
    key = f"example-{uuid4().hex}"

    def patch(**fields):
        response = client.patch(path, json=fields, headers=MERGE_PATCH)
        assert key not in response.text
        return assert_json(response, 200, "integration")

    try:
        assert patch(api_key=None)["status"] == "needs_api_key"
        written = patch(skill_body="Follow the provider docs.")
        assert written["skill_id"] and written["skill_body"] == "Follow the provider docs."
        detail = assert_json(client.get(path), 200, "integration")
        assert detail["skill_body"] == "Follow the provider docs."
        assert_problem(
            client.patch(path, json={"skill_body": "x", "skill_id": None}, headers=MERGE_PATCH),
            400,
            "validation_error",
        )
        assert patch(skill_body="  ")["skill_id"] is None
        expected = patch(
            endpoint="https://integration.example/api", skill_id=skill["id"], api_key=key
        )
        assert expected["status"] == "ready" and expected["has_api_key"]
        assert expected["skill_id"] == skill["id"]
        assert patch(endpoint="https://integration.example/other")["has_api_key"]
        assert_problem(client.delete(f"/skills/{skill['id']}"), 409, "skill_in_use")

        for invalid in ({"endpoint": "http://example.test"}, {"skill_id": "unknown"}):
            response = client.patch(path, json={**invalid, "api_key": key}, headers=MERGE_PATCH)
            assert_problem(response, 400, "validation_error")
            assert key not in response.text
        response = client.get(path)
        assert key not in response.text
        assert assert_json(response, 200, "integration") == {
            **expected,
            "endpoint": "https://integration.example/other",
        }

        assert patch(endpoint="https://other.example")["status"] == "needs_api_key"
        assert patch(api_key=key)["has_api_key"]
        assert patch(skill_id=None)["has_api_key"]
        assert not patch(api_key=None)["has_api_key"]
    finally:
        patch(endpoint=connection["endpoint"], skill_id=connection["skill_id"], api_key=None)
        assert client.delete(f"/skills/{skill['id']}").status_code == 204


def test_agent_integration_selection(integration_client, connection):
    client = integration_client
    backends = client.get("/backends")
    assert backends.status_code == 200
    backend_id = backends.json()["backends"][0]["id"]
    integration_id = connection["id"]
    assert create_agent(client, backend_id)["integration_ids"] == []
    agent = create_agent(client, backend_id, integration_ids=[integration_id])
    assert agent["integration_ids"] == [integration_id]
    path = f"/agents/{agent['id']}"
    response = client.patch(
        settings_write_url(client, path), json={"max_steps": 42}, headers=MERGE_PATCH
    )
    current = assert_json(response, 200, "agent")
    assert current["integration_ids"] == [integration_id]
    for invalid in (["unknown"], [integration_id, integration_id], None):
        rejected = client.post(
            settings_write_url(client, "/agents"),
            json={
                "name": f"Agent {uuid4().hex}",
                "backend_id": backend_id,
                "integration_ids": invalid,
            },
        )
        assert_problem(rejected, 400, "validation_error")
        response = client.patch(
            settings_write_url(client, path),
            json={"integration_ids": invalid, "max_steps": 43},
            headers=MERGE_PATCH,
        )
        assert_problem(response, 400, "validation_error")
        assert assert_json(client.get(path), 200, "agent") == current
    response = client.patch(
        settings_write_url(client, path), json={"integration_ids": []}, headers=MERGE_PATCH
    )
    assert assert_json(response, 200, "agent")["integration_ids"] == []
