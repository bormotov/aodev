"""Black-box checks for the optional stream-repetition-detection capability.

Drives the reserved ``/repeat`` conformance fixture over HTTP: ordered
interruption and terminal events, replay after the last model delta, the
durable interruption record in transcript history, failed turn attribution,
and the session accepting a later user turn. The cases only speak HTTP and
validate against the contract schemas; they fail when the interruption event
or the stored metadata is omitted.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import httpx
import pytest
from conftest import auth_headers
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
TERMINAL_EVENTS = {"turn.finished", "turn.failed", "turn.cancelled"}
MAX_SAMPLE_CODE_POINTS = 80


@cache
def validator(schema: str) -> Draft202012Validator:
    # Register every shared schema so cross-file $refs (event -> message,
    # event -> turn) resolve inside the standalone validator.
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
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body = response.json()
    validator(schema).validate(body)
    return body


def parse_sse(text: str) -> list[tuple[str | None, dict]]:
    """Return ``(sse id, event)`` pairs from a Server-Sent Events body."""
    events: list[tuple[str | None, dict]] = []
    event_id: str | None = None
    data_lines: list[str] = []
    for line in text.splitlines():
        if not line or line.startswith(":"):
            if data_lines:
                events.append((event_id, json.loads("\n".join(data_lines))))
                data_lines = []
                event_id = None
            continue
        field, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if field == "id":
            event_id = value
        elif field == "data":
            data_lines.append(value)
    if data_lines:
        events.append((event_id, json.loads("\n".join(data_lines))))
    return events


@pytest.fixture
def repetition_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=30) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "stream-repetition-detection" not in info["capabilities"]:
            pytest.skip("implementation does not advertise stream-repetition-detection")
        backends = client.get("/backends").json()["backends"]
        if not any(backend["id"] == "conformance" for backend in backends):
            pytest.skip("requires deterministic conformance backend")
        yield client


# -- helpers ----------------------------------------------------------------


def create_session(client: httpx.Client) -> dict:
    response = client.post(
        "/sessions", json={"system_prompt": "", "backend_id": "conformance", "max_steps": 8}
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def run_repeat_turn(
    client: httpx.Client, session: dict
) -> tuple[dict, list[tuple[str | None, dict]]]:
    """Start the reserved ``/repeat`` turn and read its stream to completion."""
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/repeat"})
    assert response.status_code == 202, response.text
    turn = response.json()
    stream = client.get(f"/sessions/{session['id']}/turns/{turn['id']}/events")
    assert stream.status_code == 200, stream.text
    return turn, parse_sse(stream.text)


def interrupted_event(events: list[tuple[str | None, dict]]) -> dict:
    matches = [event for _, event in events if event["type"] == "model.interrupted"]
    assert len(matches) == 1, f"expected exactly one model.interrupted, got {len(matches)}"
    validator("event").validate(matches[0])
    return matches[0]


def terminal_event(events: list[tuple[str | None, dict]]) -> tuple[str | None, dict]:
    matches = [(sse_id, event) for sse_id, event in events if event["type"] in TERMINAL_EVENTS]
    assert len(matches) == 1, f"expected exactly one terminal event, got {len(matches)}"
    return matches[0]


def interrupted_message(client: httpx.Client, session: dict) -> dict:
    listing = client.get(f"/sessions/{session['id']}/messages", params={"limit": 200})
    assert listing.status_code == 200, listing.text
    items = listing.json()["items"]
    for item in items:
        validator("message").validate(item)
    matches = [
        message
        for message in items
        if message["role"] == "assistant"
        and (message.get("generation") or {}).get("finish_reason") == "interrupted"
    ]
    assert len(matches) == 1, "expected exactly one interrupted assistant message"
    return matches[0]


def part_text(message: dict, part: str) -> str:
    return "".join(piece["text"] for piece in message["content"] if piece.get("type") == part)


# -- tests -----------------------------------------------------------------


def test_repeat_publishes_ordered_interruption_and_terminal_failure(
    repetition_api: httpx.Client,
) -> None:
    """The stream carries one model.interrupted before one turn.failed."""
    session = create_session(repetition_api)
    turn, events = run_repeat_turn(repetition_api, session)

    record = interrupted_event(events)
    sse_id, terminal = terminal_event(events)
    assert sse_id is not None

    assert record["type"] == "model.interrupted"
    validator("event").validate(terminal)
    assert terminal["type"] == "turn.failed"
    record_index = next(i for i, (_, event) in enumerate(events) if event is record)
    terminal_index = next(i for i, (_, event) in enumerate(events) if event is terminal)
    assert record_index < terminal_index

    # The interruption record names the turn, step, author, message and cause.
    assert record["turn_id"] == terminal["turn_id"] == turn["id"]
    assert record["step"] >= 1
    assert record["author"]["kind"]
    assert record["message_id"]
    interruption = record["interruption"]
    assert interruption["kind"] == "repetition_detected"
    assert interruption["part"] in {"text", "reasoning"}
    assert interruption["sample"]
    assert len(interruption["sample"]) <= MAX_SAMPLE_CODE_POINTS

    # The terminal failure reports the interruption cause without a backend error.
    stored = assert_json(
        repetition_api.get(f"/sessions/{session['id']}/turns/{terminal['turn_id']}"),
        200,
        "turn",
    )
    for failed in (terminal["turn"], stored):
        assert failed["status"] == "failed"
        assert failed["reason"] == "repetition_detected"
        assert failed["detail"]
        assert not failed.get("error_kind")

    # Failed turn attribution agrees everywhere and names the turn agent.
    assert "source" in terminal and "source" in terminal["turn"] and "source" in stored
    assert terminal["source"] == terminal["turn"]["source"] == stored["source"]
    assert stored["source"]["kind"] == "agent"


def test_interrupted_message_recovers_from_history(repetition_api: httpx.Client) -> None:
    """listMessages returns the preserved partial generation and interruption."""
    session = create_session(repetition_api)
    turn, events = run_repeat_turn(repetition_api, session)

    record = interrupted_event(events)
    message = interrupted_message(repetition_api, session)

    # The durable record matches the live event and names the originating turn.
    assert message["id"] == record["message_id"]
    assert message["author"] == record["author"]
    assert message["turn_id"] == record["turn_id"] == turn["id"]
    assert all(event["turn_id"] == turn["id"] for _, event in events)
    generation = message["generation"]
    assert generation["finish_reason"] == "interrupted"
    assert generation["interruption"] == record["interruption"]
    assert generation["interruption"]["turn_id"] == record["turn_id"]
    assert generation["interruption"]["kind"] == "repetition_detected"

    # Published deltas end exactly where the stored partial message ends.
    published: dict[str, list[str]] = {"text": [], "reasoning": []}
    for _, event in events:
        if event["type"] == "model.delta" and event.get("step") == record["step"]:
            published[event["part"]].append(event["text"])
    for part, chunks in published.items():
        assert "".join(chunks) == part_text(message, part), (
            f"published {part} diverges from history"
        )

    # The preserved fragment of the triggering part is present verbatim.
    part = generation["interruption"]["part"]
    assert part in published and published[part], "triggering part was not streamed"
    assert generation["interruption"]["sample"] in part_text(message, part)


def test_interruption_replays_after_the_last_model_delta(
    repetition_api: httpx.Client,
) -> None:
    """Reconnecting from the last delta replays the interruption in sequence."""
    session = create_session(repetition_api)
    turn, events = run_repeat_turn(repetition_api, session)

    last_delta_id = next(
        sse_id for sse_id, event in reversed(events) if event["type"] == "model.delta"
    )
    assert last_delta_id is not None

    replay = repetition_api.get(
        f"/sessions/{session['id']}/turns/{turn['id']}/events",
        headers={"Last-Event-ID": last_delta_id},
    )
    assert replay.status_code == 200, replay.text
    replayed = parse_sse(replay.text)
    replayed_types = [event["type"] for _, event in replayed]

    assert "model.interrupted" in replayed_types, "replay omitted the interruption event"
    assert "turn.failed" in replayed_types, "replay omitted the terminal failure"
    assert replayed_types.index("model.interrupted") < replayed_types.index("turn.failed")
    record = interrupted_event(replayed)
    original = interrupted_event(events)
    assert record == original


def test_session_accepts_a_user_turn_after_interruption(
    repetition_api: httpx.Client,
) -> None:
    """The interrupted turn releases the session for the next user message."""
    session = create_session(repetition_api)
    run_repeat_turn(repetition_api, session)

    response = repetition_api.post(f"/sessions/{session['id']}/turns", json={"text": "hello"})
    assert response.status_code == 202, response.text

    turn_id = response.json()["id"]
    stream = repetition_api.get(f"/sessions/{session['id']}/turns/{turn_id}/events")
    assert stream.status_code == 200, stream.text
    _, terminal = terminal_event(parse_sse(stream.text))
    assert terminal["type"] == "turn.finished"
