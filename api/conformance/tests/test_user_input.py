"""Black-box checks for the optional user-input capability.

Drives the deterministic ``/ask-user`` conformance fixture over HTTP: event
ordering and schema validation, reload and replay during a wait, busy
protection, input validation, both resolution paths (answer and dismissal),
stale and unknown requests, cancellation, and exactly one linked result.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path

import httpx
import pytest
from conftest import auth_headers
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
TERMINAL_EVENTS = {"turn.finished", "turn.failed", "turn.cancelled"}


@cache
def validator(schema: str) -> Draft202012Validator:
    # Register every shared schema so cross-file $refs (event -> request,
    # page -> request) resolve inside the standalone validator.
    registry = Registry().with_resources(
        (spec["$id"], Resource.from_contents(spec))
        for spec in (json.loads(path.read_text()) for path in sorted(SCHEMAS.glob("*.json")))
    )
    return Draft202012Validator(
        json.loads((SCHEMAS / f"{schema}.json").read_text()),
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def assert_json(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    expected_type = "application/problem+json" if schema == "problem" else "application/json"
    assert response.headers["content-type"].split(";")[0] == expected_type
    body = response.json()
    validator(schema).validate(body)
    return body


def assert_problem(response: httpx.Response, status: int, code: str) -> dict:
    body = assert_json(response, status, "problem")
    assert (body["status"], body["code"]) == (status, code)
    return body


@pytest.fixture
def user_input_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "user-input" not in info["capabilities"]:
            pytest.skip("implementation does not advertise user-input")
        yield client


# -- helpers ------------------------------------------------------------


def create_session(client: httpx.Client) -> dict:
    response = client.post(
        "/sessions",
        json={"system_prompt": "", "backend_id": "conformance", "max_steps": 8},
    )
    return assert_json(response, 201, "session")


def start_ask_turn(client: httpx.Client, session: dict) -> dict:
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/ask-user"})
    return assert_json(response, 202, "turn")


def pending_items(client: httpx.Client, session: dict) -> list:
    response = client.get(f"/sessions/{session['id']}/user-input")
    return assert_json(response, 200, "user_input_page")["items"]


def answer_request(client: httpx.Client, session: dict, request: dict, body: dict) -> dict:
    response = client.post(
        f"/sessions/{session['id']}/user-input/{request['id']}/answer", json=body
    )
    return assert_json(response, 202, "user_input_resolution")


def dismiss_request(client: httpx.Client, session: dict, request: dict) -> dict:
    response = client.post(f"/sessions/{session['id']}/user-input/{request['id']}/dismiss")
    return assert_json(response, 202, "user_input_resolution")


def session_detail(client: httpx.Client, session: dict) -> dict:
    response = client.get(f"/sessions/{session['id']}")
    return assert_json(response, 200, "session")


def mixed_answer(request: dict) -> dict:
    """One entry per question, mixing selections and free text across questions."""
    questions = request["questions"]
    entries = []
    for index, question in enumerate(questions):
        if index == len(questions) - 1:
            entries.append({"question_id": question["id"], "text": "Free text answer."})
            continue
        count = 2 if question["mode"] == "multiple" else 1
        entries.append(
            {
                "question_id": question["id"],
                "option_ids": [option["id"] for option in question["options"][:count]],
            }
        )
    return {"answers": entries}


def ask_call_ids(messages: list) -> list:
    ids = []
    for message in messages:
        if message["role"] != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            if call["name"] == "ask_user":
                ids.append(call["id"])
    return ids


def linked_results(client: httpx.Client, session: dict, call_id: str) -> list:
    return [
        m
        for m in _messages(client, session)
        if m["role"] == "tool" and m["tool_call_id"] == call_id
    ]


def _messages(client: httpx.Client, session: dict) -> list:
    items: list = []
    cursor = None
    while True:
        params = {"limit": 200}
        if cursor is not None:
            params["cursor"] = cursor
        page = client.get(f"/sessions/{session['id']}/messages", params=params)
        assert page.status_code == 200, page.text
        body = page.json()
        items.extend(body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            return items


@contextmanager
def open_stream(
    client: httpx.Client, session: dict, turn_id: str, *, last_event_id: str | None = None
):
    """Open the turn event stream and yield a generator of parsed SSE records."""
    headers = {"Accept": "text/event-stream"}
    if last_event_id is not None:
        headers["Last-Event-ID"] = last_event_id
    with client.stream(
        "GET",
        f"/sessions/{session['id']}/turns/{turn_id}/events",
        headers=headers,
        timeout=httpx.Timeout(10, read=60),
    ) as response:
        assert response.status_code == 200, response.read()

        def records() -> Iterator[dict]:
            record: dict = {}
            for line in response.iter_lines():
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    record["event"] = line[len("event:") :].strip()
                elif line.startswith("id:"):
                    record["id"] = line[len("id:") :].strip()
                elif line.startswith("data:"):
                    record["data"] = json.loads(line[len("data:") :].strip())
                elif not line and record:
                    yield record
                    record = {}

        yield records()


def read_until(records: Iterator[dict], event_type: str) -> list:
    collected = []
    for record in records:
        collected.append(record)
        if record["event"] == event_type:
            return collected
    raise AssertionError(f"stream closed before {event_type}")


def read_until_terminal(records: Iterator[dict]) -> list:
    collected = []
    for record in records:
        collected.append(record)
        if record["event"] in TERMINAL_EVENTS:
            return collected
    raise AssertionError("stream closed before a terminal event")


# -- tests --------------------------------------------------------------


def test_request_and_resolution_events_are_ordered_and_schemas_hold(
    user_input_api: httpx.Client,
) -> None:
    """Observe a request and its resolution on one stream with stable identifiers."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        collected = read_until(records, "user_input.requested")
        requested = collected[-1]
        validator("event").validate(requested["data"])
        validator("user_input_request").validate(requested["data"]["request"])
        assert requested["data"]["turn_id"] == turn["id"]

        # Event and discovery agree on ids, order and display data.
        request = requested["data"]["request"]
        assert pending_items(client, session) == [request]

        receipt = answer_request(client, session, request, mixed_answer(request))
        later = read_until(records, "user_input.resolved")
        resolved = later[-1]
        validator("event").validate(resolved["data"])
        assert resolved["data"]["request"] == request
        assert resolved["data"]["outcome"] == receipt["outcome"] == "answered"

        # Ordering: the request precedes its resolution, which precedes the
        # terminal event of the resumed turn, with increasing event ids.
        tail = read_until_terminal(records)
        terminal = tail[-1]
        assert terminal["event"] == "turn.finished"
        ids = [int(r["id"]) for r in [*collected, *later, *tail] if "id" in r]
        assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_reload_and_replay_during_a_wait(user_input_api: httpx.Client) -> None:
    """A reload sees the wait; a replayed stream receives later events."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        requested = read_until(records, "user_input.requested")[-1]

        # Reload during the wait: the session keeps its turn and flags the wait.
        detail = session_detail(client, session)
        assert detail["waiting_for_user"] is True
        assert detail["active_turn_id"] == turn["id"]
        listed = client.get("/sessions").json()
        listed_session = next(s for s in listed["items"] if s["id"] == session["id"])
        validator("session").validate(listed_session)
        assert listed_session["waiting_for_user"] is True

        # Discovery works independently of stream retention.
        assert pending_items(client, session) == [requested["data"]["request"]]

        # Replay from the request event: subsequent events arrive with ids
        # above the already-seen one, across streams.
        request = requested["data"]["request"]
        with open_stream(client, session, turn["id"], last_event_id=requested["id"]) as replayed:
            receipt = dismiss_request(client, session, request)
            tail = read_until_terminal(replayed)
            resolved = next(r for r in tail if r["event"] == "user_input.resolved")
            assert int(resolved["id"]) > int(requested["id"])
            assert resolved["data"]["request"] == request
            assert resolved["data"]["outcome"] == receipt["outcome"] == "dismissed"
            assert tail[-1]["event"] == "turn.finished"


def test_busy_protection_during_a_wait(user_input_api: httpx.Client) -> None:
    """A waiting session reserves its session: no new turn, no deletion."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        read_until(records, "user_input.requested")

        second = client.post(f"/sessions/{session['id']}/turns", json={"text": "hello"})
        assert_problem(second, 409, "session_busy")
        deleted = client.delete(f"/sessions/{session['id']}")
        assert_problem(deleted, 409, "session_busy")

        request = pending_items(client, session)[0]
        dismiss_request(client, session, request)
        read_until_terminal(records)


