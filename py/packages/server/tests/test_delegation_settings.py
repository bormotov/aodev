"""Validation and persistence of delegation settings."""

import json

from aodev_core.domain import ToolCall, ToolCallChunk
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api.app import create_app
from aodev_server.conformance_backend import ASK_USER_QUESTIONS, ConformanceBackend
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _settings
from test_branch_continuation import wait_until


def test_delegation_configuration(tmp_path):
    path = tmp_path / "sessions.db"

    def app(*, delegation: bool):
        store = SqliteSessionStore(path)
        return create_app(
            settings=_settings(),
            backends={"conformance": ConformanceBackend()},
            store=store,
            turn_store=store,
            subagent_delegation_enabled=delegation,
            clock=SystemClock(),
            ids=Uuid4IdGenerator(),
        )

    with TestClient(app(delegation=False)) as client:
        response = client.post(
            "/v2/agents", json={"name": "Architect", "backend_id": "conformance"}
        )
        assert response.status_code == 201, response.text
        assert "delegation" not in response.json()
        architect = response.headers["location"]
        architect_id = response.json()["id"]

    headers = {"Content-Type": "application/merge-patch+json"}
    with TestClient(app(delegation=True)) as client:
        defaults = {"executors": [], "max_active": 3, "max_depth": 2}
        assert client.get(architect).json()["delegation"] == defaults
        registration = {"id": architect_id, "description": "  Independently analyze a task  "}
        update = client.patch(
            architect.replace("/v1/", "/v2/", 1),
            json={"delegation": {"executors": [registration], "max_depth": 4}},
            headers=headers,
        )
        assert update.status_code == 200, update.text
        settings = {
            **defaults,
            "executors": [{**registration, "description": registration["description"].strip()}],
            "max_depth": 4,
        }
        assert update.json()["delegation"] == settings
        for invalid in (
            None,
            {"max_depth": -1},
            {"max_active": True},
            {"max_active": None},
            {"executors": [registration, {**registration, "description": "Another description"}]},
            {"executors": [{"id": "missing", "description": "Unknown agent"}]},
        ):
            bad = client.patch(
                architect.replace("/v1/", "/v2/", 1), json={"delegation": invalid}, headers=headers
            )
            assert bad.status_code == 400, bad.text
            assert client.get(architect).json()["delegation"] == settings

    with TestClient(app(delegation=True)) as client:
        partial = client.patch(
            architect.replace("/v1/", "/v2/", 1),
            json={"delegation": {"max_active": 1}},
            headers=headers,
        )
        assert partial.status_code == 200, partial.text
        assert partial.json()["delegation"] == {**settings, "max_active": 1}


