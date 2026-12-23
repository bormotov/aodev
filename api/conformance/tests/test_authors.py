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


def _request(
    method: str, url: str, *, headers: dict[str, str] | None = None, **kwargs: object
) -> httpx.Response:
    response = httpx.request(
        method, url, headers={**auth_headers(), **(headers or {})}, timeout=10.0, **kwargs
    )
    assert response.is_success, response.text
    return response


def _identity(participant: dict) -> tuple[str, str]:
    return participant["kind"], participant["id"]


def _membership(session: dict) -> dict[str, dict]:
    """The fixed pair, keyed by kind, with unique opaque IDs."""
    declared = session["session_participants"]
    assert len(declared) == 2, declared
    members = {participant["kind"]: participant for participant in declared}
    assert set(members) == {"user", "agent"}, declared
    assert len({participant["id"] for participant in declared}) == 2, declared
    assert "agent_id" not in members["user"], members
    return members


def _stream(url: str, *, after: str | None = None) -> list[tuple[str, dict]]:
    response = _request("GET", url, headers={"Last-Event-ID": after} if after else None)
    return [
        (
            next(line[3:].strip() for line in frame.splitlines() if line.startswith("id:")),
            json.loads(
                next(line[5:].strip() for line in frame.splitlines() if line.startswith("data:"))
            ),
        )
        for frame in response.text.replace("\r\n", "\n").split("\n\n")
        if any(line.startswith("data:") for line in frame.splitlines())
    ]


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
    members = _membership(session)
    assert members["agent"]["agent_id"] == session["agent_id"]
    session_url = f"{base_url}/sessions/{session['id']}"

    rejected = httpx.post(
        f"{session_url}/turns",
        headers=auth_headers(),
        json={"text": "forged", "author": {"kind": "human", "id": "other"}},
    )
    assert rejected.status_code == 400
    assert rejected.json()["code"] == "validation_error"

    turn = _request("POST", f"{session_url}/turns", json={"text": "/tool echo hello"}).json()
    events = [event for _, event in _stream(f"{session_url}/turns/{turn['id']}/events")]
    assert any(event["type"] == "turn.finished" for event in events)
    recall = next(event for event in events if event["type"] == "memory.recalled")
    assert recall["author"]["kind"] == "memory"
    # Recall is not a local participant contribution.
    assert "participant_id" not in recall
    memory_identity = _identity(recall["author"])
    assert memory_identity[1]
    call = next(event for event in events if event["type"] == "tool.called")
    returned = next(event for event in events if event["type"] == "tool.returned")
    result = returned["message"]
    assert result["tool_call_id"] == call["tool_call"]["id"] == returned["tool_call_id"]
    assert _identity(call["author"]) == _identity(agent)
    assert call["tool_author"] == returned["author"] == result["author"]
    assert result["author"]["kind"] == "tool"
    # The tool is a producer distinct from the agent that called it.
    assert _identity(result["author"]) != _identity(agent)
    # Attribution names the responsible member, not the tool producer.
    assert call["participant_id"] == call["tool_call"]["participant_id"]
    assert returned["participant_id"] == result["participant_id"] == members["agent"]["id"]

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
    assert messages[0]["participant_id"] == members["user"]["id"]
    assert all(
        message["participant_id"] == members["agent"]["id"]
        for message in messages
        if message["role"] in {"assistant", "tool"}
    )
    assert all(
        _identity(message["author"]) == _identity(agent)
        for message in messages
        if message["role"] == "assistant"
    )
    by_id = {message["id"]: message for message in messages}
    for event in events:
        if event["type"].startswith("model."):
            assert _identity(event["author"]) == _identity(agent)
        if "message" in event:
            assert event["author"] == event["message"]["author"]
            assert event["author"] == by_id[event["message"]["id"]]["author"]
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
    assert memory_identity not in authors
    for representation in representations:
        jsonschema.validate(representation, SESSION_SCHEMA)
        # Membership is independent of history and never changes.
        assert _membership(representation) == members
        participants = [_identity(participant) for participant in representation["participants"]]
        assert len(participants) == len(set(participants))
        assert authors <= set(participants)
        assert _identity(agent) in participants
        assert memory_identity not in participants


def test_reasoning_replay_has_its_own_author(base_url: str) -> None:
    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    session_url = f"{base_url}/sessions/{session['id']}"
    turn = _request("POST", f"{session_url}/turns", json={"text": "/think example"}).json()
    stream_url = f"{session_url}/turns/{turn['id']}/events"
    events = _stream(stream_url)
    index = next(i for i, (_, event) in enumerate(events) if event["type"] == "model.requested")
    request_id, request = events[index]
    replay = _stream(stream_url, after=request_id)
    assert replay == events[index + 1 :]
    assert all(event["text"] for _, event in events if event["type"] == "model.delta")
    _, reasoning = replay[0]
    assert (reasoning["type"], reasoning["part"]) == ("model.delta", "reasoning")
    response = next(event for _, event in replay if event["type"] == "model.responded")
    history = _request("GET", f"{session_url}/messages").json()["items"]
    stored = next(message for message in history if message["id"] == response["message"]["id"])
    assert stored["generation"]["usage"] == {"prompt_tokens": 12, "completion_tokens": 24}
    assert response["author"] == response["message"]["author"] == stored["author"]
    assert request["author"] == reasoning["author"] == stored["author"]
    assert all(
        event["author"] == stored["author"] for _, event in replay if event["type"] == "model.delta"
    )


