"""Black-box coverage for authors, participants and the current viewer."""

from __future__ import annotations

import json
import os

import httpx
import jsonschema
import pytest
from conftest import auth_headers
from test_messages import MESSAGE_SCHEMA
from test_turns import SESSION_SCHEMA


def _request(method: str, url: str, **kwargs: object) -> httpx.Response:
    response = httpx.request(method, url, headers=auth_headers(), timeout=10.0, **kwargs)
    assert response.is_success, response.text
    return response


def _identity(participant: dict) -> tuple[str, str]:
    return participant["kind"], participant["id"]


def test_authors_and_participants(base_url: str) -> None:
    viewer = _request("GET", f"{base_url}/me").json()
    # The viewer body carries participant fields and nothing else.
    assert viewer["kind"] == "human"
    assert set(viewer) <= {"kind", "id", "label"}
    assert viewer["id"]

    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    jsonschema.validate(session, SESSION_SCHEMA)
    agent = next(p for p in session["participants"] if p["kind"] == "agent")
    # A newly created session names its agent and nothing else.
    assert [_identity(p) for p in session["participants"]] == [_identity(agent)]
    session_url = f"{base_url}/sessions/{session['id']}"

    rejected = httpx.post(
        f"{session_url}/turns",
        headers=auth_headers(),
        json={"text": "forged", "author": {"kind": "human", "id": "other"}},
    )
    assert rejected.status_code == 400
    assert rejected.json()["code"] == "validation_error"

    turn = _request("POST", f"{session_url}/turns", json={"text": "/tool echo hello"}).json()
    stream = _request("GET", f"{session_url}/turns/{turn['id']}/events")
    events = [
        json.loads(line[5:].strip())
        for line in stream.text.splitlines()
        if line.startswith("data:")
    ]
    assert any(event["type"] == "turn.finished" for event in events)
    call = next(event["tool_call"] for event in events if event["type"] == "tool.called")
    result = next(event["message"] for event in events if event["type"] == "tool.returned")
    assert result["tool_call_id"] == call["id"]
    assert result["author"]["kind"] == "tool"
    # The tool is a producer distinct from the agent that called it.
    assert _identity(result["author"]) != _identity(agent)

    messages = []
    params: dict[str, object] = {"limit": 1}
    while True:
        page = _request("GET", f"{session_url}/messages", params=params).json()
        messages.extend(page["items"])
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    for message in messages:
        jsonschema.validate(message, MESSAGE_SCHEMA)
    assert _identity(messages[0]["author"]) == _identity(viewer)
    assert all(
        _identity(message["author"]) == _identity(agent)
        for message in messages
        if message["role"] == "assistant"
    )
    by_id = {message["id"]: message for message in messages}
    for event in events:
        if "message" in event:
            assert event["message"]["author"] == by_id[event["message"]["id"]]["author"]
    assert by_id[result["id"]]["author"] == result["author"]

    updated = _request("PATCH", session_url, json={"title": "Renamed"}).json()
    listed = _request("GET", f"{base_url}/sessions").json()["items"]
    fetched = _request("GET", session_url).json()
    representations = [
        updated,
        fetched,
        next(item for item in listed if item["id"] == session["id"]),
    ]
    authors = {_identity(message["author"]) for message in messages}
    for representation in representations:
        jsonschema.validate(representation, SESSION_SCHEMA)
        participants = [_identity(participant) for participant in representation["participants"]]
        assert len(participants) == len(set(participants))
        assert authors <= set(participants)
        assert _identity(agent) in participants


def test_viewer_requires_credentials_when_configured(base_url: str) -> None:
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("CONFORMANCE_TOKEN not set")
    for headers in ({}, {"Authorization": "Bearer invalid-token"}):
        response = httpx.get(f"{base_url}/me", headers=headers, timeout=10.0)
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"
        assert response.headers["www-authenticate"].lower().startswith("bearer")