def test_worker_uses_executor_prompt_and_project_context(tmp_path):
    class RecordingBackend(ConformanceBackend):
        worker_requests = []

        async def stream(self, request):
            if any(message.text.startswith("Worker instructions") for message in request.messages):
                self.worker_requests.append(request)
            async for chunk in super().stream(request):
                if isinstance(chunk, ToolCallChunk) and chunk.call.name == "pwd":
                    chunk = ToolCallChunk(ToolCall(chunk.call.id, "pwd", {}))
                yield chunk

    workspace = tmp_path / "workspace"
    (workspace / "project").mkdir(parents=True)
    store = SqliteSessionStore(tmp_path / "sessions.db")
    backend = RecordingBackend()
    application = create_app(
        settings=_settings(),
        backends={"conformance": backend},
        store=store,
        turn_store=store,
        workspace_root=workspace,
        subagent_delegation_enabled=True,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(application) as client:
        info = client.get("/v1/info").json()
        project_response = client.post(
            f"/v1/workspaces/{info['active_workspace_id']}/projects",
            json={"name": "Project", "directory": "project"},
        )
        assert project_response.status_code == 201, project_response.text
        project = project_response.json()
        worker_response = client.post(
            "/v2/agents",
            json={
                "name": "Worker",
                "backend_id": "conformance",
                "system_prompt": "Worker instructions",
            },
        )
        assert worker_response.status_code == 201, worker_response.text
        worker = worker_response.json()
        architect_response = client.post(
            "/v2/agents",
            json={
                "name": "Architect",
                "backend_id": "conformance",
                "delegation": {
                    "executors": [{"id": worker["id"], "description": "Inspect the project"}]
                },
            },
        )
        assert architect_response.status_code == 201, architect_response.text
        architect = architect_response.json()
        response = client.post(
            "/v1/sessions", json={"agent_id": architect["id"], "project_id": project["id"]}
        )
        assert response.status_code == 201, response.text
        parent = response.headers["location"]
        for text in (
            "Private history",
            "/delegation-fixture "
            + json.dumps(
                [
                    {
                        "name": "delegate_task",
                        "arguments": {"executor_id": worker["id"], "task": "/tool pwd ignored"},
                    }
                ]
            ),
        ):
            response = client.post(parent + "/turns", json={"text": text})
            assert response.status_code == 202, response.text
            wait_until(
                client, response.headers["location"], lambda turn: turn["status"] == "finished"
            )

        sessions = client.get("/v1/sessions").json()["items"]
        child = next(session for session in sessions if "assignment" in session)
        assert child["project_id"] == project["id"]
        assert child["agent_id"] == worker["id"]
        child_path = f"/v1/sessions/{child['id']}"
        for endpoint, payload in (
            ("/turns", {"text": "Human input"}),
            ("/branches", {"kind": "text", "text": "Branch"}),
            ("/commands", {"name": "help"}),
            ("/user-input/request/answer", {"answers": []}),
        ):
            denied = client.post(child_path + endpoint, json=payload)
            assert denied.status_code == 409, denied.text
            assert denied.json()["code"] == "delegated_session_read_only"
        messages = wait_until(
            client,
            child_path + "/messages",
            lambda data: any(message["role"] == "tool" for message in data["items"]),
        )["items"]
        assert messages[0]["author"] == {"kind": "agent", "id": architect["id"]}
        assert messages[0]["content"] == [{"type": "text", "text": "/tool pwd ignored"}]
        assert any(
            message["content"] == [{"type": "text", "text": str((workspace / "project").resolve())}]
            for message in messages
            if message["role"] == "tool"
        )
        original = backend.worker_requests[0]
        assert all("Private history" not in message.text for message in original.messages)
        assert "ask_user" not in {tool.name for tool in original.tools}


def test_result_stays_queued_while_parent_awaits_user_input(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    application = create_app(
        settings=_settings(),
        backends={"conformance": ConformanceBackend()},
        store=store,
        turn_store=store,
        subagent_delegation_enabled=True,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(application) as client:
        worker = client.post("/v2/agents", json={"name": "Worker", "backend_id": "conformance"})
        assert worker.status_code == 201, worker.text
        architect = client.post(
            "/v2/agents",
            json={
                "name": "Architect",
                "backend_id": "conformance",
                "delegation": {
                    "executors": [{"id": worker.json()["id"], "description": "Analyze"}]
                },
            },
        )
        assert architect.status_code == 201, architect.text
        parent = client.post("/v1/sessions", json={"agent_id": architect.json()["id"]})
        assert parent.status_code == 201, parent.text
        path = parent.headers["location"]
        finish = "/delegation-fixture " + json.dumps(
            [
                {
                    "name": "finish_assignment",
                    "arguments": {"result": "Analysis ready"},
                }
            ]
        )
        script = "/delegation-fixture " + json.dumps(
            [
                {
                    "name": "delegate_task",
                    "arguments": {"executor_id": worker.json()["id"], "task": finish},
                },
                {"name": "ask_user", "arguments": {"questions": ASK_USER_QUESTIONS}},
            ]
        )
        turn = client.post(path + "/turns", json={"text": script})
        assert turn.status_code == 202, turn.text
        pending = wait_until(client, path + "/user-input", lambda data: data["items"])
        worker_session = wait_until(
            client,
            "/v1/sessions",
            lambda data: any(
                s.get("assignment", {}).get("status") == "completed" for s in data["items"]
            ),
        )
        child = next(s for s in worker_session["items"] if "assignment" in s)
        assert not any("delegation" in m for m in client.get(path + "/messages").json()["items"])
        dismiss = client.post(path + "/user-input/" + pending["items"][0]["id"] + "/dismiss")
        assert dismiss.status_code == 202, dismiss.text
        messages = wait_until(
            client, path + "/messages", lambda data: any("delegation" in m for m in data["items"])
        )["items"]
        delivery = next(m for m in messages if "delegation" in m)
        assert delivery["delegation"] == child["assignment"]
        assert delivery["author"] == {"kind": "agent", "id": worker.json()["id"]}
