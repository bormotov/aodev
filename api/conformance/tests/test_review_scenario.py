"""HTTP conformance for the optional Review scenario."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pytest
from board_workflow import (
    assert_scenario_history,
    has_task_result_history,
    run_schema,
    workflow_url,
)
from conftest import auth_headers
from test_agents import create_agent
from test_projects import assert_json, assert_problem, create_project, set_board

type ReviewAPI = tuple[httpx.Client, str, list[dict]]


@pytest.fixture
def review_api(base_url: str) -> Iterator[ReviewAPI]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        capabilities = set(info["capabilities"])
        if "scenario-runs-review" not in capabilities:
            pytest.skip("implementation does not advertise scenario-runs-review")
        assert {"project-board-runs", "scenario-runs-ideas"} <= capabilities
        projects = f"/workspaces/{info['active_workspace_id']}/projects"
        with ExitStack() as cleanup:
            project = create_project(client, projects, name=f"Review {uuid4().hex}")
            detail = f"{projects}/{project['id']}"
            cleanup.callback(client.delete, detail)
            set_board(client, detail, True)
            backends = client.get("/backends").json()["backends"]
            backend_ids = [backend["id"] for backend in backends]
            backend = os.getenv("CONFORMANCE_REVIEW_BACKEND_ID")
            if backend is None:
                backend = "conformance" if "conformance" in backend_ids else backend_ids[0]
            agent = create_agent(client, backend)
            cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
            roster = [
                {"agent_id": agent["id"], "display_name": "Reviewer"},
                {"agent_id": agent["id"], "display_name": "Holder"},
            ]

            def delete_sessions() -> None:
                for session in client.get("/sessions", params={"project_id": project["id"]}).json()[
                    "items"
                ]:
                    path = f"/sessions/{session['id']}"
                    if (scenario := session.get("scenario")) and scenario["status"] == "running":
                        client.post(f"{path}/messages/{scenario['message_id']}/cancel")
                    client.delete(path)

            cleanup.callback(delete_sessions)
            yield client, f"{detail}/board", roster


def make_card(client: httpx.Client, board: str, description: str, task_type: str = "review") -> str:
    card = assert_json(
        client.post(
            f"{board}/cards",
            json={
                "creation_id": uuid4().hex,
                "title": "Review conformance",
                "description": description,
                "task_type": task_type,
            },
        ),
        201,
        "project_board_card",
    )
    return f"{board}/cards/{card['id']}"


def history(client: httpx.Client, card: str) -> list[dict]:
    return assert_json(client.get(f"{card}/runs"), 200, "project_board_card_run_history")["items"]


def launch_body(roster: list[dict], **settings: object) -> dict:
    return {
        "launch_id": uuid4().hex,
        "task_type": "review",
        "agent_participants": roster,
        "holder_index": 1,
        **settings,
    }


def launch(client: httpx.Client, card: str, body: dict) -> dict:
    return assert_json(
        client.post(workflow_url(client, f"{card}/runs"), json=body), 201, run_schema(client)
    )


def test_review_launch_validation_and_replay(
    review_api: ReviewAPI,
) -> None:
    client, board, roster = review_api
    description = "  The original draft.\n"
    card = make_card(client, board, description)
    body = launch_body(roster)
    missing_holder = {key: value for key, value in body.items() if key != "holder_index"}
    invalid = [
        missing_holder,
        {**body, "agent_participants": roster[:1]},
        {**body, "agent_participants": roster * 3},
        *({**body, "holder_index": value} for value in (-1, 2, True, 0.5, "1", None)),
        *({**body, "max_rounds": value} for value in (0, 11, True, 1.5, "2", None)),
        {**body, "max_proposals": 3},
        {**body, "unknown": True},
    ]
    for request in invalid:
        assert_problem(
            client.post(workflow_url(client, f"{card}/runs"), json=request), 400, "validation_error"
        )
    assert_problem(
        client.post(
            workflow_url(client, f"{card}/runs"), json={**body, "input_result_id": uuid4().hex}
        ),
        404,
        "project_board_result_not_found",
    )
    assert history(client, card) == []
    project_id = board.split("/")[-2]
    assert client.get("/sessions", params={"project_id": project_id}).json()["items"] == []

    run = launch(client, card, body)
    session_path = f"/sessions/{run['session_id']}"
    session = assert_json(client.get(session_path), 200, "session")
    members = [member for member in session["session_participants"] if member["kind"] == "agent"]
    assert [member["agent_id"] for member in members] == [roster[0]["agent_id"]] * 2
    assert members[0]["id"] != members[1]["id"]
    assert session["scenario"]["review"]["holder"]["membership_id"] == members[1]["id"]
    assert session["scenario"]["review"]["max_rounds"] == 3
    messages = client.get(f"{session_path}/messages").json()["items"]
    assert messages[0]["content"] == [{"type": "text", "text": description}]

    replay = launch(client, card, {**body, "max_rounds": 3})
    assert replay["session_id"] == run["session_id"]
    assert replay["turn_id"] == run["turn_id"]
    for change in ({"holder_index": 0}, {"max_rounds": 4}):
        assert_problem(
            client.post(workflow_url(client, f"{card}/runs"), json={**body, **change}),
            409,
            "project_board_run_conflict",
        )
    assert [item["launch_id"] for item in history(client, card)] == [body["launch_id"]]

    assert_json(
        client.patch(
            card,
            headers={"Content-Type": "application/merge-patch+json"},
            json={"task_type": "bug"},
        ),
        200,
        "project_board_card",
    )
    assert_problem(
        client.post(workflow_url(client, f"{card}/runs"), json={**body, "launch_id": uuid4().hex}),
        409,
        "project_board_task_type_conflict",
    )
    assert [item["launch_id"] for item in history(client, card)] == [body["launch_id"]]

    ideas = make_card(client, board, description, "ideas")
    for change in ({"holder_index": 0}, {"max_rounds": 3}):
        assert_problem(
            client.post(
                workflow_url(client, f"{ideas}/runs"),
                json={
                    "launch_id": uuid4().hex,
                    "task_type": "ideas",
                    "agent_participants": roster,
                    **change,
                },
            ),
            400,
            "validation_error",
        )
    assert history(client, ideas) == []


@pytest.fixture
def scripted_review(review_api: ReviewAPI) -> ReviewAPI:
    if not os.getenv("CONFORMANCE_REVIEW_BACKEND_ID"):
        pytest.skip("set CONFORMANCE_REVIEW_BACKEND_ID for scripted Review scenarios")
    return review_api


def await_progress(client: httpx.Client, session: str, predicate: Callable[[dict], bool]) -> dict:
    deadline = monotonic() + 30
    while True:
        progress = assert_json(client.get(session), 200, "session")["scenario"]
        assert 0 <= progress["completed_steps"] <= progress["total_steps"]
        if predicate(progress):
            return progress
        assert progress["status"] == "running" and monotonic() < deadline, progress
        sleep(0.05)


def test_review_attachment_is_separate_from_initial_draft(scripted_review: ReviewAPI) -> None:
    client, board, roster = scripted_review
    ideas = make_card(client, board, "Conformance Ideas reference.", "ideas")
    request = launch_body(roster, task_type="ideas", max_proposals=1)
    del request["holder_index"]
    reference = launch(client, ideas, request)
    reference_session = f"/sessions/{reference['session_id']}"
    progress = await_progress(client, reference_session, lambda p: p["status"] == "completed")
    result_id = progress["result_id"]

    description = "Conformance Review with Ideas reference."
    card = make_card(client, board, description)
    run = launch(client, card, launch_body(roster, input_result_id=result_id, max_rounds=1))
    session = f"/sessions/{run['session_id']}"
    assert client.get(f"{session}/messages").json()["items"][0]["content"] == [
        {"type": "text", "text": description}
    ]
    final = await_progress(client, session, lambda p: p["status"] == "completed")
    assert final["review"]["draft"] == description
    blank = make_card(client, board, " ")
    assert_problem(
        client.post(
            workflow_url(client, f"{blank}/runs"),
            json=launch_body(roster, input_result_id=result_id),
        ),
        400,
        "validation_error",
    )
    assert history(client, blank) == []


def test_review_closure_publication_and_reuse(scripted_review: ReviewAPI) -> None:
    client, board, roster = scripted_review
    description = "Conformance Review publication."
    card = make_card(client, board, description)
    request = launch_body(roster, max_rounds=1)
    run = launch(client, card, request)
    session = f"/sessions/{run['session_id']}"
    revision = await_progress(client, session, lambda p: p["phase"] == "revision")
    assert revision["review"]["draft"] == description
    assert revision["review"]["round"] == 1
    accepted, outstanding = revision["review"]["threads"]
    assert accepted["classification"] == outstanding["classification"] == "blocking"
    base = f"{card}/runs/{request['launch_id']}/comments"
    close = f"{base}/{accepted['id']}/close"
    if auth_headers():
        with httpx.Client(base_url=client.base_url) as anonymous:
            assert anonymous.post(close).status_code == 401
    project_collection = board.rsplit("/", 2)[0]
    foreign = create_project(client, project_collection, name=f"Foreign Review {uuid4().hex}")
    foreign_detail = f"{project_collection}/{foreign['id']}"
    try:
        set_board(client, foreign_detail, True)
        foreign_close = f"{foreign_detail}/board" + close.removeprefix(board)
        assert_problem(client.post(foreign_close), 404, "project_board_review_comment_not_found")
    finally:
        client.delete(foreign_detail)

    closed = assert_json(client.post(close), 200, "review_thread")
    assert closed["decision"]["outcome"] == "accepted_risk"
    assert closed["decision"]["actor_id"]
    assert assert_json(client.post(close), 200, "review_thread")["decision"] == closed["decision"]
    final = await_progress(client, session, lambda p: p["status"] == "completed")
    assert final["completed_steps"] == final["total_steps"]
    result_path = f"{board}/results/{final['result_id']}"
    result = assert_json(client.get(result_path), 200, "project_board_result")
    assert_scenario_history(client, card, run, "completed", result["id"])
    assert result["kind"] == "review"
    assert result["options"] == result["unscored_option_ids"] == []
    assert result["review"]["accepted_risk_ids"] == [accepted["id"]]
    assert result["review"]["open_disagreement_ids"] == [outstanding["id"]]
    assert result["review"]["draft"] == "Conformance Review revised."
    assert all(thread["replies"] for thread in result["review"]["threads"])
    assert_problem(
        client.post(f"{base}/{outstanding['id']}/close"),
        409,
        "project_board_review_comment_conflict",
    )
    assert assert_json(client.get(card), 200, "project_board_card")["description"] == description
    assert client.delete(session).status_code == 204
    [entry] = history(client, card)
    assert entry["available"] is False and entry["result_id"] == result["id"]
    assert assert_json(client.get(result_path), 200, "project_board_result") == result
    listed = assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")
    assert [(item["id"], item["kind"]) for item in listed["items"]] == [(result["id"], "review")]

    followup = "Conformance Review with published reference."
    card = make_card(client, board, followup)
    reused = launch(client, card, launch_body(roster, input_result_id=result["id"], max_rounds=1))
    reuse_progress = await_progress(
        client, f"/sessions/{reused['session_id']}", lambda p: p["status"] == "completed"
    )
    assert reuse_progress["review"]["draft"] == followup


def test_review_stop_prevents_publication(scripted_review: ReviewAPI) -> None:
    client, board, roster = scripted_review
    card = make_card(client, board, "Conformance Review stopped.")
    run = launch(client, card, launch_body(roster, max_rounds=1))
    session = f"/sessions/{run['session_id']}"
    progress = await_progress(client, session, lambda p: p["phase"] == "revision")
    assert_scenario_history(client, card, run, "running")
    cancel = f"{session}/messages/{progress['message_id']}/cancel"
    for _ in range(2):
        assert assert_json(client.post(cancel), 200, "session")["scenario"]["status"] == "cancelled"
    assert client.post(f"{session}/turns", json={"text": "Ordinary follow-up."}).status_code == 202
    [entry] = history(client, card)
    assert entry["scenario_status"] == "cancelled" and entry.get("result_id") is None
    assert_scenario_history(client, card, run, "cancelled")
    assert (
        assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")["items"] == []
    )


def test_review_rejected_submissions_record_one_failure(scripted_review: ReviewAPI) -> None:
    client, board, roster = scripted_review
    if not has_task_result_history(client):
        pytest.skip("requires task-result-history")
    card = make_card(client, board, "Conformance Review failure.")
    run = launch(client, card, launch_body(roster, max_rounds=1))
    failed = await_progress(
        client, f"/sessions/{run['session_id']}", lambda p: p["status"] == "failed"
    )
    assert failed["failure_count"] and not failed.get("result_id")
    assert_scenario_history(client, card, run, "failed")
    assert (
        assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")["items"] == []
    )
