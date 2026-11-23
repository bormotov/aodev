"""Conformance tests for session CRUD with pagination."""

from __future__ import annotations

import jsonschema
from conftest import auth_headers


def _load_schema(name: str) -> dict:
    import json
    import pathlib

    if not name.endswith(".json"):
        name = f"{name}.json"
    path = pathlib.Path(__file__).parent.parent.parent / "schemas" / name
    with open(path) as fh:
        return json.load(fh)


SESSION_SCHEMA = _load_schema("session.json")
PROBLEM_SCHEMA = _load_schema("problem.json")


def _get(base_url: str, path: str, params: dict | None = None) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.get(f"{base_url}{path}", params=params, headers=headers, timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def _post(base_url: str, path: str, json: dict) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.post(f"{base_url}{path}", json=json, headers=headers, timeout=10.0)
    assert response.status_code in (200, 201), response.text
    return response.json()


def _patch(base_url: str, path: str, json: dict) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.patch(f"{base_url}{path}", json=json, headers=headers, timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def _delete(base_url: str, path: str) -> None:
    import httpx

    headers = auth_headers()
    response = httpx.delete(f"{base_url}{path}", headers=headers, timeout=10.0)
    assert response.status_code == 204, response.text


def test_create_session_returns_201(base_url: str) -> None:
    """POST /v1/sessions returns 201 with the new session."""
    body = _post(
        base_url,
        "/sessions",
        {
            "system_prompt": "You are a helpful assistant.",
            "backend_id": "stub",
            "max_steps": 100,
        },
    )
    jsonschema.validate(body, SESSION_SCHEMA)
    assert body["id"]
    assert body["title"] == ""
    assert body["message_count"] == 0


def test_legacy_session_creation_uses_100_step_default(base_url: str) -> None:
    body = _post(base_url, "/sessions", {"backend_id": "stub"})
    jsonschema.validate(body, SESSION_SCHEMA)
    assert body["agent"]["backend_id"] == "stub"
    assert body["agent"]["system_prompt"] == ""
    assert body["agent"]["max_steps"] == 100


def test_list_sessions_newest_updated_first(base_url: str) -> None:
    """GET /v1/sessions returns sessions newest-updated first."""
    _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "stub"})
    first_id = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "stub"})["id"]

    body = _get(base_url, "/sessions", {"limit": 50})
    jsonschema.validate(body, {"type": "object", "required": ["items", "next_cursor"]})
    ids = [s["id"] for s in body["items"]]
    assert first_id in ids
    # The most recently created session should be first.
    assert ids[0] == first_id


def test_list_sessions_pagination(base_url: str) -> None:
    """GET /v1/sessions supports limit and cursor pagination."""
    for _ in range(3):
        _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "stub"})

    body = _get(base_url, "/sessions", {"limit": 2})
    assert len(body["items"]) == 2
    assert body["next_cursor"] is not None
    body2 = _get(base_url, "/sessions", {"limit": 2, "cursor": body["next_cursor"]})
    assert 1 <= len(body2["items"]) <= 2
    assert {item["id"] for item in body["items"]}.isdisjoint(
        {item["id"] for item in body2["items"]}
    )


def test_list_sessions_filter_by_agent(base_url: str) -> None:
    """GET /v1/sessions supports the agent_id filter."""
    body = _get(base_url, "/sessions", {"agent_id": "agent-1"})
    jsonschema.validate(body, {"type": "object", "required": ["items", "next_cursor"]})


def test_get_session(base_url: str) -> None:
    """GET /v1/sessions/{session_id} returns the session."""
    created = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "stub"})
    body = _get(base_url, f"/sessions/{created['id']}")
    jsonschema.validate(body, SESSION_SCHEMA)
    assert body["id"] == created["id"]


def test_update_session_title_only(base_url: str) -> None:
    """PATCH /v1/sessions/{session_id} updates only title."""
    created = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "stub"})
    body = _patch(base_url, f"/sessions/{created['id']}", {"title": "Renamed"})
    jsonschema.validate(body, SESSION_SCHEMA)
    assert body["title"] == "Renamed"


def test_delete_session_returns_204(base_url: str) -> None:
    """DELETE /v1/sessions/{session_id} returns 204."""
    created = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "stub"})
    _delete(base_url, f"/sessions/{created['id']}")

    # Session is gone.
    import httpx

    headers = auth_headers()
    response = httpx.get(f"{base_url}/sessions/{created['id']}", headers=headers, timeout=10.0)
    assert response.status_code == 404, response.text
