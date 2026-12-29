"""HTTP checks for optional board session projections."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import ExitStack
from datetime import datetime
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pytest
from board_workflow import run_schema, workflow_url
from test_agents import create_agent
from test_projects import (
    MERGE_PATCH,
    _project_api,
    assert_json,
    assert_problem,
    create_project,
    set_board,
)
from test_user_input import dismiss_request, pending_items

CAPABILITY = "project-board-session-summaries"


@pytest.fixture
def summary_board(base_url: str) -> Iterator[tuple[httpx.Client, str, str]]:
    for client, _, collection in _project_api(base_url, CAPABILITY):
        project = create_project(client, collection, name=f"Summaries {uuid4().hex}")
        detail = f"{collection}/{project['id']}"
        try:
            set_board(client, detail, True)
            yield client, collection, detail
        finally:
            client.delete(detail)


def create_card(client: httpx.Client, project: str) -> str:
    cards = f"{project}/board/cards"
    card = assert_json(
        client.post(
            cards, json={"creation_id": uuid4().hex, "title": "Summary", "description": "Work"}
        ),
        201,
        "project_board_card",
    )
    return f"{cards}/{card['id']}"


def read_card(client: httpx.Client, card: str) -> dict:
    detail = assert_json(client.get(card), 200, "project_board_card")
    snapshot = assert_json(client.get(card.split("/cards/")[0]), 200, "project_board")
    assert detail == next(item for item in snapshot["cards"] if item["id"] == detail["id"])
    return detail


def history(client: httpx.Client, card: str) -> list[dict]:
    return assert_json(client.get(f"{card}/runs"), 200, "project_board_card_run_history")["items"]


def wait_for_session(client: httpx.Client, session_id: str, **expected: object) -> dict:
    deadline = monotonic() + 10
    while True:
        session = assert_json(client.get(f"/sessions/{session_id}"), 200, "session")
        if all(key in session and session[key] == value for key, value in expected.items()):
            return session
        assert monotonic() < deadline, (session, expected)
        sleep(0.03)


def delete_session(client: httpx.Client, session_id: str) -> None:
    path = f"/sessions/{session_id}"
    response = client.get(path)
    if response.status_code == 404:
        return
    if active := assert_json(response, 200, "session")["active_turn_id"]:
        client.post(f"{path}/turns/{active}/cancel").raise_for_status()
        wait_for_session(client, session_id, active_turn_id=None)
    assert client.delete(path).status_code == 204


def launch(
    client: httpx.Client, cleanup: ExitStack, card: str, agent_id: str, prefix: str = ""
) -> str:
    run = assert_json(
        client.post(
            workflow_url(client, f"{card}/runs"),
            json={"launch_id": prefix + uuid4().hex, "task_type": "task", "agent_id": agent_id},
        ),
        201,
        run_schema(client),
    )
    cleanup.callback(delete_session, client, run["session_id"])
    wait_for_session(client, run["session_id"], active_turn_id=None)
    return run["session_id"]


def test_board_session_summary_priority_and_current_metadata(
    summary_board: tuple[httpx.Client, str, str],
) -> None:
    client, _, project = summary_board
    capabilities = set(client.get("/info").raise_for_status().json()["capabilities"])
    assert "project-board-runs" in capabilities
    card = create_card(client, project)
    empty = read_card(client, card)
    assert (empty["session_count"], empty["recent_sessions"]) == (0, [])
    assert history(client, card) == []

    backends = {
        item["id"] for item in client.get("/backends").raise_for_status().json()["backends"]
    }
    if "conformance" not in backends:
        pytest.skip("priority and completion require the scripted conformance backend")
    agent = create_agent(client, "conformance")
    with ExitStack() as cleanup:
        cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
        sessions = [
            launch(client, cleanup, card, agent["id"], "board-summary-tie-" if index >= 3 else "")
            for index in range(5)
        ]
        first, second = sessions[:2]
        before = history(client, card)
        assert len(before) == 5
        assert {entry["session_id"] for entry in before} == set(sessions)
        assert before == sorted(
            before,
            key=lambda entry: (datetime.fromisoformat(entry["created_at"]), entry["launch_id"]),
            reverse=True,
        )
        by_session = {entry["session_id"]: entry for entry in before}
        if os.getenv("CONFORMANCE_BOARD_SUMMARY_TIES") == "1":
            assert by_session[sessions[3]]["created_at"] == by_session[sessions[4]]["created_at"]

        # History orders equal timestamps by launch ID; the preview uses session ID.
        expected_recent = sorted(
            before,
            key=lambda entry: (
                -datetime.fromisoformat(entry["created_at"]).timestamp(),
                entry["session_id"],
            ),
        )
        assert [item["session_id"] for item in read_card(client, card)["recent_sessions"]] == [
            item["session_id"] for item in expected_recent[:3]
        ]

        renamed = assert_json(
            client.patch(
                f"/sessions/{first}", headers=MERGE_PATCH, json={"title": "Renamed launch"}
            ),
            200,
            "session",
        )
        slow = assert_json(
            client.post(f"/sessions/{second}/turns", json={"text": "/slow"}), 202, "turn"
        )
        if "user-input" in capabilities:
            waiting = assert_json(
                client.post(f"/sessions/{first}/turns", json={"text": "/ask-user"}), 202, "turn"
            )
            wait_for_session(client, first, active_turn_id=waiting["id"], waiting_for_user=True)

        active = read_card(client, card)
        assert active["session_count"] == 5
        assert len(active["recent_sessions"]) == 3
        if "user-input" in capabilities:
            assert [item["session_id"] for item in active["recent_sessions"][:2]] == [first, second]
            assert active["recent_sessions"][0]["waiting_for_user"] is True
        else:
            assert active["recent_sessions"][0]["session_id"] == second
        assert active["recent_sessions"][-1]["session_id"] == expected_recent[0]["session_id"]

        latest = history(client, card)
        assert [(entry["launch_id"], entry["created_at"]) for entry in latest] == [
            (entry["launch_id"], entry["created_at"]) for entry in before
        ]
        for entry in latest:
            state = assert_json(client.get(f"/sessions/{entry['session_id']}"), 200, "session")
            assert entry["available"] is True
            assert (entry["title"], entry["active_turn_id"]) == (
                state["title"],
                state["active_turn_id"],
            )
            if "user-input" in capabilities:
                assert entry["waiting_for_user"] is state["waiting_for_user"]
            else:
                assert "waiting_for_user" not in entry
        assert (
            next(entry for entry in latest if entry["session_id"] == first)["title"]
            == renamed["title"]
        )
        assert (
            next(entry for entry in latest if entry["session_id"] == second)["active_turn_id"]
            == slow["id"]
        )

        # Compare each preview's live fields to the full history.
        latest_by_session = {entry["session_id"]: entry for entry in latest}
        for preview in active["recent_sessions"]:
            assert preview == {
                key: latest_by_session[preview["session_id"]][key] for key in preview
            }

        if "user-input" in capabilities:
            requests = pending_items(client, {"id": first})
            assert len(requests) == 1
            dismiss_request(client, {"id": first}, requests[0])
            wait_for_session(client, first, active_turn_id=None, waiting_for_user=False)
            ended = next(entry for entry in history(client, card) if entry["session_id"] == first)
            assert ended["active_turn_id"] is None and ended["waiting_for_user"] is False
            assert ended["created_at"] == by_session[first]["created_at"]
            assert read_card(client, card)["recent_sessions"][0]["session_id"] == second


def test_board_session_summary_retains_history_after_move_and_delete(
    summary_board: tuple[httpx.Client, str, str],
) -> None:
    client, collection, project = summary_board
    capabilities = set(client.get("/info").raise_for_status().json()["capabilities"])
    card = create_card(client, project)
    with ExitStack() as cleanup:
        other = create_project(client, collection, name=f"Destination {uuid4().hex}")
        destination = f"{collection}/{other['id']}"
        cleanup.callback(client.delete, destination)
        set_board(client, destination, True)
        other_card = create_card(client, destination)

        backends = [
            item["id"] for item in client.get("/backends").raise_for_status().json()["backends"]
        ]
        agent = create_agent(client, "conformance" if "conformance" in backends else backends[0])
        cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
        session_id = launch(client, cleanup, card, agent["id"])
        before = history(client, card)[0]
        assert before["available"] is True

        if "session-project-move" in capabilities:
            moved = assert_json(
                client.patch(
                    f"/sessions/{session_id}",
                    headers=MERGE_PATCH,
                    json={"project_id": other["id"], "title": "Moved launch"},
                ),
                200,
                "session",
            )
            assert moved["project_id"] == other["id"]
            assert history(client, card) == [{**before, "title": moved["title"]}]
            assert read_card(client, card)["recent_sessions"][0]["title"] == moved["title"]
            assert read_card(client, other_card)["session_count"] == 0
            assert history(client, other_card) == []

        delete_session(client, session_id)
        unavailable = {
            "session_id": session_id,
            "created_at": before["created_at"],
            "available": False,
        }
        deleted = read_card(client, card)
        assert deleted["session_count"] == 1
        assert deleted["recent_sessions"] == [unavailable]
        assert history(client, card) == [
            {**unavailable, "launch_id": before["launch_id"], "task_type": before["task_type"]}
        ]

        foreign = card.replace(project, destination, 1)
        for path in (foreign, f"{foreign}/runs"):
            assert_problem(client.get(path), 404, "project_board_card_not_found")
        set_board(client, project, False)
        for path in (f"{project}/board", card, f"{card}/runs"):
            assert_problem(client.get(path), 404, "project_board_unavailable")
