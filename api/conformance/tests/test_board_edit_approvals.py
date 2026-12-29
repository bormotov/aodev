"""HTTP-only exact board preview and approval checks."""

from __future__ import annotations

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from board_workflow import action_schema, run_schema, take_card, workflow_url
from conftest import auth_headers
from test_projects import MERGE_PATCH, create_project
from test_session_panel import next_event, open_events
from test_tool_approvals import approvals, pending_requests, start, stream, until
from test_user_input import TERMINAL_EVENTS, assert_json, assert_problem, validator


@pytest.fixture
def board_edit_api(base_url: str) -> Iterator[tuple[httpx.Client, str, dict]]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        capabilities = set(info["capabilities"])
        if "project-board-edit-approval" not in capabilities:
            pytest.skip("implementation does not advertise project-board-edit-approval")
        assert {"project-kanban-board", "tool-approvals"} <= capabilities
        collection = f"/workspaces/{info['active_workspace_id']}/projects"
        project = create_project(client, collection, name=f"Edits {uuid4().hex}")
        path = f"{collection}/{project['id']}"
        try:
            assert_json(
                client.patch(path, json={"board_enabled": True}, headers=MERGE_PATCH),
                200,
                "project",
            )
            yield client, f"{path}/board", project
        finally:
            client.delete(path)


def session_for(client: httpx.Client, project: dict) -> dict:
    return assert_json(
        client.post("/sessions", json={"backend_id": "conformance", "project_id": project["id"]}),
        201,
        "session",
    )


def board_turn(client: httpx.Client, session: dict, action: str, **arguments: object) -> dict:
    return assert_json(
        client.post(
            f"/sessions/{session['id']}/turns",
            json={"text": f"/board-{action} {json.dumps(arguments)}"},
        ),
        202,
        "turn",
    )


def create_card(client: httpx.Client, session: dict, board: str, **arguments: object) -> dict:
    turn = board_turn(client, session, "add", **arguments)
    with stream(client, session["id"], turn["id"]) as records:
        events = until(records, *TERMINAL_EVENTS)
    assert events[-1]["event"] == "turn.finished"
    assert all(event["event"] != "tool_approval.requested" for event in events)
    card = next(
        json.loads(event["data"]["tool_result"])
        for event in events
        if event["event"] == "tool.returned"
        and not event["data"]["tool_result"].startswith("[tool error]")
    )
    return read_card(client, board, card["id"])


def read_card(client: httpx.Client, board: str, card_id: str) -> dict:
    card = assert_json(client.get(f"{board}/cards/{card_id}"), 200, "project_board_card")
    # Card comparisons in these tests track edits while linked turns change activity.
    for session in card.get("linked_sessions", ()):
        session.pop("active_turn_id", None)
        session.pop("waiting_for_user", None)
    return card


def propose(client: httpx.Client, session: dict, card: dict, **edits: object) -> tuple[dict, dict]:
    turn = board_turn(
        client, session, "edit", card_id=card["id"], reason="Update after review.", **edits
    )
    with stream(client, session["id"], turn["id"]) as records:
        data = until(records, "tool_approval.requested", *TERMINAL_EVENTS)[-1]["data"]
    assert data["type"] == "tool_approval.requested", data
    validator("event").validate(data)
    request = data["approval_request"]
    assert request["turn_id"] == turn["id"]
    assert not request["eligible_for_reuse"]
    assert pending_requests(client, session) == [request]
    return turn, request


def decide(client: httpx.Client, session: dict, request: dict, **body: object) -> httpx.Response:
    return client.post(
        f"/sessions/{session['id']}/tool-approvals/{request['id']}/answer", json=body
    )


def accept(client: httpx.Client, session: dict, request: dict) -> httpx.Response:
    return decide(
        client, session, request, decision="allow_once", preview_id=request["preview"]["preview_id"]
    )


def history(client: httpx.Client, session: dict, **params: object) -> dict:
    return assert_json(
        client.get(f"/sessions/{session['id']}/board-edit-reviews", params=params),
        200,
        "board_edit_review_page",
    )


def completed(client: httpx.Client, session: dict, turn: dict) -> list[dict]:
    with stream(client, session["id"], turn["id"]) as records:
        return until(records, *TERMINAL_EVENTS)


