import sqlite3
from pathlib import Path

import pytest
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api.app import create_app
from aodev_server.integrations import configured_integrations
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _settings

HEADERS = {"Authorization": "Bearer operator"}
PATCH = {"Content-Type": "application/merge-patch+json"}


def app_for(path: Path, *, mcp_enabled: bool | None = True):
    store = SqliteSessionStore(path)
    options = {} if mcp_enabled is None else {"mcp_enabled": mcp_enabled}
    return create_app(
        settings=_settings(auth_enabled=True, token="operator"),
        backends={"stub": FakeBackend()},
        store=store,
        turn_store=store,
        integrations=configured_integrations(store),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
        **options,
    )


def test_mcp_is_enabled_by_default(tmp_path):
    with TestClient(app_for(tmp_path / "sessions.db", mcp_enabled=None), headers=HEADERS) as client:
        capabilities = client.get("/v1/info").json()["capabilities"]
        assert "mcp-integrations" in capabilities
        response = client.get("/v1/mcp-integrations")
        assert response.status_code == 200
        assert response.json() == []


def test_operator_crud_and_secrets(tmp_path):
    path = tmp_path / "sessions.db"
    command = {"type": "stdio", "command": "/nonexistent", "args": ["two words"]}
    secret = "private-environment-value"
    with TestClient(app_for(path)) as client:
        assert client.get("/v1/mcp-integrations").status_code == 401
        assert client.post("/v1/mcp-integrations", json={}).status_code == 401
        rejected = client.post(
            "/v2/agents",
            headers=HEADERS,
            json={
                "name": "Agent",
                "backend_id": "stub",
                "settings": {
                    "overrides": {
                        "integrations": {"fixture": {"type": "stdio", "command": "/nonexistent"}}
                    }
                },
            },
        )
        assert rejected.status_code == 400
        client.headers.update(HEADERS)
        created = client.post(
            "/v1/mcp-integrations",
            json={"name": "Fixture", "transport": {**command, "environment": {"VALUE": secret}}},
        )
        assert created.status_code == 201, created.text
        assert secret not in created.text
        url = created.headers["location"]
        original = created.json()
        assert original["transport"]["environment_names"] == ["VALUE"]
        assert client.patch(url, json={"transport": command}, headers=PATCH).status_code == 200
        assert client.get(url).json()["transport"]["environment_names"] == ["VALUE"]
        before = client.get(url).json()
        invalid = client.patch(
            url, json={"transport": {**command, "url": "https://example.test"}}, headers=PATCH
        )
        assert invalid.status_code == 400
        assert client.get(url).json() == before
        invalid = client.patch(
            url,
            json={"skill_id": "missing", "transport": {**command, "command": "/other"}},
            headers=PATCH,
        )
        assert invalid.status_code == 400
        assert client.get(url).json() == before
        for header in ("Authorization", "Host", "Mcp-Session-Id", "X-Forwarded-Host"):
            invalid = client.patch(
                url,
                json={
                    "transport": {
                        "type": "streamable_http",
                        "url": "https://example.test",
                        "auth_mode": "api_key",
                        "header_name": header,
                        "secret": secret,
                    }
                },
                headers=PATCH,
            )
            assert invalid.status_code == 400
            assert secret not in invalid.text
        assert client.get(url).json() == before
        assert secret not in client.get("/v1/mcp-integrations").text
        assert secret not in client.get("/v1/inventory").text
    with sqlite3.connect(path) as database:
        assert (
            secret.encode()
            not in database.execute("SELECT credentials FROM mcp_integrations").fetchone()[0]
        )
    with TestClient(app_for(path), headers=HEADERS) as client:
        assert client.get(url).json() == before
        changed = client.patch(
            url, json={"transport": {**command, "command": "/other"}}, headers=PATCH
        )
        assert changed.status_code == 200
        assert changed.json()["transport"]["environment_names"] == []
        http = {"type": "streamable_http", "url": "https://example.test/mcp", "auth_mode": "bearer"}
        written = client.patch(url, json={"transport": {**http, "secret": secret}}, headers=PATCH)
        assert written.status_code == 200 and written.json()["transport"]["has_secret"]
        assert secret not in written.text
        same = client.patch(
            url, json={"transport": {**http, "url": "https://example.test/next"}}, headers=PATCH
        )
        assert same.json()["transport"]["has_secret"]
        changed = client.patch(
            url, json={"transport": {**http, "url": "https://other.test/mcp"}}, headers=PATCH
        )
        assert not changed.json()["transport"]["has_secret"]
        assert client.delete(url).status_code == 204


