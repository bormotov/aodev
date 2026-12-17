"""Recovery of an answered branch before its first execution."""

import time

import pytest
from aodev_core.domain import ToolCall, ToolCallChunk
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api.app import create_app
from aodev_server.conformance_backend import ConformanceBackend, PermissiveToolRegistry
from aodev_server.runtime.turn_runner import TurnRunner
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _settings


def wait_until(client, path, predicate):
    for _ in range(100):
        response = client.get(path)
        assert response.status_code == 200, response.text
        data = response.json()
        if predicate(data):
            return data
        time.sleep(0.01)
    raise AssertionError(f"{path} did not reach the expected state")


class DirectoryBatchBackend(ConformanceBackend):
    async def stream(self, request):
        async for chunk in super().stream(request):
            if isinstance(chunk, ToolCallChunk):
                if chunk.call.id == "ask-batch-before":
                    chunk = ToolCallChunk(ToolCall(chunk.call.id, "cd", {"path": "subdir"}))
                elif chunk.call.id == "ask-batch-after":
                    chunk = ToolCallChunk(ToolCall(chunk.call.id, "pwd", {}))
            yield chunk


@pytest.mark.parametrize("workspace,max_steps", [(False, 5), (False, 4), (True, 5)])
def test_answered_branch_recovers_saved_batch_and_budget(
    tmp_path, monkeypatch, workspace, max_steps
):
    path = tmp_path / "sessions.db"
    root = tmp_path / "workspace"
    working_directory = root / "subdir"
    working_directory.mkdir(parents=True)

    def app():
        store = SqliteSessionStore(path)
        return create_app(
            settings=_settings(),
            backends={
                "conformance": DirectoryBatchBackend() if workspace else ConformanceBackend()
            },
            store=store,
            turn_store=store,
            tools=None if workspace else PermissiveToolRegistry(),
            workspace_root=root if workspace else None,
            clock=SystemClock(),
            ids=Uuid4IdGenerator(),
        )

    async def defer_activation(self, turn):
        pass

    with monkeypatch.context() as crash:
        crash.setattr(TurnRunner, "activate_branch", defer_activation)
        with TestClient(app()) as client:
            response = client.post(
                "/v1/sessions", json={"backend_id": "conformance", "max_steps": max_steps}
            )
            assert response.status_code == 201, response.text
            source = f"/v1/sessions/{response.json()['id']}"
            agent = f"/v1/agents/{response.json()['agent_id']}"
            response = client.post(source + "/turns", json={"text": "/ask-user-batch"})
            assert response.status_code == 202, response.text
            original_turn = response.json()["id"]
            request = wait_until(client, source + "/user-input", lambda r: r["items"])["items"][0]
            response = client.post(
                source + "/branches",
                json={
                    "kind": "answer",
                    "operation_id": "branch-1",
                    "expected_boundary": client.get(source).json()["branch_boundary"],
                    "turn_id": original_turn,
                    "request_id": request["id"],
                    "answer": {
                        "answers": [
                            {"question_id": q["id"], "text": "branch answer"}
                            for q in request["questions"]
                        ]
                    },
                },
            )
            assert response.status_code == 202, response.text
            receipt = response.json()
            branch = f"/v1/sessions/{receipt['session']['id']}"
            branch_turn = receipt["turn"]["id"]
            edit = client.patch(
                agent.replace("/v1/", "/v2/", 1),
                json={"max_steps": 1},
                headers={"Content-Type": "application/merge-patch+json"},
            )
            assert edit.status_code == 200, edit.text

    with TestClient(app()) as client:
        terminal = wait_until(
            client, f"{branch}/turns/{branch_turn}", lambda r: r["status"] != "running"
        )
        if max_steps == 5:
            assert terminal["status"] == "finished", terminal
        else:
            assert terminal["status"] == "failed", terminal
            assert terminal["reason"] == "max_steps_exceeded", terminal
        assert client.get(source + "/user-input").json()["items"] == [request]
        for location, expected_calls in (
            (source, ["ask-batch-before"]),
            (branch, ["ask-batch-before", "conformance-ask-1", "ask-batch-after"]),
        ):
            items = client.get(location + "/messages").json()["items"]
            assert [m["tool_call_id"] for m in items if m["role"] == "tool"] == expected_calls
        if workspace:
            pwd = next(m for m in items if m.get("tool_call_id") == "ask-batch-after")
            assert pwd["content"] == [{"type": "text", "text": str(working_directory.resolve())}]


def test_text_branch_recovers_after_commit(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"

    def app():
        store = SqliteSessionStore(path)
        return create_app(
            settings=_settings(),
            backends={"conformance": ConformanceBackend()},
            store=store,
            turn_store=store,
            clock=SystemClock(),
            ids=Uuid4IdGenerator(),
        )

    async def defer_activation(self, turn):
        pass

    with monkeypatch.context() as crash:
        crash.setattr(TurnRunner, "activate_branch", defer_activation)
        with TestClient(app()) as client:
            response = client.post("/v1/sessions", json={"backend_id": "conformance"})
            assert response.status_code == 201, response.text
            source = f"/v1/sessions/{response.json()['id']}"
            payload = {
                "kind": "text",
                "operation_id": "durable-text",
                "expected_boundary": client.get(source).json()["branch_boundary"],
                "text": "one accepted input",
            }
            response = client.post(source + "/branches", json=payload)
            assert response.status_code == 202, response.text
            branch = f"/v1/sessions/{response.json()['session']['id']}"
            turn_id = response.json()["turn"]["id"]

    with TestClient(app()) as client:
        final = wait_until(client, f"{branch}/turns/{turn_id}", lambda r: r["status"] != "running")
        assert final["status"] == "finished", final
        retry = client.post(source + "/branches", json=payload)
        assert retry.status_code == 202, retry.text
        assert retry.json()["turn"]["id"] == turn_id
        messages = client.get(branch + "/messages").json()["items"]
        assert [m["role"] for m in messages] == ["user", "assistant"]
        assert client.get(source + "/messages").json()["items"] == []
