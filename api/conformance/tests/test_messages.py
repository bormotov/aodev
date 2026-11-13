"""Conformance tests for messages listing (ascending, cursor-paginated)."""

from __future__ import annotations

import jsonschema
from conftest import auth_headers


def _post(base_url: str, path: str, json: dict) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.post(f"{base_url}{path}", json=json, headers=headers, timeout=10.0)
    assert response.status_code in (200, 201, 202), response.text
    return response.json()


def _get(base_url: str, path: str, params: dict | None = None) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.get(f"{base_url}{path}", params=params, headers=headers, timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def _load_schema(name: str) -> dict:
    import json
    import pathlib

    if not name.endswith(".json"):
        name = f"{name}.json"
    path = pathlib.Path(__file__).parent.parent.parent / "schemas" / name
    with open(path) as fh:
        return json.load(fh)


MESSAGE_SCHEMA = _load_schema("message.json")


def test_messages_listed_ascending(base_url: str) -> None:
    """GET /v1/sessions/{id}/messages returns messages in ascending order."""
    session = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "conformance"})

    # Create a turn which appends at least a user message.
    _post(base_url, f"/sessions/{session['id']}/turns", {"text": "first"})

    body = _get(base_url, f"/sessions/{session['id']}/messages")
    assert "items" in body
    assert "next_cursor" in body

    # All items must be valid messages.
    for item in body["items"]:
        jsonschema.validate(item, MESSAGE_SCHEMA)

    # Verify ascending order by created_at.
    timestamps = [item["created_at"] for item in body["items"]]
    assert timestamps == sorted(timestamps)