def test_typed_add_and_exact_edit_replay(board_edit_api: tuple) -> None:
    client, board, project = board_edit_api
    session = session_for(client, project)
    inputs = {"creation_id": uuid4().hex, "title": "Review logs", "task_type": "bug"}
    try:
        card = create_card(client, session, board, **inputs)
        assert card["task_type"] == "bug"
        turn, request = propose(
            client, session, card, title="Review new logs", description="First line\nSecond line"
        )
        preview = request["preview"]
        assert (preview["project_id"], preview["card_id"]) == (project["id"], card["id"])
        assert preview["reason"] == "Update after review."
        assert [
            (change["field"], change["before"], change["after"]) for change in preview["changes"]
        ] == [
            ("title", "Review logs", "Review new logs"),
            ("description", None, "First line\nSecond line"),
        ]
        assert "+Second line" in preview["changes"][1]["diff"]
        assert read_card(client, board, card["id"]) == card
        assert not history(client, session)["items"]
        for body in (
            {"decision": "allow_once"},
            {"decision": "allow_once", "preview_id": "wrong-preview"},
            {"decision": "allow_once", "preview_id": preview["preview_id"], "title": "Other"},
        ):
            assert_problem(decide(client, session, request, **body), 400, "validation_error")
        assert_problem(
            decide(client, session, request, decision="allow_in_session"),
            409,
            "tool_approval_ineligible",
        )
        assert pending_requests(client, session) == [request]
        assert read_card(client, board, card["id"]) == card
        resolution = assert_json(accept(client, session, request), 202, "tool_approval_resolution")
        assert resolution["edit_outcome"] == "applied"
        events = completed(client, session, turn)
        assert sum(event["event"] == "tool.returned" for event in events) == 1
        resolved = next(
            event["data"] for event in events if event["event"] == "tool_approval.resolved"
        )
        validator("event").validate(resolved)
        assert resolved["approval_request"]["preview"] == preview
        assert resolved["edit_outcome"] == "applied"
        assert (
            assert_json(accept(client, session, request), 202, "tool_approval_resolution")
            == resolution
        )
        assert_problem(
            decide(client, session, request, decision="deny"), 409, "tool_approval_not_pending"
        )
        saved = read_card(client, board, card["id"])
        assert saved["title"] == "Review new logs"
        assert saved["description"] == "First line\nSecond line"
        assert create_card(client, session, board, **inputs) == saved
        assert not pending_requests(client, session)
        assert not approvals(client, session)
        [review] = history(client, session)["items"]
        assert (review["request_id"], review["outcome"], review["preview"]) == (
            request["id"],
            "applied",
            preview,
        )
    finally:
        client.delete(f"/sessions/{session['id']}")


def test_denial_cancel_and_history_paging(board_edit_api: tuple) -> None:
    client, board, project = board_edit_api
    session = session_for(client, project)
    try:
        card = create_card(client, session, board, creation_id=uuid4().hex, title="Original")
        turn, request = propose(client, session, card, title="Denied")
        denied = assert_json(
            decide(client, session, request, decision="deny"), 202, "tool_approval_resolution"
        )
        assert denied["edit_outcome"] == "denied"
        completed(client, session, turn)
        assert (
            assert_json(
                decide(client, session, request, decision="deny"), 202, "tool_approval_resolution"
            )
            == denied
        )

        cancelled_turn, cancelled = propose(client, session, card, title="Cancelled")
        assert cancelled["id"] != request["id"]
        response = client.post(f"/sessions/{session['id']}/turns/{cancelled_turn['id']}/cancel")
        assert response.is_success, response.text
        completed(client, session, cancelled_turn)
        assert_problem(accept(client, session, cancelled), 409, "tool_approval_not_pending")
        assert not pending_requests(client, session)
        assert read_card(client, board, card["id"]) == card

        first = history(client, session, limit=1)
        assert first["next_cursor"]
        second = history(client, session, limit=1, cursor=first["next_cursor"])
        assert second["next_cursor"] is None
        assert [
            (item["request_id"], item["outcome"]) for item in first["items"] + second["items"]
        ] == [(cancelled["id"], "cancelled"), (request["id"], "denied")]
    finally:
        client.delete(f"/sessions/{session['id']}")


def test_ordinary_approval_has_no_board_preview(board_edit_api: tuple) -> None:
    client, _, project = board_edit_api
    session = session_for(client, project)
    try:
        turn = start(client, session, "echo-a")
        with stream(client, session["id"], turn["id"]) as records:
            request = until(records, "tool_approval.requested")[-1]["data"]["approval_request"]
            assert "preview" not in request
            assert_problem(
                decide(client, session, request, decision="allow_once", preview_id="extra"),
                400,
                "validation_error",
            )
            accepted = assert_json(
                decide(client, session, request, decision="allow_in_session"),
                202,
                "tool_approval_resolution",
            )
            assert accepted["approval_id"]
            assert "edit_outcome" not in accepted
            until(records, *TERMINAL_EVENTS)
        assert history(client, session)["items"] == []
    finally:
        client.delete(f"/sessions/{session['id']}")


