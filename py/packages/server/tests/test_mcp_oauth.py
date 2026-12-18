import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from aodev_server.mcp import client
from starlette.testclient import TestClient
from test_mcp_configuration import HEADERS, app_for


class OAuthFixture:
    def __init__(self):
        self.challenge = None
        self.invalid_issuer = False
        self.refreshes = 0
        self.expiry = 3600

    def handle(self, request):
        path = request.url.path
        if path == "/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(
                200,
                json={
                    "resource": "https://fixture.test/mcp",
                    "authorization_servers": ["https://auth.test"],
                },
            )
        if path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://wrong.test" if self.invalid_issuer else "https://auth.test",
                    "authorization_endpoint": "https://auth.test/authorize",
                    "token_endpoint": "https://auth.test/token",
                    "registration_endpoint": "https://auth.test/register",
                    "response_types_supported": ["code"],
                    "grant_types_supported": ["authorization_code", "refresh_token"],
                    "code_challenge_methods_supported": ["S256"],
                    "token_endpoint_auth_methods_supported": ["none"],
                },
            )
        if path == "/register":
            assert request.url.host == "auth.test"
            return httpx.Response(201, json={**json.loads(request.content), "client_id": "client"})
        if path == "/token":
            assert request.url.host == "auth.test"
            fields = parse_qs(request.content.decode())
            if fields["grant_type"] == ["authorization_code"]:
                verifier = fields["code_verifier"][0]
                challenge = (
                    base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                    .decode()
                    .rstrip("=")
                )
                assert challenge == self.challenge
                assert fields["code"] == ["fixture-code"]
            else:
                assert fields["grant_type"] == ["refresh_token"]
                assert fields["refresh_token"] == ["private-refresh"]
                self.refreshes += 1
            return httpx.Response(
                200,
                json={
                    "access_token": "private-access",
                    "token_type": "Bearer",
                    "expires_in": self.expiry,
                    "refresh_token": "private-refresh",
                },
            )
        assert request.url == httpx.URL("https://fixture.test/mcp")
        if request.headers.get("authorization") != "Bearer private-access":
            return httpx.Response(
                401,
                headers={
                    "WWW-Authenticate": 'Bearer resource_metadata="https://fixture.test/.well-known/oauth-protected-resource/mcp"'
                },
            )
        if request.method != "POST":
            return httpx.Response(405)
        message = json.loads(request.content)
        if "id" not in message:
            return httpx.Response(202)
        result = (
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fixture", "version": "1"},
            }
            if message["method"] == "initialize"
            else {"tools": [{"name": "echo", "inputSchema": {"type": "object"}}]}
        )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})


@pytest.fixture
def oauth_fixture(monkeypatch):
    fixture = OAuthFixture()

    def http_client(*, headers=None, auth=None, **kwargs):
        return httpx.AsyncClient(
            transport=httpx.MockTransport(fixture.handle), headers=headers, auth=auth
        )

    async def validated(*args):
        pass

    monkeypatch.setattr(client, "http_client", http_client)
    monkeypatch.setattr(client, "validate_destination", validated)
    return fixture


