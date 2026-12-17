"""Deterministic HTTP integration test for the ``edit`` workspace tool.

Runs the real Python server through Starlette's test client with
``[workspace].edit_enabled = true`` and a temporary workspace containing a
fixture file. A scripted backend issues one ``edit`` tool call on its first
completion, then returns a final reply after receiving the tool result.

Verifies the tool inventory, the changed file, ``tool.called`` and
``tool.returned`` events, the persisted tool result with its original call id
and registered author, and model continuation.
"""

from __future__ import annotations

import json
import time

from aodev_core.domain import (
    BackendConfig,
    BackendStatus,
    Capabilities,
    CompletionRequest,
    Done,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api.app import create_app
from aodev_server.composition import build_tools
from aodev_server.config import ServerSettings
from aodev_server.config_snapshot import capture_config_snapshot
from aodev_store import InMemorySessionStore, StubMemory
from starlette.testclient import TestClient


def _settings(**overrides) -> ServerSettings:
    base = dict(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=("testserver",),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=1000,
        max_events_per_turn=100_000,
        max_request_bytes=1_048_576,
        cancel_wait_seconds=5,
        shutdown_grace_seconds=10,
    )
    base.update(overrides)
    return ServerSettings(**base)


class ScriptedBackend:
    """Deterministic backend that issues one edit call, then replies with text.

    On the first stream call it yields a single ``ToolCallChunk`` for ``edit``
    then ``Done``. On subsequent calls it yields a text delta then ``Done``.
    """

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, path: str, old_text: str, new_text: str, result: str) -> None:
        self._path = path
        self._old_text = old_text
        self._new_text = new_text
        self._result = result
        self.requests: list[CompletionRequest] = []

    async def stream(self, request):
        self.requests.append(request)
        if len(self.requests) == 1:
            yield ToolCallChunk(
                ToolCall(
                    id="edit-call-1",
                    name="edit",
                    arguments={
                        "path": self._path,
                        "old_text": self._old_text,
                        "new_text": self._new_text,
                    },
                )
            )
        else:
            yield TextDelta(self._result)
        yield Done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")

    async def aclose(self) -> None: ...


class CreateWriteBackend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        if self.calls == 1:
            yield ToolCallChunk(
                ToolCall(
                    id="create-call-1",
                    name="create",
                    arguments={"path": "new/notes.txt", "text": "start\r\n"},
                )
            )
        elif self.calls == 2:
            yield ToolCallChunk(
                ToolCall(
                    id="write-call-2",
                    name="write",
                    arguments={"path": "new/notes.txt", "text": "世界"},
                )
            )
        else:
            yield TextDelta("created and written")
        yield Done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")

    async def aclose(self) -> None: ...


class MissingWriteBackend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        if self.calls == 1:
            yield ToolCallChunk(
                ToolCall(
                    id="write-missing-call-1",
                    name="write",
                    arguments={"path": "project/proposal.md", "text": "Drafted proposal\n"},
                )
            )
        else:
            yield TextDelta("proposal saved")
        yield Done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")

    async def aclose(self) -> None: ...


