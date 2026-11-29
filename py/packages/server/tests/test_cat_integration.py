"""Deterministic CLI and HTTP round trips for the ``cat`` workspace tool.

Each test scripts one ``cat`` call, then a final text reply. The CLI case runs
the wiring graph directly; the HTTP case runs the real server through
Starlette's test client. Both verify the model is offered ``cat``, the result
carries the file's whole text and the original call id, and the HTTP inventory
and tool events name ``cat``.
"""

from __future__ import annotations

import asyncio
import json
import time

from aodev_core.domain import (
    Agent,
    BackendConfig,
    BackendStatus,
    Capabilities,
    Done,
    Project,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.events import ToolReturned
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api.app import create_app
from aodev_server.composition import build_tools
from aodev_server.config import LoadedBackends, ServerSettings
from aodev_server.config_snapshot import capture_config_snapshot
from aodev_server.projects import register_project
from aodev_server.skill_discovery import resolve_skill_context
from aodev_server.wiring import build_graph
from aodev_store import InMemorySessionStore, StubMemory
from starlette.testclient import TestClient

FILE_TEXT = "".join(f"line {number}\n" for number in range(1, 251))


class CatScriptedBackend:
    """Issues one ``cat`` call, then replies with text after the tool result."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.calls = 0
        self.tool_names: list[str] = []
        self.tool_result: str | None = None
        self.tool_call_id: str | None = None

    async def stream(self, request):
        self.calls += 1
        if self.calls == 1:
            self.tool_names = [tool.name for tool in request.tools]
            yield ToolCallChunk(
                ToolCall(id="cat-call-1", name="cat", arguments={"path": "notes.txt"})
            )
        else:
            last = request.messages[-1]
            self.tool_result = last.text
            self.tool_call_id = last.tool_call_id
            yield TextDelta("read the notes")
        yield Done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")

    async def aclose(self) -> None: ...


async def test_cat_tool_call_round_trip_through_a_cli_turn(tmp_path) -> None:
    (tmp_path / "notes.txt").write_text(FILE_TEXT, encoding="utf-8")
    backend = CatScriptedBackend()
    loaded = LoadedBackends(
        configs=(BackendConfig(id="scripted", kind="stub"),),
        backends={"scripted": backend},
    )
    store = InMemorySessionStore()
    graph = await build_graph(
        loaded, store, "scripted", workspace_root=tmp_path, memory=StubMemory()
    )

    events = [
        event
        async for event in graph.loop.run(graph.agent, graph.session_id, user_input="cat the notes")
    ]

    assert "cat" in backend.tool_names
    assert backend.tool_call_id == "cat-call-1"
    assert backend.tool_result == FILE_TEXT
    returned = next(event for event in events if isinstance(event, ToolReturned))
    assert returned.result.tool_call_id == "cat-call-1"
    assert returned.result.content == FILE_TEXT


def test_http_turns_use_project_directory_and_reset_navigation(tmp_path) -> None:
    class ProjectBackend(CatScriptedBackend):
        def __init__(self):
            super().__init__()
            self.tool_results: list[tuple[str, str]] = []
            self.turn_count = 0
            self.request_calls = 0

        async def stream(self, request):
            self.request_calls += 1
            last = request.messages[-1]
            tool_call_id = getattr(last, "tool_call_id", None)
            if tool_call_id is not None:
                self.tool_results.append((tool_call_id, last.text))
                if tool_call_id == "cd-project":
                    yield ToolCallChunk(ToolCall(id="pwd-project", name="pwd", arguments={}))
                elif tool_call_id == "pwd-project":
                    yield ToolCallChunk(
                        ToolCall(
                            id="write-project",
                            name="write",
                            arguments={
                                "path": "notes.txt",
                                "text": "project-relative write",
                                "mode": "overwrite",
                            },
                        )
                    )
                elif tool_call_id == "write-project":
                    yield ToolCallChunk(
                        ToolCall(id="read-project", name="read", arguments={"path": "notes.txt"})
                    )
                else:
                    yield TextDelta("done")
            else:
                self.turn_count += 1
                if self.turn_count == 1:
                    yield ToolCallChunk(
                        ToolCall(id="cd-project", name="cd", arguments={"path": "nested"})
                    )
                else:
                    yield ToolCallChunk(ToolCall(id="pwd-call", name="pwd", arguments={}))
            yield Done()

    workspace = tmp_path / "workspace"
    project_dir = workspace / "project"
    nested = project_dir / "nested"
    nested.mkdir(parents=True)
    (nested / "notes.txt").write_text("before", encoding="utf-8")
    workspace_id = resolve_skill_context(workspace).workspace_id
    assert workspace_id is not None
    store = InMemorySessionStore()
    backend = ProjectBackend()

    async def seed():
        project = await register_project(
            store,
            Project("project", workspace_id, "Project", str(project_dir)),
            {workspace_id: workspace.resolve()},
        )
        agent = Agent("agent", "Agent", workspace_id=workspace_id)
        await store.create_agent(agent)
        return project

    project = asyncio.run(seed())
    app = create_app(
        settings=_settings(),
        backends={"stub": backend},
        backend_configs={"stub": BackendConfig(id="stub", kind="stub")},
        store=store,
        turn_store=store,
        tools=None,
        inventory_tools=build_tools(backend, workspace, write_enabled=True),
        workspace_root=workspace,
        write_enabled=True,
        memory_obj=StubMemory(),
        config_snapshot=capture_config_snapshot(None),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    project_turn_ids: list[str] = []
    with TestClient(app) as client:
        inventory = client.get("/v1/inventory").json()
        assert "pwd" in {tool["name"] for tool in inventory["tools"]}
        session_response = client.post(
            "/v1/sessions", json={"agent_id": "agent", "project_id": project.id}
        )
        assert session_response.status_code == 201, session_response.text
        session_id = session_response.json()["id"]
        for prompt in ("navigate", "fresh turn"):
            response = client.post(f"/v1/sessions/{session_id}/turns", json={"text": prompt})
            assert response.status_code == 202, response.text
            turn_id = response.json()["id"]
            project_turn_ids.append(turn_id)
            assert _wait_for_terminal(client, session_id, turn_id) == "finished"
        root_response = client.post("/v1/sessions", json={"agent_id": "agent"})
        assert root_response.status_code == 201, root_response.text
        root_session_id = root_response.json()["id"]
        response = client.post(
            f"/v1/sessions/{root_session_id}/turns", json={"text": "root fallback"}
        )
        assert response.status_code == 202, response.text
        assert _wait_for_terminal(client, root_session_id, response.json()["id"]) == "finished"
        pwd_events = client.get(f"/v1/sessions/{session_id}/turns/{project_turn_ids[0]}/events")
        returned_events = _parse_sse_events(pwd_events.text)
        assert any(
            event["type"] == "tool.returned"
            and event.get("tool_call_id") == "pwd-project"
            and event["tool_result"] == str(nested)
            for event in returned_events
        )

    assert backend.tool_results[0] == ("cd-project", "project/nested")
    assert backend.tool_results[1] == ("pwd-project", str(nested))
    assert backend.tool_results[2] == ("write-project", "wrote project/nested/notes.txt")
    assert backend.tool_results[3] == ("read-project", "project-relative write")
    assert backend.tool_results[4] == ("pwd-call", str(project_dir))
    assert backend.tool_results[5] == ("pwd-call", str(workspace))
    assert (nested / "notes.txt").read_text(encoding="utf-8") == "project-relative write"


def _settings() -> ServerSettings:
    return ServerSettings(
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


def _build_app(tmp_path, backend):
    (tmp_path / "notes.txt").write_text(FILE_TEXT, encoding="utf-8")
    store = InMemorySessionStore()
    return create_app(
        settings=_settings(),
        backends={"stub": backend},
        backend_configs={"stub": BackendConfig(id="stub", kind="stub")},
        store=store,
        turn_store=store,
        tools=None,
        inventory_tools=build_tools(backend, tmp_path),
        workspace_root=tmp_path,
        memory_obj=StubMemory(),
        config_snapshot=capture_config_snapshot(None),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )


def _parse_sse_events(text: str) -> list[dict]:
    return [
        json.loads(line[len("data: ") :]) for line in text.splitlines() if line.startswith("data: ")
    ]


def _wait_for_terminal(client, session_id, turn_id, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/v1/sessions/{session_id}/turns/{turn_id}")
        assert response.status_code == 200, response.text
        status = response.json()["status"]
        if status != "running":
            return status
        time.sleep(0.05)
    raise AssertionError(f"turn {turn_id} did not reach terminal status")


def test_cat_tool_call_round_trip_over_http(tmp_path) -> None:
    backend = CatScriptedBackend()
    app = _build_app(tmp_path, backend)

    with TestClient(app) as client:
        inventory = client.get("/v1/inventory")
        assert inventory.status_code == 200, inventory.text
        tools = {tool["name"]: tool for tool in inventory.json()["tools"]}
        assert tools["cat"]["availability"] == "available"

        response = client.post(
            "/v1/sessions",
            json={"system_prompt": "", "backend_id": "stub"},
        )
        assert response.status_code == 201, response.text
        session_id = response.json()["id"]
        response = client.post(f"/v1/sessions/{session_id}/turns", json={"text": "cat the notes"})
        assert response.status_code == 202, response.text
        turn_id = response.json()["id"]
        assert _wait_for_terminal(client, session_id, turn_id) == "finished"

        with client.stream(
            "GET",
            f"/v1/sessions/{session_id}/turns/{turn_id}/events",
            headers={"Accept": "text/event-stream"},
        ) as stream:
            assert stream.status_code == 200
            events = _parse_sse_events("\n".join(stream.iter_lines()))

        called = next(event for event in events if event["type"] == "tool.called")
        assert called["tool_call"]["name"] == "cat"
        assert called["tool_call"]["id"] == "cat-call-1"
        returned = next(event for event in events if event["type"] == "tool.returned")
        assert returned["tool_call_id"] == "cat-call-1"
        assert returned["tool_result"] == FILE_TEXT
        assert "cat" in backend.tool_names

        messages = client.get(f"/v1/sessions/{session_id}/messages").json()["items"]
        tool_messages = [message for message in messages if message["role"] == "tool"]
        assert len(tool_messages) == 1
        assert tool_messages[0]["tool_call_id"] == "cat-call-1"
        assert tool_messages[0]["content"][0]["text"] == FILE_TEXT
        assert tool_messages[0]["author"]["kind"] == "tool"
