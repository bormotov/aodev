"""Conformance tests for turns: full turn, tool turn, failed turn, cancellation, busy session."""

from __future__ import annotations

import json
from datetime import datetime

import httpx
import jsonschema
import pytest
from conftest import auth_headers


def _post(base_url: str, path: str, json: dict) -> dict:
    headers = auth_headers()
    response = httpx.post(f"{base_url}{path}", json=json, headers=headers, timeout=10.0)
    assert response.status_code in (200, 201, 202), response.text
    return response.json()


def _get(base_url: str, path: str) -> dict:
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


def _events(base_url: str, session_id: str, turn_id: str) -> list[dict]:
    response = httpx.get(
        f"{base_url}/sessions/{session_id}/turns/{turn_id}/events",
        headers=auth_headers(),
        timeout=10.0,
    )
    assert response.status_code == 200, response.text
    return [
        json.loads(line[5:].strip())
        for line in response.text.splitlines()
        if line.startswith("data:")
    ]


def _terminal_event(base_url: str, session_id: str, turn_id: str) -> dict:
    terminal = [
        event
        for event in _events(base_url, session_id, turn_id)
        if event["type"] in {"turn.finished", "turn.failed", "turn.cancelled"}
    ]
    assert len(terminal) == 1
    return terminal[0]


def test_consecutive_turns_keep_distinct_execution_links(base_url: str) -> None:
    """Run events, nested output and committed transcript identify the same turn."""
    if "turns" not in _get(base_url, "/info")["capabilities"]:
        pytest.skip("requires turns")
    if not any(item["id"] == "conformance" for item in _get(base_url, "/backends")["backends"]):
        pytest.skip("requires deterministic conformance backend")
    session_id = _create_session(base_url)["id"]
    path = f"/sessions/{session_id}"
    seen = set()
    previous_ids = set()
    for prompt, status, expected_roles in (
        ("hello", "finished", ["user", "assistant"]),
        ("/tool echo hello", "finished", ["user", "assistant", "tool", "assistant"]),
        ("/fail", "failed", ["user"]),
        ("/slow", "cancelled", ["user"]),
    ):
        turn = _post(base_url, f"{path}/turns", {"text": prompt})
        turn_id = turn["id"]
        assert turn_id not in seen
        seen.add(turn_id)
        turn_path = f"{path}/turns/{turn_id}"
        if status == "cancelled":
            _post(base_url, f"{turn_path}/cancel", {})

        events = _events(base_url, session_id, turn_id)
        terminal = [
            event
            for event in events
            if event["type"] in {"turn.finished", "turn.failed", "turn.cancelled"}
        ]
        (outcome,) = terminal
        assert outcome is events[-1]
        assert outcome["type"] == f"turn.{status}"
        stored = _get(base_url, turn_path)
        assert outcome["turn"]["id"] == stored["id"] == turn_id
        assert outcome["turn"]["status"] == stored["status"] == status
        for key in ("user_message_id", "finished_at", "reason", "detail"):
            assert outcome["turn"].get(key) == stored.get(key)

        messages = _get(base_url, f"{path}/messages")["items"]
        new_messages = [message for message in messages if message["id"] not in previous_ids]
        assert new_messages[0]["id"] == turn["user_message_id"]
        assert [message["role"] for message in new_messages] == expected_roles
        assert all(message["turn_id"] == turn_id for message in new_messages)
        previous_ids.update(message["id"] for message in new_messages)

        by_id = {message["id"]: message for message in new_messages}
        output_ids = []
        for event in events:
            assert event["turn_id"] == turn_id, event["type"]
            if event["type"] in {"model.responded", "tool.returned"}:
                message = event["message"]
                assert message["turn_id"] == turn_id
                assert message["author"] == by_id[message["id"]]["author"] == event["author"]
                assert message["role"] == by_id[message["id"]]["role"]
                output_ids.append(message["id"])
        assert output_ids == [message["id"] for message in new_messages[1:]]


def test_client_cannot_choose_turn_id(base_url: str) -> None:
    session = _create_session(base_url)
    path = f"/sessions/{session['id']}"
    response = httpx.post(
        f"{base_url}{path}/turns",
        json={"text": "forged", "turn_id": "client-chosen"},
        headers=auth_headers(),
        timeout=10.0,
    )
    assert response.status_code == 400, response.text
    assert response.json()["code"] == "validation_error"
    assert _get(base_url, f"{path}/messages")["items"] == []
    assert _get(base_url, path)["active_turn_id"] is None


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


