"""HTTP-only checks for the negotiated task relation graph."""

import json
from collections.abc import Iterator
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from conftest import v2_url
from test_agents import create_agent
from test_board_edit_approvals import board_turn, completed, create_card, decide, read_card
from test_projects import _project_api
from test_session_panel import frames, next_event, open_events
from test_task_result_history import finish, finish_input, results, start
from test_task_session_links import chat, project
from test_tool_approvals import pending_requests, stream, until
from test_user_input import TERMINAL_EVENTS, assert_json, assert_problem, validator

Fixture = tuple[httpx.Client, str, dict, ExitStack]


@pytest.fixture
def relations_api(base_url: str) -> Iterator[Fixture]:
    for client, _, projects in _project_api(base_url, "task-relations"):
        caps = set(client.get("/info").raise_for_status().json()["capabilities"])
        assert {
            "project-kanban-board",
            "task-result-history",
            "project-board-edit-approval",
        } <= caps
        backends = client.get("/backends").raise_for_status().json()["backends"]
        if not any(backend["id"] == "conformance" for backend in backends):
            pytest.skip("requires the deterministic board turn fixture")
        with ExitStack() as cleanup:
            project_id, owner = project(client, projects, cleanup)
            session_id = chat(client, cleanup, project_id=project_id, backend_id="conformance")
            yield client, f"{owner}/board", {"id": session_id}, cleanup


def add(client: httpx.Client, board: str, session: dict, title: str, **fields: object) -> dict:
    return create_card(client, session, board, creation_id=uuid4().hex, title=title, **fields)


def relation(kind: str, peer: dict, **selectors: str) -> dict:
    return {
        "kind": kind,
        "target_card_id": peer["id"],
        "reason": "Needed for the plan.",
        **selectors,
    }


def returned(client: httpx.Client, session: dict, turn: dict) -> dict:
    events = completed(client, session, turn)
    [text] = [event["data"]["tool_result"] for event in events if event["event"] == "tool.returned"]
    return json.loads(text.removeprefix("[tool error] "))


def review(client: httpx.Client, session: dict, action: str, **fields: object) -> tuple[dict, dict]:
    turn = board_turn(client, session, action, **fields)
    with stream(client, session["id"], turn["id"]) as records:
        event = until(records, "tool_approval.requested", *TERMINAL_EVENTS)[-1]["data"]
    validator("event").validate(event)
    assert event["type"] == "tool_approval.requested", event
    request = event["approval_request"]
    assert pending_requests(client, session) == [request]
    assert "preview" not in request and request["eligible_for_reuse"] is False
    return turn, request


def test_provenance_inspection_and_atomic_board_events(relations_api: Fixture) -> None:
    client, board, session, _ = relations_api
    source = add(client, board, session, "Source")
    source_path = f"{board}/cards/{source['id']}"
    first, second = (start(client, source_path)["worker"]["id"] for _ in range(2))
    event_path = f"/sessions/{session['id']}/events"
    baseline = None
    caps = client.get("/info").raise_for_status().json()["capabilities"]
    if "session-panel" in caps:
        with open_events(client, event_path) as live:
            add(client, board, session, "Event baseline")
            _, baseline, event = next_event(live, "board.updated")
    origin = relation("derived_from", source, source_worker_id=first)
    inputs = {
        "creation_id": uuid4().hex,
        "title": "Produced",
        "relations": [origin, relation("depends_on", source)],
    }
    made = create_card(client, session, board, **inputs)
    assert len(made["relations"]) == 2
    assert [item["id"] for item in made["blockers"]] == [source["id"]]
    snapshot = assert_json(client.get(board), 200, "project_board")
    projected = next(card for card in snapshot["cards"] if card["id"] == made["id"])
    assert projected["relations"] == made["relations"] and projected["blockers"] == made["blockers"]
    assert create_card(client, session, board, **inputs)["id"] == made["id"]
    other = finish(client, source_path, finish_input(second))["result"]
    pending = next(
        link
        for link in read_card(client, board, made["id"])["relations"]
        if link["kind"] == "derived_from"
    )
    assert pending.get("source_worker_id") == first and "source_result_id" not in pending
    exact = finish(client, source_path, finish_input(first))["result"]
    produced = next(
        link
        for link in read_card(client, board, source["id"])["relations"]
        if link["direction"] == "produced"
    )
    assert produced["id"] == pending["id"] and produced["source_result_id"] == exact["id"]
    assert results(client, source_path)["items"] == [exact, other]
    assert read_card(client, board, made["id"])["blockers"] == []
    turn = board_turn(client, session, "inspect", card_id=source["id"], result_id=exact["id"])
    assert exact["id"] in json.dumps(returned(client, session, turn))
    if baseline is not None:
        add(client, board, session, "Event sentinel")
        timeout = httpx.Timeout(10, read=0.3)
        with open_events(client, event_path, last_event_id=baseline, timeout=timeout) as replay:
            changes = (data for name, _, data in frames(replay) if name == "board.updated")
            assert [next(changes)["project_id"] for _ in range(4)] == [event["project_id"]] * 4
            with pytest.raises(httpx.ReadTimeout):
                next(changes)