def test_role_selection_default_off_and_reference_protection(tmp_path):
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as client:
        body = {
            "name": "Fixture",
            "transport": {"type": "stdio", "command": "/fixture", "args": []},
        }
        connection = client.post("/v1/mcp-integrations", json=body).json()
        identifier = connection["id"]
        url = f"/v1/mcp-integrations/{identifier}"
        defaults = client.get("/v1/agent-defaults").json()["values"]["integrations"]
        assert defaults[identifier] is False
        assert defaults["linear"] is True
        role = client.post(
            "/v2/roles",
            json={"name": "MCP role", "overrides": {"integrations": {identifier: True}}},
        ).json()
        agent = client.post(
            "/v2/agents",
            json={"name": "Agent", "backend_id": "stub", "settings": {"role_id": role["id"]}},
        ).json()
        assert identifier in agent["integration_ids"]
        agent_path = "/v2/agents/" + agent["id"]
        denied = client.patch(
            agent_path,
            json={"settings": {"overrides": {"integrations": {identifier: False}}}},
            headers=PATCH,
        )
        assert identifier not in denied.json()["integration_ids"]
        assert client.delete(url).status_code == 409
        reset = client.patch(
            agent_path,
            json={"settings": {"overrides": {"integrations": {identifier: None}}}},
            headers=PATCH,
        )
        assert identifier in reset.json()["integration_ids"]
        legacy = client.post("/v2/agents", json={"name": "Legacy", "backend_id": "stub"}).json()
        assert legacy["integration_ids"] == []
        other = client.post("/v1/mcp-integrations", json=body).json()["id"]
        assert other not in client.get("/v1/agents/" + agent["id"]).json()["integration_ids"]
        bulk = client.patch(
            agent_path, json={"integration_ids": [other, identifier, "linear"]}, headers=PATCH
        )
        assert bulk.status_code == 200
        assert bulk.json()["integration_ids"] == [other, identifier, "linear"]
        inherited = client.patch(
            agent_path,
            json={
                "settings": {
                    "overrides": {"integrations": {other: None, identifier: None, "linear": None}}
                }
            },
            headers=PATCH,
        )
        assert inherited.status_code == 200
        assert identifier in inherited.json()["integration_ids"]
        assert other not in inherited.json()["integration_ids"]


