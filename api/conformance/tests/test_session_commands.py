"""Black-box contract for the optional session-commands capability."""

import os
from collections.abc import Iterator

import httpx
import pytest
from conftest import auth_headers
from test_change_plans import open_events
from test_user_input import assert_json, assert_problem, validator

# Operations covered are "listSessionCommands", "invokeSessionCommand",
# "submitSessionInput", "listSessionCommandInvocations", and "streamSessionEvents".


@pytest.fixture
def command_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("info"), 200, "info")
        if "session-commands" not in info["capabilities"]:
            pytest.skip("implementation does not advertise session-commands")
        yield client


@pytest.fixture
def session_path(command_api: httpx.Client) -> Iterator[str]:
    backends = command_api.get("backends").raise_for_status().json()["backends"]
    backend = (
        "conformance" if any(b["id"] == "conformance" for b in backends) else backends[0]["id"]
    )
    session = assert_json(
        command_api.post("sessions", json={"backend_id": backend}), 201, "session"
    )
    path = f"sessions/{session['id']}"
    yield path
    # Cancel any turn still running (e.g. /slow) so the session can be removed.
    try:
        stored = command_api.get(path).raise_for_status().json()
    except httpx.HTTPStatusError:
        stored = {}
    active_turn_id = stored.get("active_turn_id")
    if active_turn_id:
        command_api.post(f"{path}/turns/{active_turn_id}/cancel", json={})
    command_api.delete(path).raise_for_status()


def v2_turns(client: httpx.Client, path: str) -> str:
    return str(client.base_url).removesuffix("/").removesuffix("/v1") + f"/v2/{path}/turns"


@pytest.mark.parametrize("shorthand", [True, False])
def test_template_display_metadata(command_api, session_path, shorthand):
    # Configure a session-visible template whose body is "🔎 $1 / $2 / $1".
    name = os.getenv("CONFORMANCE_COMMAND_TEMPLATE")
    if not name:
        pytest.skip("requires CONFORMANCE_COMMAND_TEMPLATE")
    arguments = '"café noir" 😀'
    expected_line = f"/{name}{'  ' if shorthand else ' '}{arguments}"
    if shorthand:
        url = v2_turns(command_api, session_path)
        body = {"text": expected_line}
    else:
        url = f"{session_path}/commands"
        body = {"name": name, "arguments": arguments}
    with open_events(command_api, f"{session_path}/events") as events:
        receipt = assert_json(command_api.post(url, json=body), 202, "command_receipt")
        kind, _, event = next(events)
    turn = receipt["turn"]
    assert receipt["kind"] == "template"
    assert kind == "command.invoked"
    validator("session_event").validate(event)
    assert event["invocation_id"] == receipt["invocation_id"]
    assert event["user_message_id"] == turn["user_message_id"]
    history = assert_json(
        command_api.get(f"{session_path}/commands/invocations"), 200, "command_invocation_page"
    )["items"]
    assert len(history) == 1
    assert history[0]["invocation_id"] == receipt["invocation_id"]
    for projection in (event, history[0], receipt, turn):
        assert {"arguments", "command_line", "display", "command"}.isdisjoint(projection)
    messages = command_api.get(f"{session_path}/messages").raise_for_status().json()["items"]
    user = next(message for message in messages if message["id"] == turn["user_message_id"])
    validator("message").validate(user)
    assert user["turn_id"] == event["turn_id"] == history[0]["turn_id"] == turn["id"]
    assert user["content"] == [{"type": "text", "text": "🔎 café noir / 😀 / café noir"}]
    assert user["command"] == {
        "invocation_id": receipt["invocation_id"],
        "name": name,
        "source": receipt["source"],
        "display": {
            "command_line": expected_line,
            "argument_ranges": [
                {"start": 2, "end": 11},
                {"start": 14, "end": 15},
                {"start": 18, "end": 27},
            ],
            "default_positions": [],
        },
    }