def _build_app(tmp_path, backend, *, write_enabled=False):
    (tmp_path / "notes.txt").write_text("alpha beta gamma\n", encoding="utf-8")
    store = InMemorySessionStore()
    app = create_app(
        settings=_settings(),
        backends={"stub": backend},
        backend_configs={"stub": BackendConfig(id="stub", kind="stub")},
        store=store,
        turn_store=store,
        tools=None,
        inventory_tools=build_tools(
            backend, tmp_path, edit_enabled=True, write_enabled=write_enabled
        ),
        workspace_root=tmp_path,
        edit_enabled=True,
        write_enabled=write_enabled,
        memory_obj=StubMemory(),
        config_snapshot=capture_config_snapshot(None),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    return app


def _create_session(client) -> str:
    response = client.post(
        "/v1/sessions",
        json={"system_prompt": "", "backend_id": "stub"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _parse_sse_events(text: str) -> list[dict]:
    events = []
    for line in text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: ") :]))
    return events


def _wait_for_terminal(client, session_id, turn_id, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = client.get(f"/v1/sessions/{session_id}/turns/{turn_id}")
        assert resp.status_code == 200, resp.text
        status = resp.json()["status"]
        if status != "running":
            return status
        time.sleep(0.05)
    raise AssertionError(f"turn {turn_id} did not reach terminal status")


def test_edit_tool_call_round_trip_over_http(tmp_path) -> None:
    backend = ScriptedBackend(
        path="notes.txt",
        old_text="beta",
        new_text="delta",
        result="the file was edited",
    )
    app = _build_app(tmp_path, backend)

    # One client keeps one event loop, so the detached turn survives the
    # request that started it.
    with TestClient(app) as client:
        # The inventory reports the registered editing tool.
        inventory = client.get("/v1/inventory")
        assert inventory.status_code == 200, inventory.text
        tools = {tool["name"]: tool for tool in inventory.json()["tools"]}
        assert tools["edit"]["availability"] == "available"
        assert "exec" not in tools

        session_id = _create_session(client)
        resp = client.post(f"/v1/sessions/{session_id}/turns", json={"text": "edit the notes"})
        assert resp.status_code == 202, resp.text
        turn_id = resp.json()["id"]

        final_status = _wait_for_terminal(client, session_id, turn_id)
        assert final_status == "finished", final_status

        with client.stream(
            "GET",
            f"/v1/sessions/{session_id}/turns/{turn_id}/events",
            headers={"Accept": "text/event-stream"},
        ) as response:
            assert response.status_code == 200
            assert "text/event-stream" in response.headers["content-type"]
            events = _parse_sse_events("\n".join(response.iter_lines()))

        kinds = [e["type"] for e in events]
        assert "tool.called" in kinds, kinds
        assert "tool.returned" in kinds, kinds
        assert kinds.index("tool.called") < kinds.index("tool.returned"), kinds
        assert kinds[-1] == "turn.finished", kinds

        called = next(e for e in events if e["type"] == "tool.called")
        assert called["tool_call"]["name"] == "edit"
        assert called["tool_call"]["id"] == "edit-call-1"
        assert called["tool_call"]["arguments"] == {
            "path": "notes.txt",
            "old_text": "beta",
            "new_text": "delta",
        }

        returned = next(e for e in events if e["type"] == "tool.returned")
        assert returned["tool_call_id"] == "edit-call-1"
        assert "notes.txt" in returned["tool_result"]

        # The edited file holds the replacement.
        assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "alpha delta gamma\n"

        # Model continuation: the final assistant message contains the tool result.
        assert "the file was edited" in "".join(
            e.get("text", "") for e in events if e["type"] == "model.delta"
        )

        # Persisted transcript: user, assistant(tool call), tool(result), assistant(reply).
        messages_resp = client.get(f"/v1/sessions/{session_id}/messages")
        assert messages_resp.status_code == 200
        messages = messages_resp.json()["items"]
        roles = [m["role"] for m in messages]
        assert roles == ["user", "assistant", "tool", "assistant"]
        assert messages[1]["tool_calls"][0]["name"] == "edit"
        assert messages[1]["tool_calls"][0]["id"] == "edit-call-1"
        assert "notes.txt" in messages[2]["content"][0]["text"]
        assert "the file was edited" in messages[3]["content"][0]["text"]

        # The persisted tool result keeps the original call id and names its producer.
        assert messages[2]["tool_call_id"] == "edit-call-1"
        assert messages[2]["author"]["kind"] == "tool"
        assert messages[2]["author"]["id"]
        # The event and the stored message agree on the author.
        assert returned["message"]["author"] == messages[2]["author"]


def test_failed_edit_reaches_live_chat_history_and_the_next_model_request(tmp_path) -> None:
    backend = ScriptedBackend("notes.txt", "absent text", "replacement text", "ready to retry")
    app = _build_app(tmp_path, backend)
    explanation = "[tool error] text to replace was not found"

    with TestClient(app) as client:
        session_id = _create_session(client)
        session_url = f"/v1/sessions/{session_id}"
        response = client.post(f"{session_url}/turns", json={"text": "edit the notes"})
        assert response.status_code == 202, response.text
        turn_id = response.json()["id"]

        with client.stream("GET", f"{session_url}/turns/{turn_id}/events") as stream:
            assert stream.status_code == 200
            events = _parse_sse_events("\n".join(stream.iter_lines()))
        returned = next(event for event in events if event["type"] == "tool.returned")
        assert returned["tool_call_id"] == "edit-call-1"
        assert returned["tool_result"] == explanation
        assert not any(event["type"] == "turn.failed" for event in events)
        assert events[-1]["type"] == "turn.finished"
        assert len(backend.requests) == 2

        history = client.get(f"{session_url}/messages")
        assert history.status_code == 200
        items = history.json()["items"]
        stored = items[-2]
        assert stored == returned["message"]
        assert stored["content"] == [{"type": "text", "text": explanation}]
        assert items[-1]["content"][0]["text"] == "ready to retry"

        retry = client.post(f"{session_url}/turns", json={"text": "try again"})
        assert retry.status_code == 202, retry.text
        assert _wait_for_terminal(client, session_id, retry.json()["id"]) == "finished"
        replies = [message for message in backend.requests[-1].messages if message.role == "tool"]
        assert [(message.tool_call_id, message.text) for message in replies] == [
            ("edit-call-1", explanation)
        ]
        assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "alpha beta gamma\n"


def test_write_missing_project_file_round_trip_over_http(tmp_path) -> None:
    (tmp_path / "project").mkdir()
    backend = MissingWriteBackend()
    app = _build_app(tmp_path, backend, write_enabled=True)

    with TestClient(app) as client:
        inventory = client.get("/v1/inventory")
        assert inventory.status_code == 200, inventory.text
        tools = {tool["name"]: tool for tool in inventory.json()["tools"]}
        assert tools["write"]["availability"] == "available"

        session_id = _create_session(client)
        response = client.post(
            f"/v1/sessions/{session_id}/turns", json={"text": "write the proposal"}
        )
        assert response.status_code == 202, response.text
        turn_id = response.json()["id"]
        assert _wait_for_terminal(client, session_id, turn_id) == "finished"

        with client.stream(
            "GET",
            f"/v1/sessions/{session_id}/turns/{turn_id}/events",
            headers={"Accept": "text/event-stream"},
        ) as response:
            events = _parse_sse_events("\n".join(response.iter_lines()))
        returned = next(event for event in events if event["type"] == "tool.returned")
        assert returned["tool_call_id"] == "write-missing-call-1"
        assert (tmp_path / "project/proposal.md").read_text() == "Drafted proposal\n"
        assert events[-1]["type"] == "turn.finished"
        assert "proposal saved" in "".join(
            event.get("text", "") for event in events if event["type"] == "model.delta"
        )


def test_create_and_write_round_trip_over_http(tmp_path) -> None:
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    (workspace_root / "new").mkdir()
    backend = CreateWriteBackend()
    store = InMemorySessionStore()
    app = create_app(
        settings=_settings(),
        backends={"stub": backend},
        backend_configs={"stub": BackendConfig(id="stub", kind="stub")},
        store=store,
        turn_store=store,
        tools=None,
        inventory_tools=build_tools(backend, workspace_root, write_enabled=True),
        workspace_root=workspace_root,
        write_enabled=True,
        memory_obj=StubMemory(),
        config_snapshot=capture_config_snapshot(None),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app) as client:
        inventory = client.get("/v1/inventory")
        assert inventory.status_code == 200
        tools = {tool["name"]: tool for tool in inventory.json()["tools"]}
        assert tools["create"]["availability"] == "available"
        assert tools["write"]["availability"] == "available"
        assert "edit" not in tools and "exec" not in tools

        session_id = _create_session(client)
        response = client.post(f"/v1/sessions/{session_id}/turns", json={"text": "make a note"})
        assert response.status_code == 202, response.text
        turn_id = response.json()["id"]
        assert _wait_for_terminal(client, session_id, turn_id) == "finished"
        with client.stream(
            "GET",
            f"/v1/sessions/{session_id}/turns/{turn_id}/events",
            headers={"Accept": "text/event-stream"},
        ) as response:
            events = _parse_sse_events("\n".join(response.iter_lines()))

        calls = [event["tool_call"] for event in events if event["type"] == "tool.called"]
        returns = [event for event in events if event["type"] == "tool.returned"]
        assert [(call["name"], call["id"]) for call in calls] == [
            ("create", "create-call-1"),
            ("write", "write-call-2"),
        ]
        assert [event["tool_call_id"] for event in returns] == ["create-call-1", "write-call-2"]
        assert (workspace_root / "new/notes.txt").read_bytes() == b"start\r\n" + "世界".encode()
        assert any("created and written" in event.get("text", "") for event in events)

        messages = client.get(f"/v1/sessions/{session_id}/messages").json()["items"]
        tool_messages = [message for message in messages if message["role"] == "tool"]
        assert [message["tool_call_id"] for message in tool_messages] == [
            "create-call-1",
            "write-call-2",
        ]
        assert all(message["author"]["kind"] == "tool" for message in tool_messages)
        event_authors = [event["message"]["author"] for event in returns]
        assert event_authors == [message["author"] for message in tool_messages]