def test_exact_review_denied_removal_and_complete_cycle(relations_api: Fixture) -> None:
    client, board, session, _ = relations_api
    a = add(client, board, session, "A")
    b = add(client, board, session, "B", relations=[relation("depends_on", a)])
    c = add(client, board, session, "C")
    turn, request = review(
        client, session, "link", card_id=a["id"], relation=relation("depends_on", c)
    )
    preview = request["relation_preview"]
    assert preview["subject"]["id"] == a["id"] and preview["object"]["id"] == c["id"]
    assert_problem(decide(client, session, request, decision="allow_once"), 400, "validation_error")
    body = {"decision": "allow_once", "preview_id": preview["preview_id"]}
    assert_problem(decide(client, session, request, **body, extra=True), 400, "validation_error")
    receipt = assert_json(decide(client, session, request, **body), 202, "tool_approval_resolution")
    assert receipt["relation_outcome"] == "applied"
    assert decide(client, session, request, **body).json() == receipt
    events = completed(client, session, turn)
    [resolution] = [event["data"] for event in events if event["event"] == "tool_approval.resolved"]
    validator("event").validate(resolution)
    assert resolution["relation_outcome"] == "applied"
    assert resolution["approval_request"]["relation_preview"] == preview

    turn = board_turn(client, session, "link", card_id=c["id"], relation=relation("depends_on", b))
    cycle = returned(client, session, turn)
    validator("board_dependency_cycle").validate(cycle)
    assert [step["id"] for step in cycle["cycle"]] == [item["id"] for item in (c, b, a, c)]
    assert [step["title"] for step in cycle["cycle"]] == ["C", "B", "A", "C"]

    [link] = [
        item
        for item in read_card(client, board, a["id"])["relations"]
        if item["direction"] == "depends_on"
    ]
    turn, request = review(
        client, session, "unlink", relation_id=link["id"], reason="The plan changed."
    )
    denied = decide(
        client,
        session,
        request,
        decision="deny",
        preview_id=request["relation_preview"]["preview_id"],
    )
    assert assert_json(denied, 202, "tool_approval_resolution")["relation_outcome"] == "denied"
    completed(client, session, turn)
    assert link in read_card(client, board, a["id"])["relations"]


def test_all_supported_start_families_report_direct_blockers(relations_api: Fixture) -> None:
    client, board, session, cleanup = relations_api
    caps = set(client.get("/info").raise_for_status().json()["capabilities"])
    prerequisites = [add(client, board, session, name) for name in ("Left", "Right")]
    expected = {item["id"] for item in prerequisites}
    initial = [relation("depends_on", item) for item in prerequisites]
    task = add(client, board, session, "Dependent", description="Start a check.", relations=initial)
    path = f"{board}/cards/{task['id']}"

    def blocked(target: str, action: str, body: dict) -> None:
        before = client.get(target).raise_for_status().json()
        response = client.post(v2_url(client, f"{target}/{action}"), json=body)
        error = assert_problem(response, 409, "board_dependency_blocked")
        assert {blocker["id"] for blocker in error["blockers"]} == expected
        assert client.get(target).raise_for_status().json() == before

    blocked(path, "take", {"request_id": uuid4().hex})
    if "task-session-links" in caps:
        blocked(path, "take-into-chat", {"request_id": uuid4().hex, "session_id": session["id"]})
    turn = board_turn(client, session, "take", card_id=task["id"])
    error = returned(client, session, turn)
    assert error["code"] == "board_dependency_blocked"
    assert {blocker["id"] for blocker in error["blockers"]} == expected
    turn = board_turn(client, session, "inspect", column_id=task["column_id"], ready=True)
    ready = {item["id"] for item in returned(client, session, turn)["cards"]}
    assert task["id"] not in ready and expected <= ready

    if "project-board-runs" in caps:
        agent = create_agent(client, "conformance")
        cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
        roster = [{"agent_id": agent["id"], "display_name": name} for name in ("One", "Two")]
        for task_type in ("task", "ideas", "review", "debate"):
            if task_type != "task" and f"scenario-runs-{task_type}" not in caps:
                continue
            run_card = add(
                client,
                board,
                session,
                "Run " + task_type,
                task_type=task_type,
                description="Start a check.",
                relations=initial,
            )
            run_path = f"{board}/cards/{run_card['id']}"
            body = {"task_type": task_type, "launch_id": uuid4().hex, "agent_participants": roster}
            if task_type == "review":
                body["holder_index"] = 0
            blocked(run_path, "runs", body)
            if task_type == "task":
                blocked(
                    run_path,
                    "runs",
                    {"task_type": "task", "agent_id": agent["id"], "launch_id": uuid4().hex},
                )