def test_competing_sessions_apply_one_review(board_edit_api: tuple) -> None:
    client, board, project = board_edit_api
    sessions = [session_for(client, project), session_for(client, project)]
    left, right = sessions
    try:
        card = create_card(client, left, board, creation_id=uuid4().hex, title="Original")
        candidates = [{"title": "New title"}, {"description": "New description"}]
        proposals = [
            propose(client, session, card, **edit)
            for session, edit in zip(sessions, candidates, strict=True)
        ]
        assert proposals[0][1]["preview"]["revision"] == proposals[1][1]["preview"]["revision"]
        unauthorized = accept(client, right, proposals[0][1])
        assert_problem(unauthorized, 404, "tool_approval_request_not_found")
        if auth_headers():
            with httpx.Client(base_url=client.base_url) as unauthenticated:
                assert_problem(accept(unauthenticated, left, proposals[0][1]), 401, "unauthorized")
        assert read_card(client, board, card["id"]) == card
        assert history(client, right)["items"] == []
        events_path = f"/sessions/{left['id']}/events"
        capabilities = assert_json(client.get("/info"), 200, "info")["capabilities"]
        event_id = None
        with ExitStack() as stack:
            live = (
                stack.enter_context(open_events(client, events_path))
                if "session-panel" in capabilities
                else None
            )
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = [
                    pool.submit(accept, client, session, request)
                    for session, (_, request) in zip(sessions, proposals, strict=True)
                ]
                responses = [job.result() for job in jobs]
            assert sorted(response.status_code for response in responses) == [202, 409]
            winner = next(index for index, response in enumerate(responses) if response.is_success)
            loser = 1 - winner
            assert_problem(responses[loser], 409, "tool_approval_not_pending")
            if live is not None:
                _, event_id, event = next_event(live, "board.updated")
                assert event["project_id"] == project["id"]
        if event_id is not None:
            with (
                open_events(
                    client, events_path, last_event_id=event_id, timeout=httpx.Timeout(10, read=0.3)
                ) as replay,
                pytest.raises(httpx.ReadTimeout),
            ):
                next_event(replay, "board.updated")

        saved = read_card(client, board, card["id"])
        expected = {**card, **candidates[winner]}
        assert {field: saved.get(field) for field in ("title", "description")} == {
            field: expected.get(field) for field in ("title", "description")
        }
        for index, (session, (turn, request)) in enumerate(zip(sessions, proposals, strict=True)):
            events = completed(client, session, turn)
            expected_outcome = "applied" if index == winner else "stale"
            [review] = history(client, session)["items"]
            assert review["request_id"] == request["id"]
            assert review["outcome"] == expected_outcome
            [resolved] = [
                event["data"] for event in events if event["event"] == "tool_approval.resolved"
            ]
            assert resolved["edit_outcome"] == expected_outcome
            assert pending_requests(client, session) == []
    finally:
        for session in sessions:
            client.delete(f"/sessions/{session['id']}")


def test_direct_take_invalidates_pending_edit(board_edit_api: tuple) -> None:
    client, board, project = board_edit_api
    session = session_for(client, project)
    try:
        card = create_card(client, session, board, creation_id=uuid4().hex, title="Original")
        turn, request = propose(client, session, card, title="Stale title")
        taken = assert_json(
            take_card(client, f"{board}/cards/{card['id']}"), 200, action_schema(client, "take")
        )
        taken = taken.get("card", taken)
        assert taken["column_id"] != card["column_id"]
        assert_problem(accept(client, session, request), 409, "tool_approval_not_pending")
        events = completed(client, session, turn)
        [resolved] = [
            event["data"] for event in events if event["event"] == "tool_approval.resolved"
        ]
        assert resolved["approval_outcome"] == "failed"
        assert resolved["edit_outcome"] == "stale"
        assert history(client, session)["items"][0]["outcome"] == "stale"
        assert read_card(client, board, card["id"])["title"] == "Original"
    finally:
        client.delete(f"/sessions/{session['id']}")


