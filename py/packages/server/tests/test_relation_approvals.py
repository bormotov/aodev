"""Exact relation reviews through the authenticated approval channel."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest
from aodev_core.authors import local_human_author
from aodev_core.board_relations import RelationAddition, RelationInput, RelationKind
from aodev_core.domain import AgentConfig, Project, Turn
from aodev_core.task_session_links import TaskLinkSource
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_server.conformance_backend import ConformanceBackend
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _build_app, _settings

AUTH = {"Authorization": "Bearer relation-fixture"}
MERGE = {"content-type": "application/merge-patch+json"}
SCOPE = ("workspace", "project")
NOW = "2026-12-30T12:00:00Z"


def app_for(tmp_path: Path, store: SqliteSessionStore) -> TestClient:
    return TestClient(
        _build_app(
            settings=_settings(auth_enabled=True, token="relation-fixture"),
            store=store,
            workspace_root=tmp_path,
            backends={"conformance": ConformanceBackend()},
        ),
        headers=AUTH,
    )


def create_card(client: TestClient, project: str, creation_id: str, title: str) -> dict:
    response = client.post(
        f"{project}/board/cards", json={"creation_id": creation_id, "title": title}
    )
    assert response.status_code == 201, response.text
    return response.json()


def wait_pending(client: TestClient, session_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/v1/sessions/{session_id}/tool-approval-requests")
        assert response.status_code == 200, response.text
        if response.json()["items"]:
            [item] = response.json()["items"]
            return item
        time.sleep(0.02)
    pytest.fail("no relation review was presented")


def test_relation_review_denial_exact_answer_and_replay(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with app_for(tmp_path, store) as client:
        workspace = client.get("/v1/info").json()["active_workspace_id"]
        collection = f"/v1/workspaces/{workspace}/projects"
        project_path = client.post(collection, json={"name": "Relations"}).headers["location"]
        assert (
            client.patch(project_path, json={"board_enabled": True}, headers=MERGE).status_code
            == 200
        )
        a = create_card(client, project_path, "a", "A")
        c = create_card(client, project_path, "c", "C")
        session = client.post(
            "/v1/sessions",
            json={"backend_id": "conformance", "project_id": project_path.rsplit("/", 1)[1]},
        ).json()
        path = f"/v1/sessions/{session['id']}"
        turn = client.post(
            f"{path}/turns",
            json={
                "text": "/board-link "
                + json.dumps(
                    {
                        "card_id": a["id"],
                        "relation": {
                            "kind": "depends_on",
                            "target_card_id": c["id"],
                            "reason": "Needed first.",
                        },
                    }
                )
            },
        ).json()
        request = wait_pending(client, session["id"])
        preview = request["relation_preview"]
        assert "preview" not in request and request["eligible_for_reuse"] is False
        assert (preview["subject"]["id"], preview["object"]["id"]) == (a["id"], c["id"])
        assert preview["blocking_effect"] == "adds_prerequisite"
        answer = f"{path}/tool-approvals/{request['id']}/answer"

        response = client.post(answer, json={"decision": "allow_once"})
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
        response = client.post(answer, json={"decision": "allow_in_session"})
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "tool_approval_ineligible"
        response = client.post(answer, json={"decision": "allow_once", "preview_id": "wrong"})
        assert response.status_code == 400, response.text

        denied = client.post(answer, json={"decision": "deny", "preview_id": preview["preview_id"]})
        assert denied.status_code == 202, denied.text
        receipt = denied.json()
        assert receipt["relation_preview"] == preview
        assert receipt["relation_outcome"] == "denied"
        assert (
            client.post(
                answer, json={"decision": "deny", "preview_id": preview["preview_id"]}
            ).json()
            == receipt
        )
        events = client.get(f"{path}/turns/{turn['id']}/events").text
        assert events.count("event: tool_approval.resolved") == 1
        assert '"relation_outcome":"denied"' in events
        assert client.get(f"{project_path}/board/cards/{a['id']}").json()["relations"] == []


def test_pending_relation_review_is_recoverable_then_expires_on_reopen(tmp_path: Path) -> None:
    db = tmp_path / "sessions.db"

    async def seed():
        store = SqliteSessionStore(db)
        await store.create_project(Project(SCOPE[1], SCOPE[0], "Project"))
        await store.set_board_enabled(*SCOPE, True)
        a = await store.create_board_card(*SCOPE, creation_id="a", title="A")
        b = await store.create_board_card(*SCOPE, creation_id="b", title="B")
        session = await store.create(
            AgentConfig("agent", "Agent"), workspace_id=SCOPE[0], project_id=SCOPE[1]
        )
        await store.create_turn(Turn("turn", session.id, "running", started_at=NOW))
        review = await store.prepare_relation_review(
            *SCOPE,
            "preview",
            RelationAddition(a.id, RelationInput(RelationKind.DEPENDS_ON, b.id, "Needed.")),
            TaskLinkSource(session.id, "call", "message"),
            local_human_author(),
            local_human_author(),
            project_name="Project",
            agent_name="Agent",
        )
        await store.create_tool_approval_request(
            ToolApprovalRequest(
                review.id,
                session.id,
                "turn",
                session.agent_participants[0].id,
                "call",
                "project_board_link",
                "project_board_link",
                False,
                created_at=NOW,
                updated_at=NOW,
                relation_preview=review.preview(),
            )
        )
        await store.aclose()
        return session.id, review.preview()

    session_id, preview = asyncio.run(seed())
    peer = SqliteSessionStore(db)
    [recovered] = asyncio.run(peer.list_pending_tool_approval_requests(session_id))
    asyncio.run(peer.aclose())
    assert recovered.relation_preview == preview

    store = SqliteSessionStore(db)
    with app_for(tmp_path, store) as client:
        path = f"/v1/sessions/{session_id}"
        response = client.post(
            f"{path}/tool-approvals/{preview.preview_id}/answer",
            json={"decision": "allow_once", "preview_id": preview.preview_id},
        )
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "tool_approval_not_pending"
        assert client.get(f"{path}/tool-approval-requests").json()["items"] == []
        graph = client.portal.call(store.get_board_relation_graph, *SCOPE)
        assert graph.relations == ()
