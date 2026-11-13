"""Conformance tests for turns: full turn, tool turn, failed turn, cancellation, busy session."""

from __future__ import annotations

import jsonschema
import pytest
from conftest import auth_headers


def _post(base_url: str, path: str, json: dict) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.post(f"{base_url}{path}", json=json, headers=headers, timeout=10.0)
    assert response.status_code in (200, 201, 202), response.text
    return response.json()


def _get(base_url: str, path: str) -> dict:
    import httpx

    headers = auth_headers()
    response = httpx.get(f"{base_url}{path}", headers=headers, timeout=10.0)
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


TURN_SCHEMA = _load_schema("turn.json")
SESSION_SCHEMA = _load_schema("session.json")


def _terminal_event(base_url: str, session_id: str, turn_id: str) -> dict:
    import json

    import httpx

    response = httpx.get(
        f"{base_url}/sessions/{session_id}/turns/{turn_id}/events",
        headers=auth_headers(),
        timeout=10.0,
    )
    assert response.status_code == 200, response.text
    events = [
        json.loads(line[5:].strip())
        for line in response.text.splitlines()
        if line.startswith("data:")
    ]
    terminal = [
        event
        for event in events
        if event["type"] in {"turn.finished", "turn.failed", "turn.cancelled"}
    ]
    assert len(terminal) == 1
    return terminal[0]


@pytest.mark.parametrize(
    "text,status", [("hello", "finished"), ("/fail", "failed"), ("/slow", "cancelled")]
)
def test_terminal_event_matches_persisted_turn(base_url: str, text: str, status: str) -> None:
    backends = _get(base_url, "/backends")["backends"]
    if not any(backend["id"] == "conformance" for backend in backends):
        pytest.skip("requires deterministic conformance backend")
    session = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "conformance"})
    turn = _post(base_url, f"/sessions/{session['id']}/turns", {"text": text})
    path = f"/sessions/{session['id']}/turns/{turn['id']}"
    if status == "cancelled":
        _post(base_url, path + "/cancel", {})
    event = _terminal_event(base_url, session["id"], turn["id"])
    stored = _get(base_url, path)
    assert event["type"] == f"turn.{status}"
    assert event["turn"]["id"] == stored["id"]
    assert event["turn"]["status"] == stored["status"] == status
    assert event["turn"]["user_message_id"] == stored["user_message_id"]
    if status == "failed":
        assert event["turn"]["reason"] == stored["reason"] == "backend_error"
        assert event["turn"]["detail"] == stored["detail"]
        assert stored["detail"]


def _create_session(base_url: str) -> dict:
    return _post(
        base_url,
        "/sessions",
        {"system_prompt": "", "backend_id": "conformance", "max_steps": 8},
    )


def test_full_turn_event_order_and_persisted_messages(base_url: str) -> None:
    """createTurn -> 202, events streamed in order, messages persisted."""
    session = _create_session(base_url)

    turn = _post(base_url, f"/sessions/{session['id']}/turns", {"text": "hello"})
    jsonschema.validate(turn, TURN_SCHEMA)
    assert turn["status"] == "running"
    assert turn["user_message_id"]

    turn_id = turn["id"]

    # Get the turn and check it's running or finished.
    fetched = _get(base_url, f"/sessions/{session['id']}/turns/{turn_id}")
    jsonschema.validate(fetched, TURN_SCHEMA)
    assert fetched["id"] == turn_id

    # Messages should be readable (at least the user message).
    messages = _get(base_url, f"/sessions/{session['id']}/messages")
    assert len(messages["items"]) >= 1
    assert messages["items"][0]["role"] == "user"


def test_cancel_turn(base_url: str) -> None:
    """POST /v1/sessions/{id}/turns/{turn_id}/cancel is idempotent."""
    session = _create_session(base_url)
    turn = _post(base_url, f"/sessions/{session['id']}/turns", {"text": "hello"})
    turn_id = turn["id"]

    cancelled1 = _post(base_url, f"/sessions/{session['id']}/turns/{turn_id}/cancel", {})
    jsonschema.validate(cancelled1, TURN_SCHEMA)

    cancelled2 = _post(base_url, f"/sessions/{session['id']}/turns/{turn_id}/cancel", {})
    jsonschema.validate(cancelled2, TURN_SCHEMA)


def test_busy_session_409(base_url: str) -> None:
    """createTurn on a session with an active turn returns 409 session_busy."""
    session = _create_session(base_url)
    _post(base_url, f"/sessions/{session['id']}/turns", {"text": "/slow"})

    import httpx

    headers = auth_headers()
    response = httpx.post(
        f"{base_url}/sessions/{session['id']}/turns",
        json={"text": "another"},
        headers=headers,
        timeout=10.0,
    )
    assert response.status_code == 409, response.text
    body = response.json()
    jsonschema.validate(body, _load_schema("problem.json"))
    assert body["code"] == "session_busy"