def test_informational_reply_and_chat_assent_cannot_approve(board_edit_api: tuple) -> None:
    from test_tool_approvals import wait_for_pending_user_input
    from test_user_input import answer_request

    client, board, project = board_edit_api
    if "user-input" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise user-input")
    session = session_for(client, project)
    try:
        card = create_card(client, session, board, creation_id=uuid4().hex, title="Original")
        turn = board_turn(
            client,
            session,
            "edit-after-input",
            card_id=card["id"],
            reason="Update after review",
            title="Proposed",
        )
        [questionnaire] = wait_for_pending_user_input(client, session)
        answer_request(
            client,
            session,
            questionnaire,
            {
                "answers": [
                    {"question_id": item["id"], "text": "Yes, apply changes."}
                    for item in questionnaire["questions"]
                ]
            },
        )
        with stream(client, session["id"], turn["id"]) as records:
            data = until(records, "tool_approval.requested", *TERMINAL_EVENTS)[-1]["data"]
        request = data["approval_request"]
        assert pending_requests(client, session) == [request]
        assert read_card(client, board, card["id"]) == card
        response = client.post(f"/sessions/{session['id']}/turns", json={"text": "Yes, apply it."})
        assert_problem(response, 409, "session_busy")
        assert read_card(client, board, card["id"]) == card
        assert_json(
            decide(client, session, request, decision="deny"), 202, "tool_approval_resolution"
        )
        completed(client, session, turn)
        assert approvals(client, session) == []
    finally:
        client.delete(f"/sessions/{session['id']}")


def test_group_members_get_separate_board_reviews(board_edit_api: tuple) -> None:
    from test_agents import create_agent
    from test_multi_agent_chats import _wait_for_active_turn

    client, board, project = board_edit_api
    if "multi-agent-chats" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise multi-agent-chats")
    owner = session_for(client, project)
    agent = create_agent(client, "conformance")
    group = assert_json(
        client.post(
            "/sessions",
            json={
                "project_id": project["id"],
                "agent_participants": [
                    {"agent_id": agent["id"], "display_name": "First"},
                    {"agent_id": agent["id"], "display_name": "Second"},
                ],
            },
        ),
        201,
        "session",
    )
    try:
        card = create_card(client, owner, board, creation_id=uuid4().hex, title="Original")
        first_turn = board_turn(
            client, group, "edit", card_id=card["id"], reason="Group discussion", title="Proposed"
        )
        with stream(client, group["id"], first_turn["id"]) as records:
            first = until(records, "tool_approval.requested")[-1]["data"]["approval_request"]
            assert_json(
                decide(client, group, first, decision="deny"), 202, "tool_approval_resolution"
            )
            until(records, *TERMINAL_EVENTS)
        second_turn = _wait_for_active_turn(client, group["id"], first_turn["id"])
        with stream(client, group["id"], second_turn) as records:
            second = until(records, "tool_approval.requested")[-1]["data"]["approval_request"]
            assert second["participant_id"] != first["participant_id"]
            assert second["preview"]["preview_id"] != first["preview"]["preview_id"]
            assert read_card(client, board, card["id"]) == card
            assert_json(accept(client, group, second), 202, "tool_approval_resolution")
            until(records, *TERMINAL_EVENTS)
        assert {review["participant_id"] for review in history(client, group)["items"]} == {
            first["participant_id"],
            second["participant_id"],
        }
        assert read_card(client, board, card["id"])["title"] == "Proposed"
    finally:
        for session in (owner, group):
            client.delete(f"/sessions/{session['id']}")
        client.delete(f"/agents/{agent['id']}")


def test_acceptance_and_cancellation_race_has_one_terminal_review(board_edit_api: tuple) -> None:
    client, board, project = board_edit_api
    session = session_for(client, project)
    try:
        card = create_card(client, session, board, creation_id=uuid4().hex, title="Before")
        turn, request = propose(client, session, card, title="After")
        path = f"/sessions/{session['id']}/turns/{turn['id']}/cancel"
        with ThreadPoolExecutor(max_workers=2) as pool:
            accepting = pool.submit(accept, client, session, request)
            cancelling = pool.submit(client.post, path)
            accepted = accepting.result()
            assert cancelling.result().is_success
        events = completed(client, session, turn)
        [event] = [event["data"] for event in events if event["event"] == "tool_approval.resolved"]
        [review] = history(client, session)["items"]
        persisted = read_card(client, board, card["id"])
        assert review["outcome"] == event["edit_outcome"]
        if accepted.status_code == 202:
            assert persisted["title"] == "After"
            assert review["outcome"] == "applied"
            assert accept(client, session, request).json() == accepted.json()
        else:
            assert_problem(accepted, 409, "tool_approval_not_pending")
            assert persisted["title"] == "Before"
            assert review["outcome"] == "cancelled"
    finally:
        client.delete(f"/sessions/{session['id']}")