def test_catalog_matches_help_and_history(command_api, session_path):
    path = session_path
    catalog = []
    params = {"limit": 1}
    while True:
        page = assert_json(
            command_api.get(f"{path}/commands", params=params), 200, "session_command_page"
        )
        catalog.extend(page["items"])
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    assert [entry["name"] for entry in catalog] == sorted({entry["name"] for entry in catalog})
    system = {entry["name"]: entry for entry in catalog if entry["kind"] == "system"}
    assert {"help", "compact"} <= system.keys()
    assert system["help"]["argument_hint"] is None
    assert system["compact"]["source"] == "system"
    if "search" in system:
        assert system["search"]["argument_hint"]

    url = f"{path}/events"
    with open_events(command_api, url) as events:
        structured = assert_json(
            command_api.post(f"{path}/commands", json={"name": "help"}), 202, "command_receipt"
        )
        invoked, anchor, first = next(events)
        completed, completed_id, second = next(events)
        assert (invoked, first["status"]) == ("command.invoked", "running")
        assert (completed, second["status"]) == ("command.completed", "done")
        for event in (first, second):
            validator("session_event").validate(event)
            assert event["invocation_id"] == structured["invocation_id"]
            assert "arguments" not in event
        assert second["result"]["data"]["commands"] == catalog

    with open_events(command_api, url, last_event_id=anchor) as events:
        assert next(events) == (completed, completed_id, second)
        slash = assert_json(
            command_api.post(v2_turns(command_api, path), json={"text": "/help"}),
            202,
            "command_receipt",
        )
        slash_events = [next(events)[2], next(events)[2]]
        assert all(event["invocation_id"] == slash["invocation_id"] for event in slash_events)
        assert slash_events[-1]["result"] == second["result"]

    history_url = f"{path}/commands/invocations"
    first_page = assert_json(
        command_api.get(history_url, params={"limit": 1}), 200, "command_invocation_page"
    )
    assert first_page["items"][0]["invocation_id"] == structured["invocation_id"]
    last_page = assert_json(
        command_api.get(history_url, params={"limit": 1, "cursor": first_page["next_cursor"]}),
        200,
        "command_invocation_page",
    )
    assert last_page["items"][0]["invocation_id"] == slash["invocation_id"]
    assert last_page["next_cursor"] is None
    assert command_api.get(f"{path}/messages").raise_for_status().json()["items"] == []


@pytest.mark.parametrize(
    ("text", "body", "status", "code"),
    [
        ("/missing-command", {"name": "missing-command"}, 404, "command_not_found"),
        ("/help unexpected", {"name": "help", "arguments": "unexpected"}, 400, "validation_error"),
    ],
)
def test_rejections_match(command_api, session_path, text, body, status, code):
    assert_problem(command_api.post(f"{session_path}/commands", json=body), status, code)
    assert_problem(
        command_api.post(v2_turns(command_api, session_path), json={"text": text}), status, code
    )
    assert_problem(
        command_api.post(f"{session_path}/commands", json={"name": "help", "extra": 1}),
        400,
        "validation_error",
    )
    history = command_api.get(f"{session_path}/commands/invocations").raise_for_status()
    assert history.json()["items"] == []
    assert command_api.get(f"{session_path}/messages").raise_for_status().json()["items"] == []


def test_v2_commands_reject_turn_overrides(command_api, session_path):
    assert_problem(
        command_api.post(
            v2_turns(command_api, session_path),
            json={"text": "/help", "overrides": {"max_steps": 1}},
        ),
        400,
        "validation_error",
    )
    history = command_api.get(f"{session_path}/commands/invocations").raise_for_status()
    assert history.json()["items"] == []


@pytest.mark.parametrize(
    ("body", "literal"),
    [
        ({"text": "//missing-command"}, "/missing-command"),
        ({"content": [{"type": "text", "text": "/missing-command"}]}, "/missing-command"),
    ],
)
def test_v2_ordinary_turn_preserves_literal_input(command_api, session_path, body, literal):
    response = command_api.post(v2_turns(command_api, session_path), json=body)
    turn = assert_json(response, 202, "turn")
    assert response.headers["Location"].endswith(f"/turns/{turn['id']}")
    with command_api.stream("GET", f"{session_path}/turns/{turn['id']}/events") as events:
        events.raise_for_status()
        events.read()
    messages = command_api.get(f"{session_path}/messages").raise_for_status().json()["items"]
    user = next(message for message in messages if message["id"] == turn["user_message_id"])
    assert user["content"] == [{"type": "text", "text": literal}]
    assert "command" not in user


def test_compact_rejects_busy_session_with_active_turn(command_api, session_path):
    backends = command_api.get("backends").raise_for_status().json()["backends"]
    if not any(b["id"] == "conformance" for b in backends):
        pytest.skip("requires the deterministic conformance backend")
    turn = assert_json(
        command_api.post(f"{session_path}/turns", json={"text": "/slow"}), 202, "turn"
    )
    try:
        problem = assert_problem(
            command_api.post(f"{session_path}/commands", json={"name": "compact"}),
            409,
            "session_busy",
        )
        assert problem["active_turn_id"] == turn["id"]
        if name := os.getenv("CONFORMANCE_COMMAND_TEMPLATE"):
            structured = command_api.post(f"{session_path}/commands", json={"name": name})
            shorthand = command_api.post(
                v2_turns(command_api, session_path), json={"text": f"/{name}"}
            )
            for response in (structured, shorthand):
                problem = assert_problem(response, 409, "session_busy")
                assert problem["active_turn_id"] == turn["id"]
        history = command_api.get(f"{session_path}/commands/invocations").raise_for_status()
        assert history.json()["items"] == []
    finally:
        command_api.post(f"{session_path}/turns/{turn['id']}/cancel", json={}).raise_for_status()
