"""HTTP checks for runtime-issued, reusable tool approvals."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest
from conftest import auth_headers
from test_user_input import TERMINAL_EVENTS, assert_json, assert_problem, create_session, validator


@pytest.fixture
def approval_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "tool-approvals" not in info["capabilities"]:
            pytest.skip("implementation does not advertise tool-approvals")
        yield client


@contextmanager
def stream(client: httpx.Client, session_id: str, turn_id: str):
    with client.stream(
        "GET",
        f"/sessions/{session_id}/turns/{turn_id}/events",
        headers={"Accept": "text/event-stream"},
        timeout=httpx.Timeout(10, read=60),
    ) as response:
        assert response.status_code == 200, response.read()

        def records():
            fields: dict[str, str] = {}
            for line in response.iter_lines():
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    fields["event"] = line[6:].strip()
                elif line.startswith("data:"):
                    fields["data"] = json.loads(line[5:].strip())
                elif not line and fields:
                    yield fields
                    fields = {}

        yield records()


def until(records, *event_names: str) -> list[dict]:
    result = []
    for record in records:
        result.append(record)
        if record["event"] in event_names:
            return result
    raise AssertionError(f"stream closed before one of {event_names}")


def start(client: httpx.Client, session: dict, case: str) -> dict:
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": f"/approval {case}"})
    return assert_json(response, 202, "turn")


def approvals(client: httpx.Client, session: dict) -> list[dict]:
    return assert_json(
        client.get(f"/sessions/{session['id']}/tool-approvals"), 200, "tool_approval_page"
    )["items"]


def pending_requests(client: httpx.Client, session: dict) -> list[dict]:
    return assert_json(
        client.get(f"/sessions/{session['id']}/tool-approval-requests"),
        200,
        "tool_approval_request_page",
    )["items"]


def wait_for_pending_user_input(client: httpx.Client, session: dict) -> list[dict]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        page = assert_json(
            client.get(f"/sessions/{session['id']}/user-input"), 200, "user_input_page"
        )
        if page["items"]:
            return page["items"]
        time.sleep(0.05)
    return []


def answer(client: httpx.Client, session: dict, request: dict, decision: str) -> dict:
    return assert_json(
        client.post(
            f"/sessions/{session['id']}/tool-approvals/{request['id']}/answer",
            json={"decision": decision},
        ),
        202,
        "tool_approval_resolution",
    )


def test_allow_once_does_not_create_reusable_approval(approval_api: httpx.Client) -> None:
    session = create_session(approval_api)
    turn = start(approval_api, session, "echo-a")
    with stream(approval_api, session["id"], turn["id"]) as records:
        events = until(records, "tool_approval.requested")
        request = events[-1]["data"]["approval_request"]
        validator("tool_approval_request").validate(request)
        assert pending_requests(approval_api, session) == [request]
        assert request["tool_name"] == "echo"
        assert request["eligible_for_reuse"] is True
        answer(approval_api, session, request, "allow_once")
        events += until(records, *TERMINAL_EVENTS)
    assert approvals(approval_api, session) == []
    calls = [event["data"] for event in events if event["event"] == "tool.called"]
    assert len(calls) == 1
    assert "approval_id" not in calls[0]["tool_call"]


def test_reusable_answer_lists_revokes_and_attributes_calls(approval_api: httpx.Client) -> None:
    session = create_session(approval_api)
    first = start(approval_api, session, "echo-a")
    with stream(approval_api, session["id"], first["id"]) as records:
        request = until(records, "tool_approval.requested")[-1]["data"]["approval_request"]
        assert pending_requests(approval_api, session) == [request]
        resolution = answer(approval_api, session, request, "allow_in_session")
        assert answer(approval_api, session, request, "allow_in_session") == resolution
        assert_problem(
            approval_api.post(
                f"/sessions/{session['id']}/tool-approvals/{request['id']}/answer",
                json={"decision": "deny"},
            ),
            409,
            "tool_approval_not_pending",
        )
        until(records, *TERMINAL_EVENTS)
    assert resolution["outcome"] == "allow_in_session"
    approval_id = resolution["approval_id"]
    assert [item["id"] for item in approvals(approval_api, session)] == [approval_id]

    second = start(approval_api, session, "echo-a")
    with stream(approval_api, session["id"], second["id"]) as records:
        second_events = until(records, *TERMINAL_EVENTS)
    calls = [event["data"] for event in second_events if event["event"] == "tool.called"]
    assert calls, [event["event"] for event in second_events]
    called = calls[0]
    assert called["tool_call"]["approval_id"] == approval_id

    other = start(approval_api, session, "echo-b")
    with stream(approval_api, session["id"], other["id"]) as records:
        other_request = until(records, "tool_approval.requested")[-1]["data"]["approval_request"]
        assert pending_requests(approval_api, session) == [other_request]
        answer(approval_api, session, other_request, "deny")
        until(records, *TERMINAL_EVENTS)
    assert other_request["tool_id"] != request["tool_id"]
    assert other_request["tool_name"] == request["tool_name"]

    deleted = approval_api.delete(f"/sessions/{session['id']}/tool-approvals/{approval_id}")
    assert deleted.status_code == 204, deleted.text
    assert approvals(approval_api, session) == []
    assert any(
        event["data"].get("tool_call", {}).get("approval_id") == approval_id
        for event in second_events
    )


def test_current_policy_precedes_reusable_approval(approval_api: httpx.Client) -> None:
    session = create_session(approval_api)
    turn = start(approval_api, session, "forbidden")
    with stream(approval_api, session["id"], turn["id"]) as records:
        events = until(records, *TERMINAL_EVENTS)
    assert not any(event["event"] == "tool_approval.requested" for event in events)
    assert not any(event["event"] == "tool.called" for event in events)
    assert approvals(approval_api, session) == []


def test_structured_informational_answers_create_no_approval(approval_api: httpx.Client) -> None:
    info = assert_json(approval_api.get("/info"), 200, "info")
    if "user-input" not in info["capabilities"]:
        pytest.skip("implementation does not advertise user-input")
    session = create_session(approval_api)
    turn = approval_api.post(f"/sessions/{session['id']}/turns", json={"text": "/ask-user"})
    assert_json(turn, 202, "turn")
    items = wait_for_pending_user_input(approval_api, session)
    assert len(items) == 1
    request = items[0]
    answers = []
    for question in request["questions"]:
        answers.append({"question_id": question["id"], "text": "Informational response."})
    accepted = approval_api.post(
        f"/sessions/{session['id']}/user-input/{request['id']}/answer", json={"answers": answers}
    )
    assert_json(accepted, 202, "user_input_resolution")
    assert approvals(approval_api, session) == []


def test_ineligible_tool_cannot_receive_reusable_approval(approval_api: httpx.Client) -> None:
    session = create_session(approval_api)
    turn = start(approval_api, session, "command")
    with stream(approval_api, session["id"], turn["id"]) as records:
        request = until(records, "tool_approval.requested")[-1]["data"]["approval_request"]
    assert request["eligible_for_reuse"] is False
    response = approval_api.post(
        f"/sessions/{session['id']}/tool-approvals/{request['id']}/answer",
        json={"decision": "allow_in_session"},
    )
    assert_problem(response, 409, "tool_approval_ineligible")
    approval_api.post(f"/sessions/{session['id']}/turns/{turn['id']}/cancel")