def test_edit_preserves_prior_launch_input(board_edit_api: tuple) -> None:
    from test_agents import create_agent

    client, board, project = board_edit_api
    if "project-board-runs" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise project-board-runs")
    session = session_for(client, project)
    agent = create_agent(client, "conformance")
    launched: list[str] = []
    try:
        card = create_card(
            client,
            session,
            board,
            creation_id=uuid4().hex,
            title="Assignment",
            description="Before",
        )
        runs = f"{board}/cards/{card['id']}/runs"

        def launch() -> tuple[str, str]:
            response = client.post(
                workflow_url(client, runs),
                json={
                    "launch_id": uuid4().hex,
                    "task_type": "task",
                    "agent_id": agent["id"],
                },
            )
            assert response.status_code == 201, response.text
            run = response.json()
            launched.append(run["session_id"])
            return run["session_id"], run["turn_id"]

        def first_input(session_id: str) -> str:
            response = client.get(f"/sessions/{session_id}/messages")
            assert response.status_code == 200, response.text
            first = next(item for item in response.json()["items"] if item["role"] == "user")
            return first["content"][0]["text"]

        old_id, old_turn = launch()
        completed(client, {"id": old_id}, {"id": old_turn})
        assert first_input(old_id) == "Before"
        turn, request = propose(client, session, card, description="After")
        assert_json(accept(client, session, request), 202, "tool_approval_resolution")
        completed(client, session, turn)
        new_id, new_turn = launch()
        completed(client, {"id": new_id}, {"id": new_turn})
        assert first_input(old_id) == "Before"
        assert first_input(new_id) == "After"
        assert {run["session_id"] for run in client.get(runs).json()["items"]} == {old_id, new_id}
    finally:
        for session_id in [session["id"], *launched]:
            client.delete(f"/sessions/{session_id}")
        client.delete(f"/agents/{agent['id']}")


def test_typed_add_missing_description_approval_then_launch(board_edit_api: tuple) -> None:
    from test_agents import create_agent

    client, board, project = board_edit_api
    if "project-board-runs" not in client.get("/info").json()["capabilities"]:
        pytest.skip("implementation does not advertise project-board-runs")
    session = session_for(client, project)
    agent = create_agent(client, "conformance")
    launched: list[str] = []
    try:
        card = create_card(
            client,
            session,
            board,
            creation_id=uuid4().hex,
            title="Missing details",
            task_type="bug",
        )
        assert card["task_type"] == "bug"
        assert card["description"] is None
        turn, request = propose(client, session, card, description="Detailed launch brief")
        assert [
            (change["field"], change["before"], change["after"])
            for change in request["preview"]["changes"]
        ] == [("description", None, "Detailed launch brief")]
        assert read_card(client, board, card["id"]) == card
        accepted = assert_json(accept(client, session, request), 202, "tool_approval_resolution")
        assert accepted["edit_outcome"] == "applied"
        events = completed(client, session, turn)
        assert sum(event["event"] == "tool.returned" for event in events) == 1
        assert assert_json(accept(client, session, request), 202, "tool_approval_resolution") == (
            accepted
        )
        [review] = history(client, session)["items"]
        assert review["outcome"] == "applied"
        saved = read_card(client, board, card["id"])
        assert saved["task_type"] == "bug"
        assert saved["description"] == "Detailed launch brief"

        response = client.post(
            workflow_url(client, f"{board}/cards/{card['id']}/runs"),
            json={
                "launch_id": uuid4().hex,
                "task_type": "bug",
                "agent_id": agent["id"],
            },
        )
        launched_run = assert_json(response, 201, run_schema(client))
        launched.append(launched_run["session_id"])
        assert launched_run["task_type"] == "bug"
        completed(client, {"id": launched_run["session_id"]}, {"id": launched_run["turn_id"]})
        messages_response = client.get(f"/sessions/{launched_run['session_id']}/messages")
        assert messages_response.status_code == 200, messages_response.text
        assert [
            part
            for message in messages_response.json()["items"]
            if message["role"] == "user"
            for part in message["content"]
        ] == [{"type": "text", "text": "Detailed launch brief"}]
    finally:
        for session_id in [session["id"], *launched]:
            client.delete(f"/sessions/{session_id}")
        client.delete(f"/agents/{agent['id']}")