def test_failed_refresh_preserves_snapshot_and_releases_probe(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager

    from aodev_server.mcp import client

    active = 0
    fail = False

    @asynccontextmanager
    async def fake_connection(*args, **kwargs):
        nonlocal active
        active += 1
        try:
            yield object()
        finally:
            active -= 1

    async def fake_discover(session):
        if fail:
            raise RuntimeError("private fixture error")
        return ({"name": "last", "description": None, "input_schema": {}},)

    monkeypatch.setattr(client, "connection", fake_connection)
    monkeypatch.setattr(client, "discover", fake_discover)
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        created = api.post(
            "/v1/mcp-integrations",
            json={
                "name": "Fixture",
                "transport": {"type": "stdio", "command": "/fixture", "args": []},
            },
        )
        path = created.headers["location"]
        assert api.post(path + "/refresh").json()["status"] == "ready"
        assert active == 0
        snapshot = api.get(path + "/tools").json()
        assert snapshot["items"][0]["name"] == "last"
        fail = True
        refreshed = api.post(path + "/refresh")
        assert refreshed.json()["status"] == "unavailable"
        assert "private fixture error" not in refreshed.text
        assert active == 0
        assert api.get(path + "/tools").json() == snapshot


def test_atomic_secret_clear_and_archived_role_reference(tmp_path):
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        transport = {
            "type": "streamable_http",
            "url": "https://example.test",
            "auth_mode": "api_key",
            "header_name": "x-api-key",
        }
        response = api.post(
            "/v1/mcp-integrations",
            json={"name": "Fixture", "transport": {**transport, "secret": "private"}},
        )
        path = response.headers["location"]
        identifier = response.json()["id"]
        assert (
            api.patch(path, json={"transport": {**transport, "secret": None}}).json()["transport"][
                "has_secret"
            ]
            is False
        )
        role = api.post(
            "/v2/roles",
            json={"name": "Archived role", "overrides": {"integrations": {identifier: False}}},
        ).json()
        role_path = "/v1/roles/" + role["id"]
        assert api.post(role_path + "/archive").status_code == 200
        assert api.delete(path).status_code == 409
        assert api.post(role_path + "/restore", json={}).status_code == 200
        assert (
            api.patch(
                "/v2/roles/" + role["id"], json={"overrides": {"integrations": {identifier: None}}}
            ).status_code
            == 200
        )
        assert api.delete(path).status_code == 204


def test_edit_retires_active_probe(tmp_path, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import asynccontextmanager
    from threading import Event

    from aodev_server.mcp import client

    started = Event()
    ended = Event()

    @asynccontextmanager
    async def fake_connection(*args, **kwargs):
        try:
            yield object()
        finally:
            ended.set()

    async def discover(session):
        started.set()
        await asyncio.Future()

    monkeypatch.setattr(client, "connection", fake_connection)
    monkeypatch.setattr(client, "discover", discover)
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        created = api.post(
            "/v1/mcp-integrations",
            json={
                "name": "Fixture",
                "transport": {"type": "stdio", "command": "/fixture", "args": []},
            },
        )
        path = created.headers["location"]
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(api.post, path + "/refresh")
            assert started.wait(5)
            assert api.patch(path, json={"name": "Edited"}).status_code == 200
            assert ended.wait(5)
            assert pending.result(5).status_code == 409
        assert api.get(path).json()["name"] == "Edited"
        assert api.get(path + "/tools").json()["items"] == []


@pytest.mark.parametrize(
    "transport",
    [
        {"type": "stdio", "command": "/fixture", "args": []},
        {"type": "streamable_http", "url": "https://example.test/mcp", "auth_mode": "anonymous"},
    ],
)
def test_mcp_call_timeout_validation_and_persistence(tmp_path, transport):
    path = tmp_path / "sessions.db"
    with TestClient(app_for(path), headers=HEADERS) as client:
        collection = "/v1/mcp-integrations"
        body = {"name": "Connection", "transport": transport, "idle_timeout_seconds": 11}
        response = client.post(collection, json=body)
        default = response.json()
        url = response.headers["location"]
        assert response.status_code == 201
        assert default["call_timeout_seconds"] == 330
        for invalid in (None, True, False, "330", 1.0, 1.5, -1, 0, 86401):
            fields = {"call_timeout_seconds": invalid}
            assert client.post(collection, json={**body, **fields}).status_code == 400
            assert (
                client.patch(url, json={**fields, "name": "Invalid"}, headers=PATCH).status_code
                == 400
            )
            assert client.get(url).json() == default
        other = client.post(collection, json={**body, "call_timeout_seconds": 1}).json()
        assert other["call_timeout_seconds"] == 1
        changed = client.patch(url, json={"call_timeout_seconds": 86400}, headers=PATCH).json()
        assert changed["call_timeout_seconds"] == 86400
        assert changed["idle_timeout_seconds"] == 11
        assert changed["revision"] == default["revision"] + 1
        renamed = client.patch(
            url, json={"name": "Renamed", "idle_timeout_seconds": 60}, headers=PATCH
        ).json()
        assert renamed["call_timeout_seconds"] == 86400
    with TestClient(app_for(path), headers=HEADERS) as client:
        assert client.get(url).json() == renamed
        listed = {row["id"]: row["call_timeout_seconds"] for row in client.get(collection).json()}
        assert listed == {renamed["id"]: 86400, other["id"]: 1}
