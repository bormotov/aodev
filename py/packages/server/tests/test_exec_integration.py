"""Deterministic HTTP integration tests for the workspace execution tools.

Runs the real Python server through Starlette's test client with
``[workspace].exec_enabled = true`` and a temporary workspace containing a
fixture program. A scripted backend issues one tool call on its first
completion, then returns a final reply after receiving the tool result.

Verifies ``tool.called`` and ``tool.returned`` events, persisted transcript
results, and model continuation.
"""

from __future__ import annotations

import json
import shlex
import sys
import time
from contextlib import ExitStack

import pytest
from aodev_core.domain import (
    BackendConfig,
    Capabilities,
    Done,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api.app import create_app
from aodev_server.composition import inventory_tool_registry
from aodev_server.config import LoadedBackends, ServerSettings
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
    """Deterministic backend that issues one tool call, then replies with text.

    On the first stream call it yields a single ``ToolCallChunk`` for ``exec``
    then ``Done``. On subsequent calls it yields a text delta then ``Done``.
    """

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, tool_name: str, command: str, result: str, cwd: str | None = None) -> None:
        self._tool_name = tool_name
        self._command = command
        self._cwd = cwd
        self._result = result
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        if self.calls == 1:
            arguments = {"command": self._command}
            if self._cwd is not None:
                arguments["cwd"] = self._cwd
            yield ToolCallChunk(
                ToolCall(
                    id="exec-call-1",
                    name=self._tool_name,
                    arguments=arguments,
                )
            )
        else:
            yield TextDelta(self._result)
        yield Done()

    async def check(self, load: bool = False):
        from aodev_core.domain import BackendStatus

        return BackendStatus(ok=True, detail="ready")

    async def aclose(self) -> None: ...


class NavigateThenExecBackend(ScriptedBackend):
    """Changes directory, then asks exec to report its implicit startup path."""

    async def stream(self, request):
        self.calls += 1
        if self.calls == 1:
            yield ToolCallChunk(ToolCall(id="cd-call", name="cd", arguments={"path": "sub"}))
        elif self.calls == 2:
            yield ToolCallChunk(ToolCall(id="exec-call", name="exec", arguments={"command": "pwd"}))
        else:
            yield TextDelta("directory checked")
        yield Done()


def _build_app(tmp_path, backend):
    (tmp_path / "fixture.sh").write_text("#!/bin/sh\necho hello-from-fixture\n", encoding="utf-8")
    (tmp_path / "fixture.sh").chmod(0o755)
    store = InMemorySessionStore()
    config = BackendConfig(id="stub", kind="stub")
    backends = {"stub": backend}
    return create_app(
        settings=_settings(),
        backends=backends,
        backend_configs={"stub": config},
        store=store,
        turn_store=store,
        tools=None,
        inventory_tools=inventory_tool_registry(
            LoadedBackends(configs=(config,), backends=backends), tmp_path, exec_enabled=True
        ),
        workspace_root=tmp_path,
        exec_enabled=True,
        memory_obj=StubMemory(),
        config_snapshot=capture_config_snapshot(None),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )


@pytest.fixture
def build_client():
    with ExitStack() as stack:
        yield lambda tmp_path, backend: stack.enter_context(
            TestClient(_build_app(tmp_path, backend))
        )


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