def test_backend_failure_source_matches_producer_and_persisted_turn(base_url: str) -> None:
    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    session_url = f"{base_url}/sessions/{session['id']}"
    turn = _request("POST", f"{session_url}/turns", json={"text": "/fail"}).json()
    assert "source" not in turn
    turn_url = f"{session_url}/turns/{turn['id']}"
    events = [event for _, event in _stream(f"{turn_url}/events")]
    assert events[-1]["type"] == "turn.failed"
    failed = events[-1]
    expected_source = next(
        event["author"] for event in events if event["type"] == "model.requested"
    )
    stored = _request("GET", turn_url).json()
    assert failed["turn"]["reason"] == stored["reason"] == "backend_error"
    assert failed["source"] == failed["turn"]["source"] == stored["source"] == expected_source
    assert failed["turn"]["detail"] == stored["detail"]
    assert failed["turn"]["error_kind"] == stored["error_kind"] == "server_error"


def test_tool_failure_returns_diagnostic_and_turn_finishes(base_url: str) -> None:
    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    session_url = f"{base_url}/sessions/{session['id']}"
    turn = _request("POST", f"{session_url}/turns", json={"text": "/tool fail example"}).json()
    assert "source" not in turn
    turn_url = f"{session_url}/turns/{turn['id']}"
    events = [event for _, event in _stream(f"{turn_url}/events")]
    assert not any(event["type"] == "turn.failed" for event in events)
    called = next(event for event in events if event["type"] == "tool.called")
    returned = next(event for event in events if event["type"] == "tool.returned")
    assert events[-1]["type"] == "turn.finished"
    assert events[-1]["turn"]["status"] == "finished"
    diagnostic = returned["message"]
    assert diagnostic["role"] == "tool"
    assert diagnostic["tool_call_id"] == returned["tool_call_id"] == called["tool_call"]["id"]
    assert returned["tool_result"] == "[tool error] The conformance tool failed as requested."
    assert diagnostic["content"] == [{"type": "text", "text": returned["tool_result"]}]
    assert returned["author"] == diagnostic["author"]
    assert returned["author"] != called["tool_author"]
    history = _request("GET", f"{session_url}/messages").json()["items"]
    assert diagnostic in history
    stored = _request("GET", turn_url).json()
    assert stored["status"] == "finished"
    assert "source" not in stored


def test_step_limit_failure_source_matches_agent(base_url: str) -> None:
    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    session_url = f"{base_url}/sessions/{session['id']}"
    turn = _request(
        "POST",
        f"{session_url}/turns",
        json={"text": "/tool echo example", "overrides": {"max_steps": 1}},
    ).json()
    events = [event for _, event in _stream(f"{session_url}/turns/{turn['id']}/events")]
    failed = events[-1]
    assert failed["type"] == "turn.failed"
    assert failed["turn"]["reason"] == "max_steps_exceeded"
    request = next(event for event in events if event["type"] == "model.requested")
    stored = _request("GET", f"{session_url}/turns/{turn['id']}").json()
    assert failed["source"] == failed["turn"]["source"] == stored["source"] == request["author"]


def test_viewer_requires_credentials_when_configured(base_url: str) -> None:
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("CONFORMANCE_TOKEN not set")
    for headers in ({}, {"Authorization": "Bearer invalid-token"}):
        response = httpx.get(f"{base_url}/me", headers=headers, timeout=10.0)
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"
        assert response.headers["www-authenticate"].lower().startswith("bearer")


def test_membership_is_stable_while_legacy_participants_grow(base_url: str) -> None:
    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    members = _membership(session)
    session_url = f"{base_url}/sessions/{session['id']}"
    turn = _request("POST", f"{session_url}/turns", json={"text": "/tool echo hi"}).json()
    events = [event for _, event in _stream(f"{session_url}/turns/{turn['id']}/events")]
    assert any(event["type"] == "turn.finished" for event in events)

    # Page the whole transcript one message at a time: membership never depends
    # on how much history a client has read.
    messages = []
    params: dict[str, object] = {"limit": 1}
    while True:
        page = _request("GET", f"{session_url}/messages", params=params).json()
        messages.extend(page["items"])
        assert _membership(_request("GET", session_url).json()) == members
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]

    updated = _request("PATCH", session_url, json={"title": "Renamed"}).json()
    fetched = _request("GET", session_url).json()
    listed = next(
        item
        for item in _request("GET", f"{base_url}/sessions").json()["items"]
        if item["id"] == session["id"]
    )
    for representation in (updated, fetched, listed):
        assert _membership(representation) == members

    # The legacy list still grows with every persisted author, tools included.
    legacy = {_identity(participant) for participant in fetched["participants"]}
    authors = {_identity(message["author"]) for message in messages}
    assert authors <= legacy
    assert any(kind == "tool" for kind, _ in legacy)


def test_forged_membership_attribution_is_rejected_without_changes(base_url: str) -> None:
    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    members = _membership(session)
    session_url = f"{base_url}/sessions/{session['id']}"
    history = _request("GET", f"{session_url}/messages").json()

    for payload in (
        {"text": "forged", "participant_id": members["user"]["id"]},
        {
            "text": "forged",
            "content": [
                {"type": "text", "text": "forged", "participant_id": members["agent"]["id"]}
            ],
        },
    ):
        response = httpx.post(f"{session_url}/turns", headers=auth_headers(), json=payload)
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"

    forged = {
        "kind": "user",
        "id": "forged-member",
    }
    created = httpx.post(
        f"{base_url}/sessions",
        headers=auth_headers(),
        json={"backend_id": "conformance", "session_participants": [forged]},
    )
    assert created.status_code == 400, created.text
    assert created.json()["code"] == "validation_error"
    patched = httpx.patch(
        session_url,
        headers=auth_headers(),
        json={"session_participants": list(members.values())},
    )
    assert patched.status_code == 400, patched.text
    assert patched.json()["code"] == "validation_error"

    # Rejected writes changed nothing.
    assert _request("GET", f"{session_url}/messages").json() == history
    assert _membership(_request("GET", session_url).json()) == members
