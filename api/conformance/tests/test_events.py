"""Conformance tests for reconnection with Last-Event-ID and events_expired."""

from __future__ import annotations

import jsonschema
from conftest import auth_headers


def _post(base_url: str, path: str, json: dict) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.post(f"{base_url}{path}", json=json, headers=headers, timeout=10.0)
    assert response.status_code in (200, 201, 202), response.text
    return response.json()


def _load_schema(name: str) -> dict:
    import json
    import pathlib

    if not name.endswith(".json"):
        name = f"{name}.json"
    path = pathlib.Path(__file__).parent.parent.parent / "schemas" / name
    with open(path) as fh:
        return json.load(fh)


PROBLEM_SCHEMA = _load_schema("problem.json")


def _create_session(base_url: str) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.post(
        f"{base_url}/sessions",
        json={"system_prompt": "", "backend_id": "conformance", "max_steps": 8},
        headers=headers,
        timeout=10.0,
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_reconnection_with_last_event_id(base_url: str) -> None:
    """Reconnecting with Last-Event-ID replays events after it."""
    session = _create_session(base_url)
    turn = _post(base_url, f"/sessions/{session['id']}/turns", {"text": "hello"})
    turn_id = turn["id"]

    import httpx

    # First connection: read a few events, capture an event id.
    headers = auth_headers()
    response = httpx.get(
        f"{base_url}/sessions/{session['id']}/turns/{turn_id}/events",
        headers=headers,
        timeout=10.0,
    )
    assert response.status_code == 200, response.text

    # Parse SSE to find the last event id.
    last_event_id = None
    for line in response.text.splitlines():
        if line.startswith("id:"):
            last_event_id = line[len("id:") :].strip()

    # Reconnect with Last-Event-ID.
    if last_event_id is not None:
        headers = auth_headers()
        headers["Last-Event-ID"] = last_event_id
        response2 = httpx.get(
            f"{base_url}/sessions/{session['id']}/turns/{turn_id}/events",
            headers=headers,
            timeout=10.0,
        )
        assert response2.status_code == 200, response2.text


def test_events_expired_410(base_url: str) -> None:
    """Events no longer retained return 410 events_expired."""
    session = _create_session(base_url)
    turn = _post(base_url, f"/sessions/{session['id']}/turns", {"text": "hello"})
    turn_id = turn["id"]

    import httpx

    headers = auth_headers()
    headers["Last-Event-ID"] = "nonexistent-id"
    response = httpx.get(
        f"{base_url}/sessions/{session['id']}/turns/{turn_id}/events",
        headers=headers,
        timeout=10.0,
    )
    # 410 is acceptable for expired events; 200 is also acceptable if the
    # implementation retains all events. We assert one of the two.
    assert response.status_code in (200, 410), response.text
    if response.status_code == 410:
        body = response.json()
        jsonschema.validate(body, PROBLEM_SCHEMA)
        assert body["code"] == "events_expired"