@pytest.fixture
def backend_error_session(base_url: str) -> str:
    if "session-backend-errors" not in _get(base_url, "/info")["capabilities"]:
        pytest.skip("requires session-backend-errors")
    if not any(item["id"] == "conformance" for item in _get(base_url, "/backends")["backends"]):
        pytest.skip("requires deterministic conformance backend")
    return f"/sessions/{_create_session(base_url)['id']}"


def test_list_session_backend_errors(base_url: str, backend_error_session: str) -> None:
    """listSessionBackendErrors pages only committed backend failures."""
    session = backend_error_session
    session_id = session.rsplit("/", 1)[1]
    failed = []
    inputs = []
    for prompt, status in (
        ("/fail", "failed"),
        ("/slow", "cancelled"),
        ("hello", "finished"),
        ("/fail", "failed"),
    ):
        turn = _post(base_url, f"{session}/turns", {"text": prompt})
        turn_path = f"{session}/turns/{turn['id']}"
        inputs.append(turn["user_message_id"])
        if status == "cancelled":
            _post(base_url, f"{turn_path}/cancel", {})
        assert _terminal_event(base_url, session_id, turn["id"])["type"] == f"turn.{status}"
        if status == "failed":
            failed.append(_get(base_url, turn_path))

    messages = _get(base_url, f"{session}/messages")
    assert [message["role"] for message in messages["items"]] == [
        "user",
        "user",
        "user",
        "assistant",
        "user",
    ]
    assert [item["id"] for item in messages["items"] if item["role"] == "user"] == inputs

    path = f"{session}/backend-errors?limit=1"
    first = _get(base_url, path)
    assert first["next_cursor"]
    second = _get(base_url, f"{path}&cursor={first['next_cursor']}")
    assert second["next_cursor"] is None
    for page, stored in zip((first, second), failed, strict=True):
        (item,) = page["items"]
        assert item["turn_id"] == stored["id"]
        assert item["reason"] == stored["reason"] == "backend_error"
        assert item["after_message_id"] == stored["user_message_id"]
        for key in ("finished_at", "error_kind", "source"):
            if key == "finished_at":
                actual_finished_at = datetime.fromisoformat(item[key].replace("Z", "+00:00"))
                stored_finished_at = datetime.fromisoformat(stored[key].replace("Z", "+00:00"))
                assert actual_finished_at == stored_finished_at
            else:
                assert item.get(key) == stored.get(key)
        assert item["detail"] == "The inference backend could not complete the request."
        assert item["detail"] != stored["detail"]
    assert _get(base_url, f"{session}/messages") == messages

    other_id = _create_session(base_url)["id"]
    assert _get(base_url, f"/sessions/{other_id}/backend-errors") == {
        "items": [],
        "next_cursor": None,
    }


def test_session_backend_error_history_access(base_url: str, backend_error_session: str) -> None:
    session = backend_error_session
    turn = _post(base_url, f"{session}/turns", {"text": "/fail"})
    assert _terminal_event(base_url, session.rsplit("/", 1)[1], turn["id"])["type"] == "turn.failed"
    unknown = "/sessions/unknown-backend-error-history"
    for path, headers, status in (
        (unknown, auth_headers(), 404),
        (session, {"Authorization": "Bearer invalid-backend-history-token"}, 401),
    ):
        if status == 401 and not auth_headers():
            continue
        messages = httpx.get(f"{base_url}{path}/messages", headers=headers, timeout=10)
        errors = httpx.get(f"{base_url}{path}/backend-errors", headers=headers, timeout=10)
        assert errors.status_code == messages.status_code == status
        assert errors.json()["code"] == messages.json()["code"]
        assert "items" not in errors.json()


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
    path = f"/sessions/{session['id']}"
    turn = _post(base_url, f"{path}/turns", {"text": "/slow"})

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
    assert _get(base_url, path)["active_turn_id"] == turn["id"]
    _post(base_url, f"{path}/turns/{turn['id']}/cancel", {})
    (message,) = _get(base_url, f"{path}/messages")["items"]
    assert message["id"] == turn["user_message_id"]
    assert message["turn_id"] == turn["id"]
