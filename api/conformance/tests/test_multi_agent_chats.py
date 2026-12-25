"""HTTP conformance for ordered multi-agent chat membership and selection."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from test_agent_roles import create_role
from test_agents import assert_problem, create_agent
from test_user_input import TERMINAL_EVENTS


@pytest.fixture
def multi_agent_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        response = client.get("/info")
        assert response.status_code == 200, response.text
        capabilities = set(response.json()["capabilities"])
        required = {"agents", "session-roles", "multi-agent-chats"}
        missing = required - capabilities
        if missing:
            pytest.skip(f"implementation does not advertise {', '.join(sorted(missing))}")
        yield client


@pytest.fixture
def mention_api(multi_agent_api: httpx.Client) -> Iterator[httpx.Client]:
    capabilities = set(multi_agent_api.get("/info").json()["capabilities"])
    if "group-chat-mentions" not in capabilities:
        pytest.skip("implementation does not advertise group-chat-mentions")
    yield multi_agent_api


def _backend_id(client: httpx.Client) -> str:
    response = client.get("/backends")
    assert response.status_code == 200, response.text
    ids = [backend["id"] for backend in response.json()["backends"]]
    assert ids
    return "conformance" if "conformance" in ids else ids[0]


def _v2_turn_path(client: httpx.Client, session_id: str) -> str:
    return str(client.base_url.copy_with(path=f"/v2/sessions/{session_id}/turns"))


def _create_group(client: httpx.Client, members: list[dict]) -> dict:
    response = client.post(
        "/sessions", json={"title": f"Group {uuid4().hex}", "agent_participants": members}
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert response.headers["location"].endswith(f"/sessions/{session['id']}")
    return session


def _two_member_group(client: httpx.Client) -> tuple[dict, list[dict]]:
    agent = create_agent(client, _backend_id(client))
    session = _create_group(
        client,
        [
            {"agent_id": agent["id"], "display_name": "First"},
            {"agent_id": agent["id"], "display_name": "Second"},
        ],
    )
    members = [item for item in session["session_participants"] if item["kind"] == "agent"]
    return session, members


def _mention_group(
    client: httpx.Client, names: tuple[str, str] = ("First", "Second")
) -> tuple[dict, list[dict]]:
    agent = create_agent(client, _backend_id(client))
    session = _create_group(
        client,
        [
            {"agent_id": agent["id"], "display_name": names[0]},
            {"agent_id": agent["id"], "display_name": names[1]},
        ],
    )
    members = [item for item in session["session_participants"] if item["kind"] == "agent"]
    return session, members


@contextmanager
def _stream(client: httpx.Client, session_id: str, turn_id: str):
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


def _until(records, *names: str) -> list[dict]:
    result = []
    for record in records:
        result.append(record)
        if record["event"] in names:
            return result
    raise AssertionError(f"stream closed before one of {names}")


def _wait_for_active_turn(client: httpx.Client, session_id: str, previous: str) -> str:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        active = client.get(f"/sessions/{session_id}").json()["active_turn_id"]
        if active and active != previous:
            return active
        time.sleep(0.05)
    raise AssertionError("the next queued turn did not become active")


def test_group_creation_keeps_order_and_separate_role_grants(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    agent = create_agent(client, _backend_id(client))
    first_role = create_role(client)
    second_role = create_role(client)

    session = _create_group(
        client,
        [
            {
                "agent_id": agent["id"],
                "display_name": " Researcher ",
                "session_role_ids": [first_role["id"]],
            },
            {
                "agent_id": agent["id"],
                "display_name": "Critic",
                "session_role_ids": [second_role["id"]],
            },
        ],
    )
    agents = [item for item in session["session_participants"] if item["kind"] == "agent"]
    assert len(agents) == 2
    assert [item["display_name"] for item in agents] == ["Researcher", "Critic"]
    assert [item["agent_id"] for item in agents] == [agent["id"], agent["id"]]
    assert agents[0]["id"] != agents[1]["id"]
    assert agents[0]["session_role_ids"] == [first_role["id"]]
    assert agents[1]["session_role_ids"] == [second_role["id"]]
    assert session["agent_id"] == agent["id"]
    assert session["recipient_ids"] == [item["id"] for item in agents]
    assert session["pending_turns"] == []


@pytest.mark.parametrize(
    "members",
    [
        [],
        [{"agent_id": "agent-1", "display_name": "Same"}] * 5,
        [
            {"agent_id": "agent-1", "display_name": "A"},
            {"agent_id": "agent-1", "display_name": " a "},
        ],
        [{"agent_id": "agent-1", "display_name": "   "}],
        [{"agent_id": "agent-1", "display_name": "A", "unexpected": True}],
    ],
)
def test_group_creation_rejects_invalid_members_without_creating_a_session(
    multi_agent_api: httpx.Client, members: list[dict]
) -> None:
    response = multi_agent_api.post("/sessions", json={"agent_participants": members})
    assert_problem(response, 400, "validation_error")


def test_group_creation_rejects_mixed_modes_and_unknown_agents(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    assert_problem(
        client.post(
            "/sessions",
            json={
                "agent_id": "agent-1",
                "agent_participants": [{"agent_id": "agent-1", "display_name": "A"}],
            },
        ),
        400,
        "validation_error",
    )
    assert_problem(
        client.post(
            "/sessions",
            json={"agent_participants": [{"agent_id": "unknown-agent", "display_name": "A"}]},
        ),
        404,
        "agent_not_found",
    )


def test_recipient_selection_defaults_and_rejects_invalid_ids(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    agent = create_agent(client, _backend_id(client))
    session = _create_group(
        client,
        [
            {"agent_id": agent["id"], "display_name": "A"},
            {"agent_id": agent["id"], "display_name": "B"},
        ],
    )
    members = [item for item in session["session_participants"] if item["kind"] == "agent"]
    first, second = members
    for recipient_ids in (
        None,
        [],
        [first["id"], first["id"]],
        [session["session_participants"][0]["id"]],
        ["unknown-member"],
    ):
        response = client.post(
            f"/sessions/{session['id']}/turns",
            json={"text": "hello", "recipient_ids": recipient_ids},
        )
        assert_problem(response, 400, "validation_error")
    assert client.get(f"/sessions/{session['id']}/messages").json()["items"] == []

    response = client.post(
        f"/sessions/{session['id']}/turns", json={"text": "hello", "recipient_ids": [second["id"]]}
    )
    assert response.status_code == 202, response.text
    session_after = client.get(f"/sessions/{session['id']}").json()
    assert session_after["recipient_ids"] == [second["id"]]


def test_single_agent_creation_stays_compatible_when_capability_is_enabled(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    agent = create_agent(client, _backend_id(client))
    response = client.post("/sessions", json={"agent_id": agent["id"]})
    assert response.status_code == 201, response.text
    session = response.json()
    assert len(session["session_participants"]) == 2
    assert session["agent_id"] == agent["id"]


def test_mentions_eligibility_is_derived_and_new_invalid_names_are_rejected(
    mention_api: httpx.Client,
) -> None:
    client = mention_api
    agent = create_agent(client, _backend_id(client))
    participants = [
        {"agent_id": agent["id"], "display_name": "Researcher"},
        {"agent_id": agent["id"], "display_name": "Reviewer"},
    ]
    eligible = client.post("/sessions", json={"agent_participants": participants})
    assert eligible.status_code == 201, eligible.text
    assert eligible.json()["mentions_enabled"] is True
    for invalid in (
        [{**participants[0], "display_name": "Lead Reviewer"}, participants[1]],
        [{**participants[0], "display_name": "User"}, participants[1]],
        [{**participants[0], "display_name": "ALL"}, participants[1]],
    ):
        response = client.post("/sessions", json={"agent_participants": invalid})
        assert_problem(response, 400, "validation_error")


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_mentions_route_to_named_member_without_changing_default(
    mention_api: httpx.Client, version: str
) -> None:
    client = mention_api
    capabilities = set(client.get("/info").json()["capabilities"])
    if version == "v2" and "session-commands" not in capabilities:
        pytest.skip("implementation does not advertise session-commands")
    session, members = _mention_group(client)
    first, second = members
    path = (
        f"/sessions/{session['id']}/turns"
        if version == "v1"
        else _v2_turn_path(client, session["id"])
    )
    body = (
        {"text": "Please @Second then @First check this", "group_mentions": True}
        if version == "v1"
        else {
            "content": [
                {"type": "text", "text": "Please @Second"},
                {"type": "text", "text": "then @First check this"},
            ],
            "group_mentions": True,
        }
    )
    sent = client.post(path, json=body)
    assert sent.status_code == 202, sent.text
    turn = sent.json()
    assert turn["participant_id"] == first["id"]
    after = client.get(f"/sessions/{session['id']}").json()
    assert after["recipient_ids"] == [first["id"], second["id"]]
    history = client.get(f"/sessions/{session['id']}/messages").json()["items"]
    user_message = next(item for item in history if item["role"] == "user")
    assert user_message["addressed_participant_ids"] == [first["id"], second["id"]]
    assert user_message["mentions_applied"] is True
    client.post(f"/sessions/{session['id']}/turns/{turn['id']}/cancel")


def test_mention_input_is_rejected_while_group_answers_are_pending(
    mention_api: httpx.Client,
) -> None:
    client = mention_api
    session, members = _mention_group(client)
    first, _second = members
    started = client.post(
        f"/sessions/{session['id']}/turns",
        json={
            "text": "/slow",
            "group_mentions": True,
            "recipient_ids": [first["id"]],
        },
    )
    assert started.status_code == 202, started.text
    turn = started.json()
    assert turn["participant_id"] == first["id"]
    before = client.get(f"/sessions/{session['id']}").json()
    messages = client.get(f"/sessions/{session['id']}/messages").json()["items"]
    rejected = client.post(
        f"/sessions/{session['id']}/turns",
        json={"text": "@Second do this", "group_mentions": True},
    )
    assert_problem(rejected, 409, "answers_pending")
    after = client.get(f"/sessions/{session['id']}").json()
    assert after["recipient_ids"] == before["recipient_ids"]
    assert client.get(f"/sessions/{session['id']}/messages").json()["items"] == messages
    client.post(f"/sessions/{session['id']}/turns/{turn['id']}/cancel")


def test_mentions_validate_recipient_ids_and_keep_unknown_text_literal(
    mention_api: httpx.Client,
) -> None:
    client = mention_api
    session, members = _mention_group(client)
    first, second = members
    path = f"/sessions/{session['id']}/turns"
    for recipient_ids in ([], ["unknown-member"], [session["session_participants"][0]["id"]]):
        rejected = client.post(
            path,
            json={"text": "@Second @Typo", "group_mentions": True, "recipient_ids": recipient_ids},
        )
        assert_problem(rejected, 400, "validation_error")
    assert client.get(f"/sessions/{session['id']}/messages").json()["items"] == []
    sent = client.post(
        path,
        json={"text": "@Typo @user", "group_mentions": True, "recipient_ids": [first["id"]]},
    )
    assert sent.status_code == 202, sent.text
    assert sent.json()["participant_id"] == first["id"]
    message = next(
        item
        for item in client.get(f"/sessions/{session['id']}/messages").json()["items"]
        if item["role"] == "user"
    )
    assert message["addressed_participant_ids"] == [first["id"]]
    assert message["mentions_applied"] is True
    client.post(f"/sessions/{session['id']}/turns/{sent.json()['id']}/cancel")


def test_ordered_handoff_keeps_one_question_and_attributes_streams(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    if "user-input" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise user-input")
    session, members = _two_member_group(client)
    first = client.post(f"/sessions/{session['id']}/turns", json={"text": "/ask-user"})
    assert first.status_code == 202, first.text
    turn = first.json()
    assert turn["participant_id"] == members[0]["id"]
    assert turn["user_message_id"]

    waiting_session = client.get(f"/sessions/{session['id']}").json()
    assert waiting_session["active_turn_id"] == turn["id"]
    assert [item["participant_id"] for item in waiting_session["pending_turns"]] == [
        members[1]["id"]
    ]
    with _stream(client, session["id"], turn["id"]) as records:
        requested = _until(records, "user_input.requested")[-1]["data"]
        assert requested["participant_id"] == members[0]["id"]
        request = requested["request"]
        answer = {
            "answers": [
                {"question_id": question["id"], "text": "First answer"}
                for question in request["questions"]
            ]
        }
        response = client.post(
            f"/sessions/{session['id']}/user-input/{request['id']}/answer", json=answer
        )
        assert response.status_code == 202, response.text
        outcome = _until(records, "user_input.requested", *TERMINAL_EVENTS)[-1]
        assert outcome["event"] == "turn.finished", outcome

    second_id = _wait_for_active_turn(client, session["id"], turn["id"])
    second = client.get(f"/sessions/{session['id']}/turns/{second_id}").json()
    assert second["participant_id"] == members[1]["id"]
    assert second["user_message_id"] == turn["user_message_id"]
    with _stream(client, session["id"], second_id) as records:
        requested = _until(records, "user_input.requested")[-1]["data"]
        assert requested["participant_id"] == members[1]["id"]
        request = requested["request"]
        answer = {
            "answers": [
                {"question_id": question["id"], "text": "Second answer"}
                for question in request["questions"]
            ]
        }
        response = client.post(
            f"/sessions/{session['id']}/user-input/{request['id']}/answer", json=answer
        )
        assert response.status_code == 202, response.text
        outcome = _until(records, "user_input.requested", *TERMINAL_EVENTS)[-1]
        assert outcome["event"] == "turn.finished", outcome

    messages = client.get(f"/sessions/{session['id']}/messages").json()["items"]
    user_messages = [item for item in messages if item["role"] == "user"]
    assert len(user_messages) == 1
    assert user_messages[0]["id"] == turn["user_message_id"]
    assert user_messages[0]["turn_id"] == turn["id"]
    assert client.get(f"/sessions/{session['id']}").json()["pending_turns"] == []


def test_stop_current_advances_to_the_next_selected_participant(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    session, members = _two_member_group(client)
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/slow"})
    assert response.status_code == 202, response.text
    first = response.json()
    assert first["participant_id"] == members[0]["id"]
    stopped = client.post(f"/sessions/{session['id']}/turns/{first['id']}/cancel")
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["status"] == "cancelled"

    second_id = _wait_for_active_turn(client, session["id"], first["id"])
    second = client.get(f"/sessions/{session['id']}/turns/{second_id}").json()
    assert second["participant_id"] == members[1]["id"]
    assert second["user_message_id"] == first["user_message_id"]
    cancelled = client.post(f"/sessions/{session['id']}/turns/{second_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"


def test_failed_turn_hands_off_to_the_next_participant(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    session, members = _two_member_group(client)
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/fail"})
    assert response.status_code == 202, response.text
    first = response.json()
    assert first["participant_id"] == members[0]["id"]
    with _stream(client, session["id"], first["id"]) as records:
        terminal = _until(records, *TERMINAL_EVENTS)[-1]
    assert terminal["event"] == "turn.failed"
    deadline = time.monotonic() + 5
    errors = []
    while time.monotonic() < deadline:
        errors = client.get(f"/sessions/{session['id']}/backend-errors").json()["items"]
        if len(errors) >= 2:
            break
        time.sleep(0.05)
    assert [item["participant_id"] for item in errors] == [members[0]["id"], members[1]["id"]]
    assert client.get(f"/sessions/{session['id']}").json()["active_turn_id"] is None


def test_approval_wait_is_attributed_to_current_group_participant(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    if "tool-approvals" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise tool-approvals")
    session, members = _two_member_group(client)
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/approval echo-a"})
    assert response.status_code == 202, response.text
    turn = response.json()
    assert turn["participant_id"] == members[0]["id"]
    deadline = time.monotonic() + 5
    pending = []
    while time.monotonic() < deadline:
        pending = client.get(f"/sessions/{session['id']}/tool-approval-requests").json()["items"]
        if pending:
            break
        time.sleep(0.05)
    assert pending
    request = pending[0]
    assert request["participant_id"] == members[0]["id"]
    waiting = client.get(f"/sessions/{session['id']}").json()
    assert waiting["active_turn_id"] == turn["id"]
    assert [item["participant_id"] for item in waiting["pending_turns"]] == [members[1]["id"]]
    cancelled = client.post(f"/sessions/{session['id']}/turns/{turn['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    next_id = _wait_for_active_turn(client, session["id"], turn["id"])
    assert (
        client.get(f"/sessions/{session['id']}/turns/{next_id}").json()["participant_id"]
        == members[1]["id"]
    )


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_new_group_input_is_rejected_during_generation_without_mutation(
    multi_agent_api: httpx.Client, version: str
) -> None:
    client = multi_agent_api
    session, members = _two_member_group(client)
    submit_path = (
        f"/sessions/{session['id']}/turns"
        if version == "v1"
        else _v2_turn_path(client, session["id"])
    )
    message = "/slow"
    body = (
        {"text": message} if version == "v1" else {"content": [{"type": "text", "text": message}]}
    )
    first = client.post(submit_path, json={**body, "recipient_ids": [members[0]["id"]]})
    assert first.status_code == 202, first.text
    active = first.json()
    assert active["participant_id"] == members[0]["id"]
    before_messages = client.get(f"/sessions/{session['id']}/messages").json()["items"]
    before = client.get(f"/sessions/{session['id']}").json()

    competing_path = (
        _v2_turn_path(client, session["id"])
        if version == "v1"
        else f"/sessions/{session['id']}/turns"
    )
    competing = client.post(competing_path, json={"text": "do not admit"})
    assert_problem(competing, 409, "answers_pending")
    after = client.get(f"/sessions/{session['id']}").json()
    after_messages = client.get(f"/sessions/{session['id']}/messages").json()["items"]
    assert after_messages == before_messages
    assert after["recipient_ids"] == before["recipient_ids"] == [members[0]["id"]]
    assert after["active_turn_id"] == before["active_turn_id"] == active["id"]
    stopped = client.post(f"/sessions/{session['id']}/turns/{active['id']}/cancel")
    assert stopped.status_code == 200, stopped.text


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_new_group_input_is_rejected_during_approval_wait(
    multi_agent_api: httpx.Client, version: str
) -> None:
    client = multi_agent_api
    capabilities = set(client.get("/info").json()["capabilities"])
    if "tool-approvals" not in capabilities:
        pytest.skip("implementation does not advertise tool-approvals")
    if version == "v2" and "session-commands" not in capabilities:
        pytest.skip("implementation does not advertise session-commands")
    session, members = _two_member_group(client)
    submit_path = (
        f"/sessions/{session['id']}/turns"
        if version == "v1"
        else _v2_turn_path(client, session["id"])
    )
    message = "/approval echo-a"
    body = (
        {"text": message} if version == "v1" else {"content": [{"type": "text", "text": message}]}
    )
    first = client.post(submit_path, json={**body, "recipient_ids": [members[0]["id"]]})
    assert first.status_code == 202, first.text
    turn = first.json()
    assert turn["participant_id"] == members[0]["id"]
    deadline = time.monotonic() + 5
    requests = []
    while time.monotonic() < deadline:
        requests = client.get(f"/sessions/{session['id']}/tool-approval-requests").json()["items"]
        if requests:
            break
        time.sleep(0.05)
    assert requests
    request = requests[0]
    assert request["participant_id"] == members[0]["id"]
    before = client.get(f"/sessions/{session['id']}").json()
    competing_path = (
        _v2_turn_path(client, session["id"])
        if version == "v1"
        else f"/sessions/{session['id']}/turns"
    )
    competing = client.post(competing_path, json={"text": "do not admit"})
    assert_problem(competing, 409, "answers_pending")
    after = client.get(f"/sessions/{session['id']}").json()
    assert after["recipient_ids"] == before["recipient_ids"] == [members[0]["id"]]
    assert after["active_turn_id"] == before["active_turn_id"] == turn["id"]
    assert client.get(f"/sessions/{session['id']}/tool-approval-requests").json()["items"] == [
        request
    ]
    resolution = client.post(
        f"/sessions/{session['id']}/tool-approvals/{request['id']}/answer",
        json={"decision": "allow_once"},
    )
    assert resolution.status_code == 202, resolution.text


def test_stop_all_retains_one_cancelled_partial_and_is_scoped_to_its_message(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    session, members = _two_member_group(client)
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/slow-after-text"})
    assert response.status_code == 202, response.text
    turn = response.json()
    message_id = turn["user_message_id"]
    with _stream(client, session["id"], turn["id"]) as records:
        _until(records, "model.delta")
        stopped = client.post(f"/sessions/{session['id']}/messages/{message_id}/cancel")
        assert stopped.status_code == 200, stopped.text
        session_after = stopped.json()
        assert session_after["active_turn_id"] is None
        assert session_after["pending_turns"] == []
        queued = session_after["cancelled_turns"]
        assert [(item["participant_id"], item["user_message_id"]) for item in queued] == [
            (members[1]["id"], message_id)
        ]
        retry = client.post(f"/sessions/{session['id']}/messages/{message_id}/cancel")
        assert retry.status_code == 200, retry.text
        assert retry.json()["cancelled_turns"] == queued
        assert retry.json()["active_turn_id"] is None

    # The cancelled partial answer remains visible once, owned by the active turn.
    messages = client.get(f"/sessions/{session['id']}/messages").json()["items"]
    partials = [
        item
        for item in messages
        if item["role"] == "assistant" and item.get("turn_id") == turn["id"]
    ]
    assert len(partials) == 1
    assert partials[0]["participant_id"] == members[0]["id"]
    assert partials[0]["generation"]["finish_reason"] == "cancelled"
    assert "Partial answer before waiting." in "".join(
        part.get("text", "") for part in partials[0]["content"]
    )
    assert not any(
        item["role"] == "assistant" and item.get("participant_id") == members[1]["id"]
        for item in messages
    )

    later = client.post(f"/sessions/{session['id']}/turns", json={"text": "/slow"})
    assert later.status_code == 202, later.text
    later_turn = later.json()
    assert later_turn["participant_id"] == members[0]["id"]
    stale_retry = client.post(f"/sessions/{session['id']}/messages/{message_id}/cancel")
    assert stale_retry.status_code == 200, stale_retry.text
    assert stale_retry.json()["active_turn_id"] == later_turn["id"]
    client.post(f"/sessions/{session['id']}/turns/{later_turn['id']}/cancel")


def test_stop_all_closes_approval_and_cancels_waiting_participants(
    multi_agent_api: httpx.Client,
) -> None:
    client = multi_agent_api
    if "tool-approvals" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise tool-approvals")
    session, members = _two_member_group(client)
    response = client.post(f"/sessions/{session['id']}/turns", json={"text": "/approval echo-a"})
    assert response.status_code == 202, response.text
    turn = response.json()
    message_id = turn["user_message_id"]
    deadline = time.monotonic() + 5
    requests = []
    while time.monotonic() < deadline:
        requests = client.get(f"/sessions/{session['id']}/tool-approval-requests").json()["items"]
        if requests:
            break
        time.sleep(0.05)
    assert requests
    request = requests[0]
    assert request["participant_id"] == members[0]["id"]

    stopped = client.post(f"/sessions/{session['id']}/messages/{message_id}/cancel")
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["active_turn_id"] is None
    assert stopped.json()["pending_turns"] == []
    assert [item["participant_id"] for item in stopped.json()["cancelled_turns"]] == [
        members[1]["id"]
    ]
    assert client.get(f"/sessions/{session['id']}/tool-approval-requests").json()["items"] == []
    late = client.post(
        f"/sessions/{session['id']}/tool-approvals/{request['id']}/answer",
        json={"decision": "allow_once"},
    )
    assert late.status_code == 409, late.text
    assert client.get(f"/sessions/{session['id']}").json()["active_turn_id"] is None
