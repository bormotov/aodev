"""Project board tools through ordinary HTTP turns."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from aodev_core.domain import Capabilities, ToolCall, ToolMessage, ToolMode
from aodev_core.inference import Done, TextDelta, ToolCallChunk
from aodev_inference.apple_fm.sdk import is_supported_tool_schema
from aodev_server.kanban_tools import ADD, BOARD_GUIDES, FINISH, INSPECT, TAKE, project_board_tools
from aodev_server.managed_config import resolve_configuration
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app

BOARD_TOOLS = {INSPECT, ADD, TAKE, FINISH}
MERGE = {"content-type": "application/merge-patch+json"}


def built_in_roots(tmp_path: Path) -> tuple[Path, ...]:
    configuration = resolve_configuration(cwd=tmp_path, environ={})
    return tuple(map(Path, configuration.get("disk_skills", "built_in_roots")))


def new_project(client: TestClient, name: str, *, enabled: bool = True) -> str:
    info = client.get("/v1/info").json()
    collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
    response = client.post(collection, json={"name": name})
    assert response.status_code == 201, response.text
    path = response.headers["location"]
    if enabled:
        response = client.patch(path, headers=MERGE, json={"board_enabled": True})
        assert response.status_code == 200, response.text
    return path


def create_card(client: TestClient, project: str, title: str) -> dict:
    response = client.post(
        f"{project}/board/cards", json={"creation_id": "fixture", "title": title}
    )
    assert response.status_code == 201, response.text
    return response.json()


def run_turn(client: TestClient, project: str | None, *, expected_error: str | None = None) -> str:
    data = {"backend_id": "stub"}
    if project:
        data["project_id"] = project.rsplit("/", 1)[-1]
    response = client.post("/v1/sessions", json=data)
    assert response.status_code == 201, response.text
    session = response.json()
    turn_path = f"/v1/sessions/{session['id']}/turns"
    started = client.post(turn_path, json={"text": "Check the board"})
    assert started.status_code == 202, started.text
    events = client.get(f"{turn_path}/{started.json()['id']}/events")
    assert "event: turn.finished" in events.text, events.text
    assert "event: turn.failed" not in events.text, events.text
    if expected_error:
        assert expected_error in events.text, events.text
    return session["agent_id"]


def test_project_board_tools_use_session_scope_and_original_taker(tmp_path: Path) -> None:
    class BoardBackend(FakeBackend):
        async def stream(self, request):
            self.calls += 1
            results = {
                message.tool_call_id: message.text
                for message in request.messages
                if isinstance(message, ToolMessage)
            }
            if self.calls == 1:
                assert BOARD_TOOLS <= {tool.name for tool in request.tools}
                assert all(
                    is_supported_tool_schema(tool.parameters)
                    for tool in request.tools
                    if tool.name in BOARD_TOOLS
                )
                for call in (
                    ToolCall("inspect", INSPECT, {}),
                    ToolCall("add", ADD, {"creation_id": "agent-create", "title": "Agent card"}),
                    ToolCall("finish", FINISH, {"card_id": self.taken_id}),
                ):
                    yield ToolCallChunk(call)
            elif self.calls == 2:
                inspected = json.loads(results["inspect"])
                assert inspected["project_id"] == self.project_id
                assert [card["id"] for card in inspected["cards"]] == [self.taken_id]
                assert json.loads(results["finish"])["taker"] == self.human
                self.added = json.loads(results["add"])
                yield ToolCallChunk(ToolCall("take", TAKE, {"card_id": self.added["id"]}))
            elif self.calls == 3:
                self.taken = json.loads(results["take"])
                yield TextDelta("Board updated")
            elif self.calls == 4:
                yield ToolCallChunk(ToolCall("foreign", TAKE, {"card_id": self.foreign_id}))
            else:
                assert "Card not found on the session's project board." in results["foreign"]
                yield TextDelta("Done")
            yield Done()

    backend = BoardBackend()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(store=store, backends={"stub": backend}, workspace_root=tmp_path)
    ) as client:
        project = new_project(client, "Project")
        sibling = new_project(client, "Sibling")
        backend.project_id = project.rsplit("/", 1)[-1]
        backend.foreign_id = create_card(client, sibling, "Sibling card")["id"]
        backend.taken_id = create_card(client, project, "Human card")["id"]
        taken = client.post(f"{project}/board/cards/{backend.taken_id}/take")
        assert taken.status_code == 200, taken.text
        backend.human = taken.json()["taker"]
        agent_id = run_turn(client, project)
        assert backend.calls == 3
        assert backend.taken["taker"] == {"kind": "agent", "id": agent_id}
        finished = client.post(f"{project}/board/cards/{backend.taken['id']}/finish")
        assert finished.status_code == 200, finished.text
        assert finished.json()["taker"] == backend.taken["taker"]
        run_turn(client, project, expected_error="Card not found on the session's project board.")
        assert backend.calls == 5
        sibling_card = client.get(f"{sibling}/board/cards/{backend.foreign_id}").json()
        assert sibling_card["taker"] is None


def test_project_board_agent_tools_do_not_start_runs(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    tools = project_board_tools(store, "workspace", "project", None)
    names = {tool.spec.name for tool in tools}
    assert names == BOARD_TOOLS
    assert "project_board_run" not in names
    assert "project_board_start_run" not in names


def test_project_board_tools_follow_session_membership(tmp_path: Path) -> None:
    class ScopeBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__()
            self.offered: list[set[str]] = []

        async def stream(self, request):
            self.offered.append({tool.name for tool in request.tools} & BOARD_TOOLS)
            yield TextDelta("Done")
            yield Done()

    store = SqliteSessionStore(tmp_path / "sessions.db")
    backend = ScopeBackend()
    with TestClient(
        _build_app(store=store, backends={"stub": backend}, workspace_root=tmp_path)
    ) as client:
        first = new_project(client, "First")
        second = new_project(client, "Second")
        created = client.post(
            "/v1/sessions",
            json={"backend_id": "stub", "project_id": first.rsplit("/", 1)[-1]},
        )
        assert created.status_code == 201, created.text
        session_id = created.json()["id"]

        def run_turn() -> None:
            started = client.post(f"/v1/sessions/{session_id}/turns", json={"text": "Check"})
            assert started.status_code == 202, started.text
            events = client.get(f"/v1/sessions/{session_id}/turns/{started.json()['id']}/events")
            assert "event: turn.finished" in events.text

        run_turn()
        assert backend.offered[-1] == BOARD_TOOLS
        moved = client.patch(
            f"/v1/sessions/{session_id}",
            headers=MERGE,
            json={"project_id": second.rsplit("/", 1)[-1]},
        )
        assert moved.status_code == 200, moved.text
        run_turn()
        assert backend.offered[-1] == BOARD_TOOLS
        detached = client.patch(
            f"/v1/sessions/{session_id}", headers=MERGE, json={"project_id": None}
        )
        assert detached.status_code == 200 and detached.json()["project_id"] is None
        run_turn()
        assert backend.offered[-1] == set()


@pytest.mark.parametrize("scenario", ["projectless", "tool-disabled", "board-disabled", "raced"])
def test_project_board_tool_eligibility_and_live_disable(tmp_path: Path, scenario: str) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")

    class BoardBackend(FakeBackend):
        capabilities = Capabilities(
            tool_mode=ToolMode.none if scenario == "tool-disabled" else ToolMode.client,
            stateful=False,
            reports_usage=False,
        )

        async def stream(self, request):
            self.calls += 1
            offered = {tool.name for tool in request.tools} & BOARD_TOOLS
            if scenario == "raced":
                if self.calls == 1:
                    assert offered == BOARD_TOOLS
                    await store.set_board_enabled(self.workspace_id, self.project_id, False)
                    yield ToolCallChunk(
                        ToolCall("blocked", ADD, {"creation_id": "blocked", "title": "Blocked"})
                    )
                else:
                    assert request.messages[-1].text == (
                        "[tool error] The session's project board is unavailable."
                    )
                    yield TextDelta("Done")
            else:
                assert not offered
                assert all(
                    name not in message.text
                    for name in BOARD_GUIDES
                    for message in request.messages
                    if message.role == "system"
                )
                yield TextDelta("Done")
            yield Done()

    backend = BoardBackend()
    with TestClient(
        _build_app(
            store=store,
            backends={"stub": backend},
            workspace_root=tmp_path,
            built_in_skill_roots=built_in_roots(tmp_path),
        )
    ) as client:
        project = new_project(client, "Project", enabled=scenario != "board-disabled")
        backend.workspace_id = client.get("/v1/info").json()["active_workspace_id"]
        backend.project_id = project.rsplit("/", 1)[-1]
        run_turn(
            client,
            None if scenario == "projectless" else project,
            expected_error="The session's project board is unavailable."
            if scenario == "raced"
            else None,
        )
        assert backend.calls == (2 if scenario == "raced" else 1)
        if scenario == "raced":
            response = client.patch(project, headers=MERGE, json={"board_enabled": True})
            assert response.status_code == 200, response.text
            assert client.get(f"{project}/board").json()["cards"] == []


def test_shipped_guides_load_on_demand_and_use_live_board_workflow(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")

    class GuideBackend(FakeBackend):
        async def stream(self, request):
            self.calls += 1
            results = {
                message.tool_call_id: message.text
                for message in request.messages
                if isinstance(message, ToolMessage)
            }
            if self.calls == 1:
                assert BOARD_TOOLS | {"load_skill"} <= {tool.name for tool in request.tools}
                marker = (
                    "Available skills (call load_skill with a skill_id to read its instructions):\n"
                )
                summary = next(
                    message.text.split(marker, 1)[1]
                    for message in request.messages
                    if message.role == "system" and marker in message.text
                )
                guides = {entry["name"]: entry for entry in json.loads(summary)}
                assert BOARD_GUIDES.keys() <= guides.keys()
                for name in BOARD_GUIDES:
                    guide = guides[name]
                    assert guide["origin"] == "built-in"
                    yield ToolCallChunk(
                        ToolCall(name, "load_skill", {"skill_id": guide["skill_id"]})
                    )
            elif self.calls == 2:
                assert set(results) == BOARD_GUIDES.keys()
                for name, tool in BOARD_GUIDES.items():
                    assert f"`{tool}`" in results[name]
                await store.rename_board_column(
                    self.workspace_id, self.project_id, self.doing_id, "Building"
                )
                yield ToolCallChunk(ToolCall("inspect", INSPECT, {}))
            elif self.calls == 3:
                board = json.loads(results["inspect"])
                columns = {column["id"]: column for column in board["columns"]}
                take = next(edge for edge in board["transitions"] if edge["action"] == "take")
                assert take["source_column_id"] == board["cards"][0]["column_id"]
                self.target = take["destination_column_id"]
                assert columns[self.target]["label"] == "Building"
                assert {
                    edge["action"]
                    for edge in board["transitions"]
                    if edge["source_column_id"] == self.target
                } == {"finish"}
                yield ToolCallChunk(ToolCall("take", TAKE, {"card_id": board["cards"][0]["id"]}))
            else:
                assert json.loads(results["take"])["column_id"] == self.target
                yield TextDelta("Started work in Building")
            yield Done()

    backend = GuideBackend()
    app = _build_app(
        store=store,
        backends={"stub": backend},
        workspace_root=tmp_path,
        built_in_skill_roots=built_in_roots(tmp_path),
    )
    with TestClient(app) as client:
        project = new_project(client, "Project")
        backend.workspace_id = client.get("/v1/info").json()["active_workspace_id"]
        backend.project_id = project.rsplit("/", 1)[-1]
        create_card(client, project, "A card")
        backend.doing_id = client.get(f"{project}/board").json()["columns"][1]["id"]
        run_turn(client, project)
        assert backend.calls == 4