def test_invalid_answers_leave_the_request_pending(user_input_api: httpx.Client) -> None:
    """Invalid submissions return validation_error and never resolve the wait."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        read_until(records, "user_input.requested")
        request = pending_items(client, session)[0]
        questions = request["questions"]
        first = questions[0]

        invalid = [
            # Empty submission.
            {"answers": []},
            # Omitted question.
            {"answers": [{"question_id": q["id"], "text": "x"} for q in questions[:-1]]},
            # Options and text combined in one entry.
            {
                "answers": [
                    {"question_id": q["id"], "text": "x", "option_ids": [q["options"][0]["id"]]}
                    for q in questions
                ]
            },
            # Foreign option identifier.
            {
                "answers": [
                    {"question_id": q["id"], "option_ids": ["opt-foreign"]}
                    if i == 0
                    else {"question_id": q["id"], "text": "x"}
                    for i, q in enumerate(questions)
                ]
            },
            # Unknown body field.
            {"answers": mixed_answer(request)["answers"], "extra": 1},
        ]
        if len(questions) >= 2:
            # A question answered twice instead of covering all questions.
            invalid.append(
                {
                    "answers": [
                        {"question_id": first["id"], "text": "x"},
                        {"question_id": first["id"], "text": "y"},
                    ]
                }
            )
        single = next(
            (q for q in questions if q["mode"] == "single" and len(q["options"]) >= 2), None
        )
        if single is not None:
            # Violated single-choice cardinality.
            invalid.append(
                {
                    "answers": [
                        {
                            "question_id": single["id"],
                            "option_ids": [o["id"] for o in single["options"][:2]],
                        }
                    ]
                    + [{"question_id": q["id"], "text": "x"} for q in questions if q is not single]
                }
            )

        for body in invalid:
            response = client.post(
                f"/sessions/{session['id']}/user-input/{request['id']}/answer", json=body
            )
            assert_problem(response, 400, "validation_error")
            assert pending_items(client, session) == [request]
            assert session_detail(client, session)["waiting_for_user"] is True

        dismiss_request(client, session, request)
        read_until_terminal(records)


def test_answer_resumes_the_turn_with_one_linked_result(user_input_api: httpx.Client) -> None:
    """A mixed submission resolves the wait and yields exactly one tool result."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        before_answer = read_until(records, "user_input.requested")
        request = before_answer[-1]["data"]["request"]
        assert request["turn_id"] == turn["id"]

        receipt = answer_request(client, session, request, mixed_answer(request))
        assert (receipt["request_id"], receipt["turn_id"]) == (request["id"], turn["id"])
        assert receipt["outcome"] == "answered"

        resolution = read_until(records, "user_input.resolved")
        assert resolution[-1]["data"]["outcome"] == "answered"
        after_answer = read_until_terminal(records)
        assert after_answer[-1]["event"] == "turn.finished"
        assert after_answer[-1]["data"]["turn"]["id"] == turn["id"]
        for record in before_answer + resolution + after_answer:
            data = record["data"]
            assert data["turn_id"] == turn["id"]
            if "message" in data:
                assert data["message"]["turn_id"] == turn["id"]

        # The request disappears and the session stops waiting.
        assert pending_items(client, session) == []
        detail = session_detail(client, session)
        assert detail["waiting_for_user"] is False

        # Exactly one result linked to the original tool call.
        messages = _messages(client, session)
        call_id = ask_call_ids(messages)[-1]
        (result,) = linked_results(client, session, call_id)
        assert result["turn_id"] == turn["id"]
        assert all(message["turn_id"] == turn["id"] for message in messages)