def register(api):
    response = api.post(
        "/v1/mcp-integrations",
        json={
            "name": "OAuth",
            "transport": {
                "type": "streamable_http",
                "url": "https://fixture.test/mcp",
                "auth_mode": "oauth",
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.headers["location"]


def begin(api, fixture, path):
    response = api.post(path + "/authorization")
    assert response.status_code == 200, response.text
    query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    assert query["code_challenge_method"] == ["S256"]
    fixture.challenge = query["code_challenge"][0]
    return query["state"][0]


def test_oauth_callback_and_disconnect(tmp_path, oauth_fixture):
    path = tmp_path / "sessions.db"
    with TestClient(app_for(path), headers=HEADERS) as api:
        connection = register(api)
        other = register(api)
        state = begin(api, oauth_fixture, connection)
        callback = connection + "/authorization/callback"
        params = {"state": state, "code": "fixture-code"}
        assert api.get(other + "/authorization/callback", params=params).status_code == 400
        assert api.get(callback, params={**params, "state": "invalid"}).status_code == 400
        response = api.get(callback, params=params, headers={"Authorization": ""})
        assert response.status_code == 200, response.text
        assert api.get(callback, params=params).status_code == 400
        view = api.get(connection).json()
        assert view["transport"]["authorization_status"] == "authorized"
        assert "private-access" not in str(view)
        assert "private-refresh" not in str(view)
    with TestClient(app_for(path), headers=HEADERS) as api:
        assert api.get(connection).json()["transport"]["authorization_status"] == "authorized"
        assert api.post(connection + "/refresh").json()["status"] == "ready"
        assert (
            api.delete(connection + "/authorization").json()["transport"]["authorization_status"]
            == "unauthorized"
        )
        assert api.post(connection + "/test").json()["status"] == "authorization_required"


def test_denied_consent_and_invalid_issuer(tmp_path, oauth_fixture):
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        path = register(api)
        state = begin(api, oauth_fixture, path)
        callback = path + "/authorization/callback"
        assert (
            api.get(callback, params={"state": state, "error": "access_denied"}).status_code == 400
        )
        assert api.get(path).json()["transport"]["authorization_status"] == "unauthorized"
        assert api.get(callback, params={"state": state, "code": "fixture-code"}).status_code == 400
        oauth_fixture.invalid_issuer = True
        response = api.post(path + "/authorization")
        assert response.status_code == 400
        assert api.get(path).json()["transport"]["authorization_status"] == "unauthorized"


def test_expired_grant_refresh_is_serialized(tmp_path, oauth_fixture):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "sessions.db"
    oauth_fixture.expiry = 1
    with TestClient(app_for(path), headers=HEADERS) as api:
        connection = register(api)
        state = begin(api, oauth_fixture, connection)
        assert (
            api.get(
                connection + "/authorization/callback",
                params={"state": state, "code": "fixture-code"},
            ).status_code
            == 200
        )
    import time

    time.sleep(1.1)
    oauth_fixture.expiry = 3600
    oauth_fixture.refreshes = 0
    with TestClient(app_for(path), headers=HEADERS) as api:
        assert api.get(connection).json()["transport"]["authorization_status"] == "expired"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: api.post(connection + "/refresh"), range(2)))
        assert all(response.json()["status"] == "ready" for response in results)
        assert oauth_fixture.refreshes == 1
        assert api.get(connection).json()["transport"]["authorization_status"] == "authorized"


def test_stale_callback_after_edit(tmp_path, oauth_fixture):
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        path = register(api)
        state = begin(api, oauth_fixture, path)
        assert api.patch(path, json={"name": "Renamed"}).status_code == 200
        assert (
            api.get(
                path + "/authorization/callback", params={"state": state, "code": "fixture-code"}
            ).status_code
            == 400
        )
        assert api.get(path).json()["transport"]["authorization_status"] == "unauthorized"


def test_expired_state(tmp_path, oauth_fixture, monkeypatch):
    import time

    from aodev_server.mcp import oauth

    monkeypatch.setattr(oauth, "FLOW_SECONDS", 0.2)
    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        path = register(api)
        state = begin(api, oauth_fixture, path)
        time.sleep(0.3)
        assert (
            api.get(
                path + "/authorization/callback", params={"state": state, "code": "fixture-code"}
            ).status_code
            == 400
        )


def test_disconnect_retires_authorized_probe(tmp_path, oauth_fixture, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import asynccontextmanager
    from threading import Event

    active, closed = Event(), Event()

    @asynccontextmanager
    async def authorized_connection(*args, **kwargs):
        assert kwargs["auth"] is not None
        try:
            yield object()
        finally:
            closed.set()

    async def discover(session):
        active.set()
        await asyncio.Future()

    with TestClient(app_for(tmp_path / "sessions.db"), headers=HEADERS) as api:
        path = register(api)
        state = begin(api, oauth_fixture, path)
        assert (
            api.get(
                path + "/authorization/callback", params={"state": state, "code": "fixture-code"}
            ).status_code
            == 200
        )
        monkeypatch.setattr(client, "connection", authorized_connection)
        monkeypatch.setattr(client, "discover", discover)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(api.post, path + "/refresh")
            assert active.wait(5)
            response = api.delete(path + "/authorization")
            assert response.json()["transport"]["authorization_status"] == "unauthorized"
            assert closed.wait(5)
            assert pending.result(5).status_code == 409
        assert api.post(path + "/test").json()["status"] == "authorization_required"
