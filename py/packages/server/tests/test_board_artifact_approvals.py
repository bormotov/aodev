"""Artifact removal is a durable, exact approval of a single input."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.authors import local_human_author
from aodev_core.board_artifacts import ArtifactRemovalPreview, ArtifactStatus
from aodev_core.board_relations import CardReference
from aodev_core.domain import AgentConfig, Author, Project, ToolCall, Turn
from aodev_core.errors import ToolArgumentError
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_server.board_artifacts import BoardArtifactReader
from aodev_server.conformance_backend import ConformanceBackend
from aodev_server.kanban_tools import DETACH, project_board_tools
from aodev_server.openspec import StubOpenSpecProbe
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _build_app, _settings
from test_board_artifact_reads import change, ref
from test_relation_approvals import AUTH, MERGE, wait_pending


@pytest.fixture
def review_board(tmp_path: Path):
    active = change(tmp_path / "project" / "openspec" / "changes" / "test-change", "2026-01-02")
    store = SqliteSessionStore(tmp_path / "db")
    probe = StubOpenSpecProbe()
    app = _build_app(
        settings=_settings(auth_enabled=True, token="relation-fixture"),
        store=store,
        workspace_root=tmp_path,
        backends={"conformance": ConformanceBackend()},
        openspec_probe=probe,
    )
    with TestClient(app, headers=AUTH) as client:
        workspace = client.get("/v1/info").json()["active_workspace_id"]
        collection = f"/v1/workspaces/{workspace}/projects"
        created = client.post(collection, json={"name": "References", "directory": "project"})
        owner = created.headers["location"]
        project_id = created.json()["id"]
        client.patch(
            owner, json={"board_enabled": True, "openspec_enabled": True}, headers=MERGE
        ).raise_for_status()
        session_id = (
            client.post(
                "/v1/sessions", json={"project_id": project_id, "backend_id": "conformance"}
            )
            .raise_for_status()
            .json()["id"]
        )
        project = client.portal.call(store.get_project, project_id)
        reader = BoardArtifactReader(store, probe)
        targets = client.portal.call(reader.prepare, project, (ref("tasks", section="2"),))

        async def seed():
            card = await store.create_board_card(
                workspace, project_id, creation_id="card", title="Card", artifacts=targets
            )
            [link] = await store.list_board_artifacts(workspace, project_id)
            return card, link

        card, link = client.portal.call(seed)
        yield client, owner, session_id, store, project, card, link, active, reader


def test_review_stales_when_target_archives(review_board):
    client, owner, session_id, _, _, card, link, active, _ = review_board
    session = f"/v1/sessions/{session_id}"
    response = client.post(
        f"{session}/turns",
        json={
            "text": "/board-detach "
            + json.dumps(
                {
                    "card_id": card.id,
                    "artifact_id": link.id,
                    "reason": "Cleanup",
                }
            )
        },
    ).raise_for_status()
    turn_id = response.json()["id"]
    request = wait_pending(client, session_id)
    preview = request["artifact_preview"]
    assert preview["artifact"]["reference"]["archived"] is False
    archive = active.parent / "archive" / f"{datetime.now(UTC).date()}-test-change"
    archive.parent.mkdir()
    active.rename(archive)
    decision = {"preview_id": request["id"], "decision": "allow_once"}
    answer = client.post(f"{session}/tool-approvals/{request['id']}/answer", json=decision)
    assert answer.status_code == 409
    assert answer.json()["code"] == "tool_approval_not_pending"
    events = client.get(f"{session}/turns/{turn_id}/events").text
    assert events.count('"artifact_outcome":"stale"') == 1
    [remaining] = client.get(f"{owner}/board/cards/{card.id}").json()["input_artifacts"]
    assert remaining["id"] == link.id and remaining["reference"]["archived"]


def test_interruption_and_wrong_session_leave_broken_input(review_board):
    client, owner, session_id, store, project, card, link, active, _ = review_board
    (active / "tasks.md").unlink()
    session = f"/v1/sessions/{session_id}"
    text = f'/board-detach {{"card_id":"{card.id}","artifact_id":"{link.id}","reason":"Broken"}}'
    turn_id = client.post(f"{session}/turns", json={"text": text}).raise_for_status().json()["id"]
    request = wait_pending(client, session_id)
    assert request["artifact_preview"]["artifact"]["status"] == "unavailable"
    answer = f"/tool-approvals/{request['id']}/answer"
    decision = {"preview_id": request["id"], "decision": "allow_once"}
    wrong = client.portal.call(
        lambda: store.resolve_artifact_approval(
            session_id,
            request["id"],
            Author("human", "other"),
            "allow_once",
            request["id"],
            datetime.now(UTC).isoformat(),
            current=True,
        )
    )
    assert wrong is None
    other = (
        client.post("/v1/sessions", json={"project_id": project.id, "backend_id": "conformance"})
        .raise_for_status()
        .json()["id"]
    )
    assert client.post(f"/v1/sessions/{other}{answer}", json=decision).status_code == 404
    # A normal message cannot answer the suspended review.
    client.post(f"{session}/turns", json={"text": "Yes, remove it."})
    assert wait_pending(client, session_id) == request
    client.post(f"{session}/turns/{turn_id}/cancel").raise_for_status()
    assert client.post(session + answer, json=decision).status_code == 409
    assert len(client.get(f"{owner}/board/cards/{card.id}").json()["input_artifacts"]) == 1
    client.get(f"{session}/turns/{turn_id}/events")
    fresh = client.post(f"{session}/turns", json={"text": text}).raise_for_status().json()["id"]
    request = wait_pending(client, session_id)
    accepted = (
        client.post(
            f"{session}/tool-approvals/{request['id']}/answer",
            json={
                "decision": "allow_once",
                "preview_id": request["id"],
            },
        )
        .raise_for_status()
        .json()
    )
    assert accepted["artifact_outcome"] == "applied"
    assert "tool_approval.resolved" in client.get(f"{session}/turns/{fresh}/events").text
    assert client.get(f"{owner}/board/cards/{card.id}").json()["input_artifacts"] == []


def test_detach_requires_review_and_cannot_be_invoked_directly(review_board):
    client, _, session_id, store, project, card, link, _, reader = review_board
    args = dict(
        invoking_store=store,
        session_id=session_id,
        history_enabled=True,
        artifact_reader=reader,
        agent_name="Agent",
        project_name=project.name,
    )
    scope = (store, project.workspace_id, project.id, Author("agent", "agent"))
    assert DETACH not in {item.spec.name for item in project_board_tools(*scope, **args)}
    tool = next(
        item
        for item in project_board_tools(*scope, **args, review_user=local_human_author())
        if item.spec.name == DETACH
    )
    assert tool.spec.requires_approval and not tool.spec.reusable_approval_eligible
    with pytest.raises(ToolArgumentError, match="exact user approval"):
        client.portal.call(
            tool.invoke,
            ToolCall(
                "call",
                DETACH,
                {
                    "card_id": card.id,
                    "artifact_id": link.id,
                    "reason": "Remove",
                },
            ),
        )


def test_pending_preview_survives_store_reopen(tmp_path: Path):
    async def seed():
        db = tmp_path / "sessions.db"
        store = SqliteSessionStore(db)
        active = change(tmp_path / "project" / "openspec" / "changes" / "test-change", "2026-01-02")
        project = Project("project", "workspace", "Project", str(active.parents[2]))
        scope = project.workspace_id, project.id
        await store.create_project(project)
        await store.set_board_enabled(*scope, True)
        project = await store.set_openspec_enabled(*scope, True)
        targets = await BoardArtifactReader(store, StubOpenSpecProbe()).prepare(project, (ref(),))
        card = await store.create_board_card(
            *scope, creation_id="card", title="Card", artifacts=targets
        )
        [link] = await store.list_board_artifacts(*scope)
        session = await store.create(
            AgentConfig("agent", "Agent"), workspace_id=scope[0], project_id=scope[1]
        )
        now = datetime.now(UTC)
        await store.create_turn(Turn("turn", session.id, "running", now))
        preview = ArtifactRemovalPreview(
            "preview",
            scope[0],
            project.name,
            "agent",
            "Agent",
            local_human_author(),
            CardReference.from_card(card),
            1,
            link,
            ArtifactStatus.AVAILABLE,
            None,
            "Remove",
        )
        request = ToolApprovalRequest(
            "preview",
            session.id,
            "turn",
            session.agent_participants[0].id,
            "call",
            DETACH,
            DETACH,
            False,
            created_at=now.isoformat(),
            artifact_preview=preview,
        )
        await store.create_tool_approval_request(request)
        await store.aclose()

        reopened = SqliteSessionStore(db)
        [pending] = await reopened.list_pending_tool_approval_requests(session.id)
        assert pending.artifact_preview == preview
        await reopened.aclose()
        return db, session.id, scope

    db, session_id, scope = asyncio.run(seed())
    store = SqliteSessionStore(db)
    app = _build_app(
        store=store,
        workspace_root=tmp_path,
        openspec_probe=StubOpenSpecProbe(),
        settings=_settings(auth_enabled=True, token="relation-fixture"),
    )
    with TestClient(app, headers=AUTH) as client:
        path = f"/v1/sessions/{session_id}"
        assert client.get(f"{path}/tool-approval-requests").json()["items"] == []
        response = client.post(
            f"{path}/tool-approvals/preview/answer",
            json={
                "decision": "allow_once",
                "preview_id": "preview",
            },
        )
        assert response.status_code == 409
        assert client.portal.call(store.list_board_artifacts, *scope)
