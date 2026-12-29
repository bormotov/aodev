"""HTTP-only coverage for listSessionTasks, listProjectBoardCardSessions,
resolveProjectBoardCard and takeProjectBoardCardIntoChat.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from board_workflow import (
    action_schema,
    finish_card,
    has_task_result_history,
    run_schema,
    take_card,
    workflow_url,
)
from conftest import auth_headers, v2_url
from test_agents import create_agent
from test_board_edit_approvals import board_turn, completed
from test_board_session_summaries import delete_session, history, wait_for_session
from test_projects import (
    MERGE_PATCH,
    _project_api,
    assert_json,
    assert_problem,
    create_project,
    set_board,
)

CAPABILITY = "task-session-links"


def project(client: httpx.Client, collection: str, cleanup: ExitStack) -> tuple[str, str]:
    project_id = create_project(client, collection, name=f"Links {uuid4().hex}")["id"]
    path = f"{collection}/{project_id}"
    cleanup.callback(client.delete, path)
    set_board(client, path, True)
    return project_id, path


@pytest.fixture
def link_api(base_url: str) -> Iterator[tuple[httpx.Client, str, str, ExitStack]]:
    for client, workspace, collection in _project_api(base_url, CAPABILITY):
        with ExitStack() as cleanup:
            yield client, workspace, collection, cleanup


def chat(client: httpx.Client, cleanup: ExitStack, **body: object) -> str:
    session = assert_json(client.post("/sessions", json=body), 201, "session")
    cleanup.callback(delete_session, client, session["id"])
    return session["id"]


def card(client: httpx.Client, owner: str, title: str, **body: object) -> str:
    route = f"{owner}/board/cards"
    data = assert_json(
        client.post(route, json={"creation_id": uuid4().hex, "title": title, **body}),
        201,
        "project_board_card",
    )
    return f"{route}/{data['id']}"


def links(client: httpx.Client, path: str, schema: str, key: str) -> list[dict]:
    params: dict[str, int | str] = {"limit": 1}
    items = []
    seen_cursors = set()
    while True:
        page = assert_json(client.get(path, params=params), 200, schema)
        assert len(page["items"]) <= 1
        items.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
        assert page["items"] and cursor not in seen_cursors
        seen_cursors.add(cursor)
        params["cursor"] = cursor
    assert len({item[key] for item in items}) == len(items)
    for item in items:
        events = item["events"]
        assert events == sorted(
            events,
            key=lambda event: (
                -datetime.fromisoformat(event["created_at"]).timestamp(),
                event["event_id"],
            ),
        )
        assert len({event["event_id"] for event in events}) == len(events)
        assert set(item["origins"]) == {event["origin"] for event in events}
        assert item["latest_at"] == events[0]["created_at"]
    return items


def take(client: httpx.Client, path: str, session_id: str, **body: object) -> tuple[dict, str]:
    response = client.post(
        workflow_url(client, f"{path}/take-into-chat"),
        json={"request_id": uuid4().hex, "session_id": session_id, **body},
    )
    schema = "take_into_chat_admission_v2" if has_task_result_history(client) else "turn"
    turn = assert_json(response, 202, schema)
    location = response.headers["location"]
    assert location.endswith(f"/sessions/{session_id}/turns/{turn['id']}")
    assert turn["user_message_id"]
    return turn, location


def user_input(client: httpx.Client, session_id: str, turn: dict) -> dict:
    response = client.get(f"/sessions/{session_id}/messages").raise_for_status().json()
    return next(
        message for message in response["items"] if message["id"] == turn["user_message_id"]
    )


def tool_card(client: httpx.Client, session_id: str, action: str, **arguments: object) -> dict:
    import json

    session = {"id": session_id}
    turn = board_turn(client, session, action, **arguments)
    events = completed(client, session, turn)
    assert events[-1]["event"] == "turn.finished", events
    result = next(
        event["data"]["tool_result"] for event in events if event["event"] == "tool.returned"
    )
    return json.loads(result)


def test_task_link_origins_and_movement(link_api: tuple) -> None:
    client, workspace, collection, cleanup = link_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    assert {"projects", "project-kanban-board"} <= set(capabilities)
    if not {"project-board-runs", "session-project-move"} <= set(capabilities):
        pytest.skip("run and reassignment require the corresponding capabilities")
    if "conformance" not in {b["id"] for b in client.get("/backends").json()["backends"]}:
        pytest.skip("agent-origin checks require the scripted conformance backend")
    a, a_path = project(client, collection, cleanup)
    b, b_path = project(client, collection, cleanup)
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    session_id = chat(client, cleanup, project_id=a, agent_id=agent["id"])
    session = f"/sessions/{session_id}"
    inputs = {
        "creation_id": uuid4().hex,
        "title": "Prepare release",
        "description": "Recheck notes",
    }
    created = tool_card(client, session_id, "add", **inputs)
    card_id = created["id"]
    a_card = f"{a_path}/board/cards/{card_id}"
    assert tool_card(client, session_id, "take", card_id=card_id)["id"] == card_id
    assert tool_card(client, session_id, "add", **inputs)["id"] == card_id
    turn, _ = take(client, a_card, session_id)
    wait_for_session(client, session_id, active_turn_id=None)
    started = assert_json(
        client.post(
            workflow_url(client, f"{a_card}/runs"),
            json={"launch_id": uuid4().hex, "task_type": "task", "agent_id": agent["id"]},
        ),
        201,
        run_schema(client),
    )
    launch_session = started["session_id"]
    cleanup.callback(delete_session, client, launch_session)
    launch_state = wait_for_session(client, launch_session, active_turn_id=None)
    assert launch_state["title"] == inputs["title"]
    assert wait_for_session(client, session_id, active_turn_id=None)["title"] == inputs["title"]
    [launch_row] = history(client, a_card)
    assert launch_row["session_id"] == launch_session
    assert launch_row["available"]

    def check(expected_owners: set[str]) -> None:
        tasks = links(client, f"{session}/tasks", "linked_task_page", "card_id")
        assert {item["project_id"] for item in tasks} == expected_owners
        a_task = next(item for item in tasks if item["project_id"] == a)
        assert a_task["card_id"] == card_id
        assert [e["origin"] for e in a_task["events"]] == ["take_into_chat", "take", "creation"]
        assert a_task["events"][0]["message_id"] == turn["user_message_id"]
        assert all(e["message_id"] for e in a_task["events"])
        back = links(client, f"{a_card}/sessions", "linked_session_page", "session_id")
        assert {item["session_id"] for item in back} == {session_id, launch_session}
        assert (
            next(item["events"] for item in back if item["session_id"] == session_id)
            == a_task["events"]
        )
        run = next(item for item in back if item["session_id"] == launch_session)
        assert run["origins"] == ["run"] and run["events"][0]["message_id"]
        owner = assert_json(
            client.get(f"/workspaces/{workspace}/board-cards/{card_id}"), 200, "board_card_owner"
        )
        assert owner == {"card_id": card_id, "project_id": a}
        session_state = assert_json(client.get(session), 200, "session")
        assert session_state["task_link_count"] == len(tasks)
        assert [item["card_id"] for item in session_state["linked_tasks"]] == [
            item["card_id"] for item in tasks
        ]
        card_state = assert_json(client.get(a_card), 200, "project_board_card")
        assert card_state["linked_session_count"] == len(back)
        assert [item["session_id"] for item in card_state["linked_sessions"]] == [
            item["session_id"] for item in back
        ]
        if "project-board-session-summaries" in capabilities:
            assert card_state["session_count"] == 1
            assert [item["session_id"] for item in card_state["recent_sessions"]] == [
                launch_session
            ]
        assert history(client, a_card) == [launch_row]

    check({a})
    assert_json(client.patch(session, json={"project_id": b}, headers=MERGE_PATCH), 200, "session")
    check({a})
    assert_problem(
        client.post(
            workflow_url(client, f"{a_card}/take-into-chat"),
            json={"session_id": session_id, "request_id": uuid4().hex},
        ),
        409,
        "task_chat_project_mismatch",
    )
    b_card = card(client, b_path, "Second project")
    take(client, b_card, session_id)
    state = wait_for_session(client, session_id, active_turn_id=None)
    assert state["title"] == inputs["title"]
    check({a, b})
    assert_json(
        client.patch(session, json={"project_id": None}, headers=MERGE_PATCH), 200, "session"
    )
    check({a, b})
    [b_link] = links(client, f"{b_card}/sessions", "linked_session_page", "session_id")
    assert b_link["session_id"] == session_id and b_link["available"]
    set_board(client, a_path, False)
    unavailable = next(
        item
        for item in links(client, f"{session}/tasks", "linked_task_page", "card_id")
        if item["card_id"] == card_id
    )
    assert not unavailable["available"]
    assert all(event["message_id"] is None for event in unavailable["events"])
    assert client.get(f"/workspaces/{workspace}/board-cards/{card_id}").status_code == 404
    set_board(client, a_path, True)
    check({a, b})


@pytest.mark.parametrize("column", ["backlog", "in_progress", "done"])
def test_take_literal_replay_and_workflow(link_api: tuple, column: str) -> None:
    client, _, collection, cleanup = link_api
    owner, path = project(client, collection, cleanup)
    session_id = chat(client, cleanup, project_id=owner, backend_id="conformance")
    session = f"/sessions/{session_id}"
    assert_json(client.patch(session, headers=MERGE_PATCH, json={"title": None}), 200, "session")
    title = "/compact @Agent"
    description = "  Keep **formatting** and ${context}.\n"
    if column != "backlog":
        description = None
    target = card(client, path, title, description=description)
    if column != "backlog":
        receipt = assert_json(take_card(client, target), 200, action_schema(client, "take"))
        if column == "done":
            worker_id = receipt.get("worker", {}).get("id", "missing")
            assert_json(
                finish_card(client, target, worker_id), 200, action_schema(client, "finish")
            )
    before = assert_json(client.get(target), 200, "project_board_card")
    key = uuid4().hex
    turn, location = take(client, target, session_id, request_id=key)
    wait_for_session(client, session_id, active_turn_id=None)
    assert take(client, target, session_id, request_id=key) == (turn, location)
    repeated, _ = take(client, target, session_id)
    assert repeated["id"] != turn["id"]
    state = wait_for_session(client, session_id, active_turn_id=None)
    assert state["title"] in ("", None)
    assert state["task_link_count"] == 1
    literal = title if not description else f"{title}\n\n{description}"
    for admission in (turn, repeated):
        message = user_input(client, session_id, admission)
        assert message["content"] == [{"type": "text", "text": literal}]
        assert not message.get("command")
    [pair] = links(client, f"{target}/sessions", "linked_session_page", "session_id")
    assert {event["message_id"] for event in pair["events"]} == {
        turn["user_message_id"],
        repeated["user_message_id"],
    }
    after = assert_json(client.get(target), 200, "project_board_card")
    if column == "backlog":
        assert after["taker"]["kind"] == "human"
        assert after["column_id"] != before["column_id"]
    else:
        assert after["taker"] == before["taker"]
        if not has_task_result_history(client):
            assert after["column_id"] == before["column_id"]
    if has_task_result_history(client):
        assert {turn["worker_id"], repeated["worker_id"]} <= {
            worker["id"] for worker in after["active_workers"]
        }
        if column == "done":
            assert after["column_id"] != before["column_id"]
    assert after["linked_session_count"] == 1
    if "session_count" in after:
        assert after["session_count"] == 0 and history(client, target) == []
    another = card(client, path, "Other card")
    payload = {"request_id": key, "session_id": session_id}
    assert_problem(
        client.post(workflow_url(client, f"{another}/take-into-chat"), json=payload),
        409,
        "task_chat_request_conflict",
    )
    assert_problem(
        client.post(
            workflow_url(client, f"{target}/take-into-chat"), json={**payload, "text": "extra"}
        ),
        400,
        "validation_error",
    )
    set_board(client, path, False)
    assert (
        client.post(workflow_url(client, f"{target}/take-into-chat"), json=payload).status_code
        == 404
    )


def test_take_uses_group_recipient_defaults_and_checks_busy(link_api: tuple) -> None:
    client, _, collection, cleanup = link_api
    info = client.get("/info").raise_for_status().json()
    if "multi-agent-chats" not in info["capabilities"]:
        pytest.skip("group checks require multi-agent-chats")
    owner, path = project(client, collection, cleanup)
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    session_id = chat(
        client,
        cleanup,
        project_id=owner,
        title="User title",
        agent_participants=[
            {"agent_id": agent["id"], "display_name": label} for label in ("First", "Second")
        ],
    )
    session_path = f"/sessions/{session_id}"
    session = assert_json(client.get(session_path), 200, "session")
    _, selected = [
        item["id"] for item in session["session_participants"] if item["kind"] == "agent"
    ]
    target = card(client, path, "Discuss with @First")
    key = uuid4().hex
    turn, _ = take(client, target, session_id, recipient_ids=[selected], request_id=key)
    assert turn["participant_id"] == selected
    wait_for_session(client, session_id, active_turn_id=None)
    default, _ = take(client, target, session_id)
    assert default["participant_id"] == selected
    wait_for_session(client, session_id, active_turn_id=None)
    assert user_input(client, session_id, default)["content"] == [
        {"type": "text", "text": "Discuss with @First"}
    ]
    assert_problem(
        client.post(
            workflow_url(client, f"{target}/take-into-chat"),
            json={"session_id": session_id, "request_id": key},
        ),
        409,
        "task_chat_request_conflict",
    )
    assert_problem(
        client.post(
            workflow_url(client, f"{target}/take-into-chat"),
            json={
                "session_id": session_id,
                "request_id": uuid4().hex,
                "recipient_ids": ["missing"],
            },
        ),
        400,
        "validation_error",
    )
    pause = assert_json(
        client.post(f"{session_path}/turns", json={"text": "/slow", "recipient_ids": [selected]}),
        202,
        "turn",
    )
    untouched = card(client, path, "Busy")
    assert_problem(
        client.post(
            workflow_url(client, f"{untouched}/take-into-chat"),
            json={"session_id": session_id, "request_id": uuid4().hex},
        ),
        409,
        "answers_pending",
    )
    client.post(f"{session_path}/turns/{pause['id']}/cancel").raise_for_status()
    assert wait_for_session(client, session_id, active_turn_id=None)["title"] == "User title"
    assert not links(client, f"{untouched}/sessions", "linked_session_page", "session_id")


def test_task_link_capability_gate_on_legacy_http_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "version": "v1",
                "implementation": "legacy",
                "active_workspace_id": "legacy-workspace",
                "capabilities": ["projects", "project-kanban-board"],
            },
        )

    class LegacyClient(httpx.Client):
        def __init__(self, **kwargs: object) -> None:
            super().__init__(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", LegacyClient)
    with pytest.raises(pytest.skip.Exception, match=CAPABILITY):
        next(_project_api("https://legacy.test/v1", CAPABILITY))
    assert seen == ["/v1/info"]


def test_link_routes_require_authentication(base_url: str) -> None:
    if not auth_headers():
        pytest.skip("authentication checks require the authenticated conformance profile")
    with httpx.Client(base_url=base_url, headers=auth_headers()) as client:
        info = client.get("/info").raise_for_status().json()
    if CAPABILITY not in info["capabilities"]:
        pytest.skip(f"implementation does not advertise {CAPABILITY}")
    workspace = f"/workspaces/{info['active_workspace_id']}"
    target = f"{workspace}/projects/missing/board/cards/missing"
    with httpx.Client(base_url=base_url) as client:
        for path in (
            "/sessions/missing/tasks",
            f"{workspace}/board-cards/missing",
            f"{target}/sessions",
        ):
            assert client.get(path).status_code == 401
        action = f"{target}/take-into-chat"
        assert client.post(action, json={}).status_code == 401
        if "task-result-history" in info["capabilities"]:
            assert client.post(v2_url(client, action), json={}).status_code == 401


def test_board_tool_results_report_scoped_references_without_chat_contents(link_api: tuple) -> None:
    client, _, collection, cleanup = link_api
    owner, path = project(client, collection, cleanup)
    session_id = chat(client, cleanup, project_id=owner, backend_id="conformance")
    another = chat(client, cleanup, project_id=owner, backend_id="conformance")
    before = {
        "creation_id": uuid4().hex,
        "title": "Prepare notes",
        "description": "Card content only",
    }
    first = tool_card(client, session_id, "add", **before)
    assert first["linked_sessions"] == [{"session_id": session_id, "origins": ["creation"]}]
    second = tool_card(client, session_id, "add", creation_id=uuid4().hex, title="Next task")
    assert first["id"] != second["id"]
    taken = tool_card(client, another, "take", card_id=first["id"])
    assert {item["session_id"]: item["origins"] for item in taken["linked_sessions"]} == {
        session_id: ["creation"],
        another: ["take"],
    }
    replay = tool_card(client, another, "add", **before)
    assert replay["linked_sessions"] == taken["linked_sessions"]
    cards = tool_card(client, another, "inspect")["cards"]
    assert {item["id"]: item["linked_sessions"] for item in cards} == {
        first["id"]: taken["linked_sessions"],
        second["id"]: second["linked_sessions"],
    }
    assert all(
        set(ref) == {"session_id", "origins"} for item in cards for ref in item["linked_sessions"]
    )
    pairs = links(client, f"/sessions/{session_id}/tasks", "linked_task_page", "card_id")
    assert {item["card_id"] for item in pairs} == {first["id"], second["id"]}
    [taken_pair] = links(client, f"/sessions/{another}/tasks", "linked_task_page", "card_id")
    [event] = taken_pair["events"]
    source = client.get(f"/sessions/{another}/messages").raise_for_status().json()["items"]
    assistant = next(message for message in source if message["id"] == event["message_id"])
    assert assistant["role"] == "assistant"
    assert any(call["name"] == "project_board_take" for call in assistant["tool_calls"])
    other_card = f"{path}/board/cards/{first['id']}"
    assert len(links(client, f"{other_card}/sessions", "linked_session_page", "session_id")) == 2


def test_failed_inference_keeps_task_chat_admission(link_api: tuple) -> None:
    client, _, collection, cleanup = link_api
    owner, path = project(client, collection, cleanup)
    session_id = chat(client, cleanup, project_id=owner, backend_id="conformance")
    target = card(client, path, "/fail")
    key = uuid4().hex
    turn, location = take(client, target, session_id, request_id=key)
    events = completed(client, {"id": session_id}, turn)
    assert events[-1]["event"] == "turn.failed"
    assert wait_for_session(client, session_id, active_turn_id=None)["title"] == "/fail"
    assert user_input(client, session_id, turn)["content"] == [{"type": "text", "text": "/fail"}]
    assert take(client, target, session_id, request_id=key) == (turn, location)
    state = assert_json(client.get(target), 200, "project_board_card")
    assert state["taker"]["kind"] == "human"
    [linked] = links(client, f"{target}/sessions", "linked_session_page", "session_id")
    assert (
        len(linked["events"]) == 1 and linked["events"][0]["message_id"] == turn["user_message_id"]
    )
