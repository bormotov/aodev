"""Capability-gated conformance for fixed membership and contribution attribution.

Each scenario skips unless the implementation advertises the capability that
produces the history or event under test. Legacy author assertions stay in
test_authors.py; these checks cover the new membership fields.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import httpx
import pytest
from conftest import auth_headers
from test_agent_roles import create_role
from test_agents import create_agent
from test_session_branching import finish, submit
from test_session_panel import create_session as create_panel_session
from test_session_panel import next_event, open_events
from test_session_roles import create_session as create_role_session
from test_user_input import (
    _messages,
    answer_request,
    assert_json,
    create_session,
    mixed_answer,
    open_stream,
    read_until,
    read_until_terminal,
    session_detail,
    start_ask_turn,
)


@pytest.fixture
def api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        yield client


def require(client: httpx.Client, *capabilities: str) -> set[str]:
    info = assert_json(client.get("/info"), 200, "info")
    available = set(info["capabilities"])
    missing = set(capabilities) - available
    if missing:
        pytest.skip(f"implementation does not advertise {', '.join(sorted(missing))}")
    return available


def members(session: dict) -> dict[str, dict]:
    declared = session["session_participants"]
    assert len(declared) == 2, declared
    by_kind = {participant["kind"]: participant for participant in declared}
    assert set(by_kind) == {"user", "agent"}, declared
    assert len({participant["id"] for participant in declared}) == 2, declared
    return by_kind


def backend_id(client: httpx.Client) -> str:
    response = client.get("/backends")
    assert response.status_code == 200, response.text
    ids = [backend["id"] for backend in response.json()["backends"]]
    assert ids
    return "conformance" if "conformance" in ids else ids[0]


def test_agent_membership_owns_the_session_role_selection(api: httpx.Client) -> None:
    require(api, "agents", "agent-roles", "session-roles")
    role = create_role(api)
    agent = create_agent(api, backend_id(api))
    session, _ = create_role_session(api, agent_id=agent["id"], session_role_ids=[role["id"]])
    pair = members(session)
    assert pair["agent"]["agent_id"] == session["agent_id"] == agent["id"]
    assert pair["agent"]["session_role_ids"] == session["session_role_ids"] == [role["id"]]
    assert "session_role_ids" not in pair["user"]
    # The legacy fields are unchanged and independent.
    assert session["agent_role_ids"] == []
    assert session["unavailable_session_role_ids"] == []
    read = assert_json(api.get(f"/sessions/{session['id']}"), 200, "session")
    assert members(read) == pair

    plain, _ = create_role_session(api, agent_id=agent["id"])
    assert members(plain)["agent"].get("session_role_ids", []) == []
    assert members(plain) != pair


def test_branch_receipt_retry_reuses_the_committed_pair(api: httpx.Client) -> None:
    capabilities = require(api, "session-branching")
    source = create_session(api)
    source_pair = members(source)
    body = {
        "kind": "text",
        "operation_id": "participant-retry",
        "expected_boundary": session_detail(api, source)["branch_boundary"],
        "text": "Explore",
    }
    receipt = assert_json(submit(api, source, body), 202, "session_branch_receipt")
    child = receipt["session"]
    finish(api, child, receipt["turn"])
    child_pair = members(child)
    # The branch has its own memberships, still linked to the same agent.
    assert {item["id"] for item in child_pair.values()}.isdisjoint(
        {item["id"] for item in source_pair.values()}
    )
    assert child_pair["agent"]["agent_id"] == source_pair["agent"]["agent_id"]
    if "session-roles" in capabilities:
        assert child["session_role_ids"] == []
        assert child_pair["agent"].get("session_role_ids", []) == []

    retry = assert_json(submit(api, source, body), 202, "session_branch_receipt")
    assert retry["session"]["id"] == child["id"]
    assert retry["turn"]["id"] == receipt["turn"]["id"]
    assert members(retry["session"]) == child_pair
    # The source history is unchanged.
    assert members(assert_json(api.get(f"/sessions/{source['id']}"), 200, "session")) == (
        source_pair
    )


def test_human_resolution_attributes_request_and_answer(api: httpx.Client) -> None:
    require(api, "user-input")
    session = create_session(api)
    pair = members(session)
    turn = start_ask_turn(api, session)
    with open_stream(api, session, turn["id"]) as records:
        requested = read_until(records, "user_input.requested")[-1]["data"]
        # The question is the agent's contribution.
        assert requested["participant_id"] == pair["agent"]["id"]
        answer_request(api, session, requested["request"], mixed_answer(requested["request"]))
        resolved = read_until(records, "user_input.resolved")[-1]["data"]
        # The explicit human answer is the user's contribution.
        assert resolved["participant_id"] == pair["user"]["id"]
        read_until_terminal(records)

    call_ids = {
        call["id"]
        for message in _messages(api, session)
        if message["role"] == "assistant"
        for call in message.get("tool_calls") or []
    }
    results = [
        message
        for message in _messages(api, session)
        if message["role"] == "tool" and message.get("tool_call_id") in call_ids
    ]
    assert results
    assert all(result["participant_id"] == pair["agent"]["id"] for result in results)


def test_command_invocation_identifies_the_user(api: httpx.Client) -> None:
    require(api, "session-commands")
    name = os.getenv("CONFORMANCE_COMMAND_TEMPLATE")
    if not name:
        pytest.skip("requires CONFORMANCE_COMMAND_TEMPLATE")
    session = create_session(api)
    pair = members(session)
    receipt = assert_json(
        api.post(
            f"/sessions/{session['id']}/commands",
            json={"name": name, "arguments": "one"},
        ),
        202,
        "command_receipt",
    )
    with open_events(api, f"/sessions/{session['id']}/events") as events:
        _, _, invoked = next_event(events, "command.invoked")
    assert invoked["invocation_id"] == receipt["invocation_id"]
    assert invoked["participant_id"] == pair["user"]["id"]

    inputs = [
        message
        for message in _messages(api, session)
        if message["role"] == "user" and message.get("command")
    ]
    assert inputs and all(message["participant_id"] == pair["user"]["id"] for message in inputs)


def test_automated_project_notice_omits_participant(api: httpx.Client) -> None:
    require(api, "session-panel", "project-kanban-board")
    info = assert_json(api.get("/info"), 200, "info")
    workspace = info["active_workspace_id"]
    collection = f"/workspaces/{workspace}/projects"
    project = assert_json(
        api.post(collection, json={"name": "Participant notices"}), 201, "project"
    )
    assert_json(
        api.patch(
            f"{collection}/{project['id']}",
            json={"board_enabled": True},
            headers={"Content-Type": "application/merge-patch+json"},
        ),
        200,
        "project",
    )
    session = create_panel_session(api, project["id"])
    with open_events(api, f"/sessions/{session['id']}/events") as live:
        assert_json(
            api.post(
                f"{collection}/{project['id']}/board/cards",
                json={"creation_id": "participant-notice", "title": "Notice card"},
            ),
            201,
            "project_board_card",
        )
        _, _, notice = next_event(live, "board.updated")
    # A project-wide refresh is automated, not a local contribution.
    assert notice["session_id"] == session["id"]
    assert "participant_id" not in notice


def test_delegated_input_and_delivery_have_no_local_attribution(api: httpx.Client) -> None:
    require(api, "subagent-delegation", "agents")
    from test_subagent_delegation import (
        create_agent as create_delegation_agent,
    )
    from test_subagent_delegation import (
        create_architect,
        launch,
        script,
        workers,
    )

    executor = create_delegation_agent(api, "executor")
    architect, parent = create_architect(api, executor)
    turn = assert_json(
        api.post(
            f"/sessions/{parent['id']}/turns",
            json={
                "text": script(
                    launch(
                        executor["id"],
                        script(("finish_assignment", {"result": "Analysis ready"})),
                    )
                )
            },
        ),
        202,
        "turn",
    )
    finish(api, parent, turn)
    children = workers(api, parent, 1)
    child = assert_json(api.get(f"/sessions/{next(iter(children))}"), 200, "session")
    assert {participant["kind"] for participant in child["session_participants"]} == {
        "user",
        "agent",
    }
    assert child["agent_id"] == executor["id"]

    assignment = next(
        message
        for message in _messages(api, child)
        if message["role"] == "user" and message["author"]["kind"] == "agent"
    )
    # Cross-session input keeps its originating agent but no local member.
    assert assignment["author"]["id"] == architect["id"]
    assert "participant_id" not in assignment
