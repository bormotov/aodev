"""Conformance tests for messages listing (ascending, cursor-paginated)."""

from __future__ import annotations

import jsonschema
from conftest import auth_headers


def _wait_for_turn(base_url: str, session_id: str, turn_id: str) -> None:
    import time

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        import httpx

        response = httpx.get(
            f"{base_url}/sessions/{session_id}/turns/{turn_id}",
            headers=auth_headers(),
            timeout=10.0,
        )
        assert response.status_code == 200, response.text
        if response.json()["status"] != "running":
            return
        time.sleep(0.01)
    raise AssertionError(f"turn {turn_id} did not finish")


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


def test_message_visibility_and_cursor_traversal(base_url: str) -> None:
    """History omits internal completions before paginating visible messages."""
    session = _post(base_url, "/sessions", {"system_prompt": "", "backend_id": "conformance"})
    session_id = session["id"]
    ids: dict[str, str] = {}
    for fixture in ("metadata", "empty-reasoning", "tool-empty", "usage", "length"):
        before = _get(base_url, f"/sessions/{session_id}/messages")
        before_ids = {item["id"] for item in before["items"]}
        turn = _post(base_url, f"/sessions/{session_id}/turns", {"text": f"/history-{fixture}"})
        _wait_for_turn(base_url, session_id, turn["id"])
        messages = _get(base_url, f"/sessions/{session_id}/messages")
        added = [
            item
            for item in messages["items"]
            if item["role"] == "assistant" and item["id"] not in before_ids
        ]
        ids[fixture] = added[-1]["id"] if added else ""

    assert ids["metadata"] == ""
    assert ids["empty-reasoning"] == ""
    assert ids["tool-empty"]
    assert ids["usage"]
    assert ids["length"]

    body = _get(base_url, f"/sessions/{session_id}/messages", {"limit": 1})
    visible = list(body["items"])
    while body["next_cursor"] is not None:
        body = _get(
            base_url,
            f"/sessions/{session_id}/messages",
            {"limit": 1, "cursor": body["next_cursor"]},
        )
        visible.extend(body["items"])
    assistant = [item for item in visible if item["role"] == "assistant"]
    assert [item["id"] for item in assistant] == [ids["tool-empty"], ids["usage"], ids["length"]]
    assert assistant[0]["tool_calls"][0]["arguments"] == {}
    assert assistant[1]["generation"]["usage"]["prompt_tokens"] > 0
    assert assistant[2]["generation"]["finish_reason"] == "length"