def test_dismissal_records_one_declined_result(user_input_api: httpx.Client) -> None:
    """Dismissal resolves the wait with one declined result and no answer text."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        requested = read_until(records, "user_input.requested")[-1]
        request = requested["data"]["request"]

        receipt = dismiss_request(client, session, request)
        assert (receipt["request_id"], receipt["turn_id"]) == (request["id"], turn["id"])
        assert receipt["outcome"] == "dismissed"

        resolved = read_until(records, "user_input.resolved")[-1]
        assert resolved["data"]["outcome"] == "dismissed"
        assert read_until_terminal(records)[-1]["event"] == "turn.finished"
        assert pending_items(client, session) == []

        # Exactly one result linked to the original tool call.
        call_id = ask_call_ids(_messages(client, session))[-1]
        assert len(linked_results(client, session, call_id)) == 1


def test_stale_and_unknown_requests(user_input_api: httpx.Client) -> None:
    """Resolved requests answer 409; unknown or foreign requests answer 404."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        read_until(records, "user_input.requested")
        request = pending_items(client, session)[0]
        dismiss_request(client, session, request)
        read_until_terminal(records)

        # Stale: the request was resolved already.
        retry = client.post(
            f"/sessions/{session['id']}/user-input/{request['id']}/answer",
            json=mixed_answer(request),
        )
        assert_problem(retry, 409, "user_input_not_pending")
        retry_dismiss = client.post(f"/sessions/{session['id']}/user-input/{request['id']}/dismiss")
        assert_problem(retry_dismiss, 409, "user_input_not_pending")

        # Unknown request in a known session.
        unknown = client.post(
            f"/sessions/{session['id']}/user-input/uir-does-not-exist/answer",
            json=mixed_answer(request),
        )
        assert_problem(unknown, 404, "user_input_not_found")

        # A request outside the session is unknown to the caller.
        other_session = create_session(client)
        other_turn = start_ask_turn(client, other_session)
        with open_stream(client, other_session, other_turn["id"]) as other_records:
            read_until(other_records, "user_input.requested")
            other_request = pending_items(client, other_session)[0]
            foreign = client.post(
                f"/sessions/{session['id']}/user-input/{other_request['id']}/answer",
                json=mixed_answer(other_request),
            )
            assert_problem(foreign, 404, "user_input_not_found")
            # Unknown session.
            missing = client.post(
                f"/sessions/sess-does-not-exist/user-input/{other_request['id']}/answer",
                json=mixed_answer(other_request),
            )
            assert_problem(missing, 404, "session_not_found")
            dismiss_request(client, other_session, other_request)
            read_until_terminal(other_records)

        # The retries added no second result to the resolved request's turn.
        call_id = ask_call_ids(_messages(client, session))[-1]
        assert len(linked_results(client, session, call_id)) == 1


