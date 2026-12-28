"""Authentication, admission and interruption checks for exact board reviews."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.authors import builtin_tool_author
from aodev_core.board_edits import BoardCardEdit, BoardEditPreview
from aodev_core.domain import AgentConfig, Author, Project, ToolApproval, Turn
from aodev_core.kanban import BoardTaskType
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_server.conformance_backend import ConformanceBackend
from aodev_server.kanban_tools import UPDATE
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _build_app, _settings
from test_kanban_tools import MERGE, create_card, new_project

AUTH = {"Authorization": "Bearer board-fixture"}
SCOPE = ("workspace", "project")
NOW = "2026-12-28T12:00:00Z"


def wait_pending(client, session_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/v1/sessions/{session_id}/tool-approval-requests")
        assert response.status_code == 200, response.text
        if response.json()["items"]:
            [item] = response.json()["items"]
            return item
        time.sleep(0.02)
    pytest.fail("no exact board review was presented")


@pytest.mark.parametrize("authenticated", [False, True])
def test_existing_grant_cannot_apply_edit(tmp_path: Path, authenticated: bool) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    settings = _settings(
        auth_enabled=authenticated, token="board-fixture" if authenticated else None
    )
    with TestClient(
        _build_app(
            settings=settings,
            store=store,
            workspace_root=tmp_path,
            backends={"conformance": ConformanceBackend()},
        ),
        headers=AUTH if authenticated else {},
    ) as client:
        project = new_project(client, "Review")
        card = create_card(client, project, "Original")
        path = f"{project}/board/cards/{card['id']}"
        response = client.post(
            "/v1/sessions",
            json={
                "backend_id": "conformance",
                "project_id": project.rsplit("/", 1)[1],
            },
        )
        assert response.status_code == 201, response.text
        session = response.json()
        [member] = [item for item in session["session_participants"] if item["kind"] == "agent"]
        client.portal.call(
            store.create_tool_approval,
            ToolApproval(
                "legacy-grant",
                session["id"],
                member["id"],
                builtin_tool_author(UPDATE).id,
                UPDATE,
                NOW,
            ),
        )
        turn_path = f"/v1/sessions/{session['id']}/turns"
        text = "/board-edit " + json.dumps(
            {"card_id": card["id"], "reason": "User requested a change.", "title": "New"}
        )
        started = client.post(turn_path, json={"text": text})
        assert started.status_code == 202
        events_path = f"{turn_path}/{started.json()['id']}/events"

        if authenticated:
            request = wait_pending(client, session["id"])
            assert request["tool_id"] == builtin_tool_author(UPDATE).id
            assert not request["eligible_for_reuse"]
            assert client.get(path).json()["title"] == "Original"
            answer_path = f"/v1/sessions/{session['id']}/tool-approvals/{request['id']}/answer"
            assert (
                client.post(answer_path, json={"decision": "allow_in_session"}).status_code == 409
            )
            assert client.post(answer_path, json={"decision": "deny"}).status_code == 202
        events = client.get(events_path).text
        assert "event: turn.finished" in events
        assert ("event: tool_approval.requested" in events) == authenticated
        assert client.get(path).json()["title"] == "Original"


def test_interrupted_review_expires_on_reopen_and_preserves_binding(tmp_path: Path) -> None:
    db = tmp_path / "sessions.db"

    async def seed():
        store = SqliteSessionStore(db)
        await store.create_project(Project(SCOPE[1], SCOPE[0], "Project"))
        await store.set_board_enabled(*SCOPE, True)
        card = await store.create_board_card(*SCOPE, creation_id="card", title="Original")
        session = await store.create(
            AgentConfig("agent", "Agent"),
            workspace_id=SCOPE[0],
            project_id=SCOPE[1],
        )
        member = session.agent_participants[0].id
        await store.create_turn(Turn("turn", session.id, "running", started_at=NOW))
        preview = BoardEditPreview.prepare(
            BoardCardEdit.from_arguments(
                {"card_id": card.id, "reason": "Discussed", "title": "Interrupted"},
                set(BoardTaskType),
            ),
            card,
            1,
            preview_id="preview",
            project_id=SCOPE[1],
            project_name="Project",
        )
        request = ToolApprovalRequest(
            "approval",
            session.id,
            "turn",
            member,
            "call",
            builtin_tool_author(UPDATE).id,
            UPDATE,
            False,
            created_at=NOW,
            updated_at=NOW,
        )
        await store.create_board_edit_request(
            request, SCOPE[0], Author("human", "local-human"), preview
        )
        wrong = await store.resolve_board_edit_request(
            session.id,
            request.id,
            Author("human", "someone-else"),
            "allow_once",
            preview.preview_id,
            datetime.now(UTC).isoformat(),
            set(BoardTaskType),
        )
        assert wrong is None
        assert await store.get_board_card(*SCOPE, card.id) == card
        await store.aclose()
        return session.id, card.id

    session_id, card_id = asyncio.run(seed())
    store = SqliteSessionStore(db)
    with TestClient(
        _build_app(
            settings=_settings(auth_enabled=True, token="board-fixture"),
            store=store,
            workspace_root=tmp_path,
            backends={"conformance": ConformanceBackend()},
        ),
        headers=AUTH,
    ) as client:
        path = f"/v1/sessions/{session_id}"
        response = client.post(
            f"{path}/tool-approvals/approval/answer",
            json={"decision": "allow_once", "preview_id": "preview"},
        )
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "tool_approval_not_pending"
        assert client.get(f"{path}/tool-approval-requests").json()["items"] == []
        [review] = client.get(f"{path}/board-edit-reviews").json()["items"]
        assert review["outcome"] == "expired"
        assert review["preview"]["card_id"] == card_id
        assert client.portal.call(store.get_board_card, *SCOPE, card_id).title == "Original"


def test_disabling_board_closes_review_and_notifies_agent(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(
            settings=_settings(auth_enabled=True, token="board-fixture"),
            store=store,
            workspace_root=tmp_path,
            backends={"conformance": ConformanceBackend()},
        ),
        headers=AUTH,
    ) as client:
        project = new_project(client, "Review")
        card = create_card(client, project, "Original")
        response = client.post(
            "/v1/sessions",
            json={
                "backend_id": "conformance",
                "project_id": project.rsplit("/", 1)[1],
            },
        )
        session_id = response.json()["id"]
        path = f"/v1/sessions/{session_id}"
        text = "/board-edit " + json.dumps(
            {"card_id": card["id"], "reason": "Discussed", "title": "Should never apply"}
        )
        turn = client.post(f"{path}/turns", json={"text": text}).json()
        pending = wait_pending(client, session_id)
        assert (
            client.patch(project, headers=MERGE, json={"board_enabled": False}).status_code == 200
        )
        response = client.post(
            f"{path}/tool-approvals/{pending['id']}/answer",
            json={
                "decision": "allow_once",
                "preview_id": pending["preview"]["preview_id"],
            },
        )
        assert response.status_code == 409, response.text
        events = client.get(f"{path}/turns/{turn['id']}/events").text
        assert events.count("event: tool_approval.resolved") == 1
        [review] = client.get(f"{path}/board-edit-reviews").json()["items"]
        assert review["outcome"] == "failed"
        assert client.patch(project, headers=MERGE, json={"board_enabled": True}).status_code == 200
        assert client.get(f"{project}/board/cards/{card['id']}").json()["title"] == "Original"