def test_exec_tool_call_round_trip_over_http(tmp_path, build_client) -> None:
    backend = ScriptedBackend(tool_name="exec", command="./fixture.sh", result="the fixture ran")
    client = build_client(tmp_path, backend)

    session_id = _create_session(client)
    resp = client.post(f"/v1/sessions/{session_id}/turns", json={"text": "run the fixture program"})
    assert resp.status_code == 202, resp.text
    turn_id = resp.json()["id"]

    # Wait for the detached turn to reach a terminal state, then read all events.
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
    assert called["tool_call"]["name"] == "exec"
    assert called["tool_call"]["arguments"] == {"command": "./fixture.sh"}
    assert called["tool_call"]["id"] == "exec-call-1"

    returned = next(e for e in events if e["type"] == "tool.returned")
    assert returned["tool_call_id"] == "exec-call-1"
    assert "hello-from-fixture" in returned["tool_result"]

    # Model continuation: the final assistant message contains the tool result.
    assert "the fixture ran" in "".join(
        e.get("text", "") for e in events if e["type"] == "model.delta"
    )

    # Persisted transcript: user, assistant(tool call), tool(result), assistant(reply).
    messages_resp = client.get(f"/v1/sessions/{session_id}/messages")
    assert messages_resp.status_code == 200
    messages = messages_resp.json()["items"]
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert messages[1]["tool_calls"][0]["name"] == "exec"
    assert "hello-from-fixture" in messages[2]["content"][0]["text"]
    assert "the fixture ran" in messages[3]["content"][0]["text"]


def test_exec_uses_turn_directory_after_cd_over_http(tmp_path, build_client) -> None:
    (tmp_path / "sub").mkdir()
    backend = NavigateThenExecBackend(tool_name="exec", command="pwd", result="directory checked")
    client = build_client(tmp_path, backend)

    session_id = _create_session(client)
    response = client.post(
        f"/v1/sessions/{session_id}/turns", json={"text": "navigate and inspect"}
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
    returned = next(event for event in events if event.get("tool_call_id") == "exec-call")
    assert f"{tmp_path}/sub" in returned["tool_result"]


def test_exec_can_use_executable_and_argument_paths_outside_workspace(
    tmp_path, build_client
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    external_file = tmp_path / "outside.txt"
    external_file.write_text("outside workspace content", encoding="utf-8")
    command = shlex.join(
        [
            sys.executable,
            "-c",
            "import pathlib, sys; print(pathlib.Path(sys.argv[1]).read_text())",
            str(external_file),
        ]
    )
    backend = ScriptedBackend(tool_name="exec", command=command, result="external path worked")
    client = build_client(workspace, backend)

    session_id = _create_session(client)
    response = client.post(
        f"/v1/sessions/{session_id}/turns", json={"text": "read the external file"}
    )
    assert response.status_code == 202, response.text
    turn_id = response.json()["id"]
    assert _wait_for_terminal(client, session_id, turn_id) == "finished"

    messages = client.get(f"/v1/sessions/{session_id}/messages").json()["items"]
    assert "outside workspace content" in messages[2]["content"][0]["text"]


def test_shell_tool_call_with_cwd_round_trip_over_http(tmp_path, build_client) -> None:
    subdir = tmp_path / "sub"
    subdir.mkdir()
    (subdir / "notes").write_text("ready", encoding="utf-8")
    backend = ScriptedBackend(
        tool_name="shell",
        command="test -f notes && cat notes | tr a-z A-Z",
        cwd="sub",
        result="shell completed",
    )
    client = build_client(tmp_path, backend)
    inventory = client.get("/v1/inventory")
    assert inventory.status_code == 200
    tools = {tool["name"]: tool for tool in inventory.json()["tools"]}
    assert all(tools[name]["availability"] == "available" for name in ("exec", "shell"))

    session_id = _create_session(client)
    response = client.post(f"/v1/sessions/{session_id}/turns", json={"text": "run a pipeline"})
    assert response.status_code == 202, response.text
    turn_id = response.json()["id"]
    assert _wait_for_terminal(client, session_id, turn_id) == "finished"
    response = client.get(
        f"/v1/sessions/{session_id}/turns/{turn_id}/events",
        headers={"Accept": "text/event-stream"},
    )
    assert response.status_code == 200
    events = _parse_sse_events(response.text)
    called = next(event["tool_call"] for event in events if event["type"] == "tool.called")
    returned = next(event for event in events if event["type"] == "tool.returned")
    assert called["name"] == "shell"
    assert called["arguments"]["cwd"] == "sub"
    assert returned["tool_call_id"] == called["id"]
    assert "exit_code=0" in returned["tool_result"]
    assert "stdout:\nREADY" in returned["tool_result"]
    assert events[-1]["type"] == "turn.finished"