def test_cancel_a_waiting_turn(user_input_api: httpx.Client) -> None:
    """Cancellation releases the session and keeps the recorded question."""
    client = user_input_api
    session = create_session(client)
    turn = start_ask_turn(client, session)

    with open_stream(client, session, turn["id"]) as records:
        requested = read_until(records, "user_input.requested")[-1]
        request = requested["data"]["request"]

        cancelled = client.post(f"/sessions/{session['id']}/turns/{turn['id']}/cancel")
        turn_body = assert_json(cancelled, 200, "turn")
        assert turn_body["status"] == "cancelled"

        # The stream closes following turn.cancelled.
        terminal = read_until_terminal(records)[-1]
        assert terminal["event"] == "turn.cancelled"

        # The session is released and the request can no longer be answered.
        assert pending_items(client, session) == []
        detail = session_detail(client, session)
        assert detail["waiting_for_user"] is False
        late = client.post(
            f"/sessions/{session['id']}/user-input/{request['id']}/answer",
            json=mixed_answer(request),
        )
        assert_problem(late, 409, "user_input_not_pending")
        late_dismiss = client.post(f"/sessions/{session['id']}/user-input/{request['id']}/dismiss")
        assert_problem(late_dismiss, 409, "user_input_not_pending")

        # The recorded question stays in history with at most one linked result.
        call_ids = ask_call_ids(_messages(client, session))
        assert call_ids
        assert len(linked_results(client, session, call_ids[-1])) <= 1
