"""Project board tools through ordinary HTTP turns."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from aodev_core.domain import Capabilities, ToolCall, ToolMessage, ToolMode
from aodev_core.inference import Done, TextDelta, ToolCallChunk
from aodev_inference.apple_fm.sdk import is_supported_tool_schema
from aodev_server import kanban_tools
from aodev_server.kanban_tools import (
    ADD,
    BOARD_GUIDES,
    FINISH,
    INSPECT,
    LINK,
    TAKE,
    UNLINK,
    project_board_tools,
)
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app, _settings

BOARD_TOOLS = {INSPECT, ADD, TAKE, FINISH, LINK, UNLINK}
MERGE = {"content-type": "application/merge-patch+json"}


def built_in_roots() -> tuple[Path, ...]:
    return (Path(kanban_tools.__file__).with_name("built_in_skills"),)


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
                # Apple Foundation Models only offers flat schemas; the board
                # tools that use nested relation input are omitted there.
                assert {
                    INSPECT,
                    TAKE,
                    FINISH,
                } <= {
                    tool.name for tool in request.tools if is_supported_tool_schema(tool.parameters)
                }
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
                assert "recent_results" not in inspected["cards"][0]
                assert "output_artifact_count" not in inspected["cards"][0]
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
    assert names == {INSPECT, ADD, TAKE, FINISH}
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
            built_in_skill_roots=built_in_roots(),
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
                expected = {name for name, tool in BOARD_GUIDES.items() if tool in BOARD_TOOLS}
                assert expected <= guides.keys()
                assert "editing-project-board-card" not in guides
                for name in expected:
                    guide = guides[name]
                    assert guide["origin"] == "built-in"
                    yield ToolCallChunk(
                        ToolCall(name, "load_skill", {"skill_id": guide["skill_id"]})
                    )
            elif self.calls == 2:
                assert set(results) == {
                    name for name, tool in BOARD_GUIDES.items() if tool in BOARD_TOOLS
                }
                for name, result in results.items():
                    assert f"`{BOARD_GUIDES[name]}`" in result
                    if name != "finishing-project-board-card":
                        assert "`linked_sessions`" in result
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
        built_in_skill_roots=built_in_roots(),
    )
    with TestClient(app) as client:
        project = new_project(client, "Project")
        backend.workspace_id = client.get("/v1/info").json()["active_workspace_id"]
        backend.project_id = project.rsplit("/", 1)[-1]
        create_card(client, project, "A card")
        backend.doing_id = client.get(f"{project}/board").json()["columns"][1]["id"]
        run_turn(client, project)
        assert backend.calls == 4


async def test_add_board_tool_uses_effective_type_for_retries(tmp_path: Path) -> None:
    from aodev_core.authors import agent_author
    from aodev_core.domain import Project
    from aodev_core.errors import ToolArgumentError
    from aodev_core.kanban import BoardTaskType

    store = SqliteSessionStore(tmp_path / "sessions.db")
    try:
        await store.create_project(Project("project", "workspace", "Project"))
        await store.set_board_enabled("workspace", "project", True)
        [tool] = [
            tool
            for tool in project_board_tools(store, "workspace", "project", agent_author("agent"))
            if tool.spec.name == ADD
        ]

        async def add(**fields):
            arguments = {"creation_id": "original", "title": "Card"} | fields
            return json.loads((await tool.invoke(ToolCall("call", ADD, arguments))).content)

        original = await add()
        assert original["task_type"] == "task"
        assert await add(task_type="task") == original
        for task_type in ("bug", "ideas", "review", "debate"):
            card = await add(creation_id=task_type, task_type=task_type)
            assert card["task_type"] == task_type
            assert await add(creation_id=task_type, task_type=task_type) == card
        for invalid in (None, True, "unknown"):
            with pytest.raises(ToolArgumentError, match="supported type"):
                await add(creation_id="invalid", task_type=invalid)
        with pytest.raises(ToolArgumentError, match="different input"):
            await add(task_type="bug")
        [limited] = [
            tool
            for tool in project_board_tools(
                store,
                "workspace",
                "project",
                agent_author("agent"),
                task_types=(BoardTaskType.TASK,),
            )
            if tool.spec.name == ADD
        ]
        with pytest.raises(ToolArgumentError, match="supported type"):
            await limited.invoke(
                ToolCall(
                    "call", ADD, {"creation_id": "limited", "title": "Card", "task_type": "ideas"}
                )
            )
    finally:
        await store.aclose()


async def test_edit_tool_prepares_each_column_without_writing(tmp_path: Path) -> None:
    from aodev_core.authors import local_human_author
    from aodev_core.domain import AgentConfig, Project
    from aodev_core.errors import ToolArgumentError
    from aodev_server.kanban_tools import UPDATE, ProjectBoardUpdateTool, board_tools_for_turn

    store = SqliteSessionStore(tmp_path / "sessions.db")
    scope = ("workspace", "project")
    try:
        for project_id in ("project", "other"):
            await store.create_project(Project(project_id, scope[0], project_id))
            await store.set_board_enabled(scope[0], project_id, True)
        agent = AgentConfig("agent", "Agent")
        session = await store.create(agent, workspace_id=scope[0], project_id=scope[1])
        offered = await board_tools_for_turn(store, session, ToolMode.client, agent.id)
        assert {tool.spec.name for tool in offered} == BOARD_TOOLS
        offered = await board_tools_for_turn(
            store, session, ToolMode.client, agent.id, review_available=True
        )
        [tool] = [tool for tool in offered if tool.spec.name == UPDATE]
        assert isinstance(tool, ProjectBoardUpdateTool)
        assert tool.spec.requires_approval and not tool.spec.reusable_approval_eligible
        card = await store.create_board_card(*scope, creation_id="card", title="Original")
        foreign = await store.create_board_card(
            scope[0], "other", creation_id="card", title="Foreign"
        )
        arguments = {
            "card_id": card.id,
            "reason": "Update assignment",
            "description": "More detail",
        }
        call = ToolCall("call", UPDATE, arguments)
        for patch, message in (
            ({"card_id": foreign.id}, "Card not found"),
            ({"confirmed": True}, "unexpected"),
            ({"description": None}, "does not change"),
        ):
            with pytest.raises(ToolArgumentError, match=message):
                await tool.prepare_board_edit(ToolCall("invalid", UPDATE, arguments | patch), "id")
        with pytest.raises(ToolArgumentError, match="exact user approval"):
            await tool.invoke(call)
        for revision in range(1, 4):
            comparison = await tool.prepare_board_edit(call, "preview")
            assert comparison.revision == revision
            assert comparison.changes[0].after == "More detail"
            saved = await store.get_board_card(*scope, card.id)
            assert saved.description is None
            if revision == 1:
                await store.take_board_card(*scope, card.id, local_human_author())
            elif revision == 2:
                await store.finish_board_card(*scope, card.id)
        assert (
            await board_tools_for_turn(
                store, session, ToolMode.none, agent.id, review_available=True
            )
            == ()
        )
    finally:
        await store.aclose()


def test_packaged_editing_guide_covers_exact_review() -> None:
    from aodev_server.skill_discovery import discover_built_in_skills

    skills = {entry.skill.name: entry.skill for entry in discover_built_in_skills(built_in_roots())}
    assert BOARD_GUIDES["editing-project-board-card"] == "project_board_update"
    body = skills["editing-project-board-card"].body
    for instruction in (
        "project_board_inspect",
        "only the changed fields",
        "short phrase in the user's language",
        "denial ends the attempt",
        "reread the card",
        "Chat assent",
    ):
        assert instruction in body


async def test_worker_tools_select_exact_work_and_page_frozen_context(tmp_path: Path) -> None:
    from aodev_core.domain import AgentConfig, Author, Project, Turn
    from aodev_core.errors import ToolArgumentError
    from aodev_server.board_work_context import admitted_task_context
    from aodev_server.kanban_tools import board_tools_for_turn

    store = SqliteSessionStore(tmp_path / "work.db")
    scope = ("workspace", "project")
    human = Author("human", "owner")
    await store.create_project(Project(scope[1], scope[0], "Project"))
    await store.set_board_enabled(*scope, True)
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=scope[0], project_id=scope[1]
    )
    participant = session.agent_participant
    assert participant is not None
    turn = Turn("work-turn", session.id, "running", participant_id=participant.id)
    await store.create_turn(turn)
    card = await store.create_board_card(
        *scope, creation_id="card", title="Brief", description="Original"
    )
    for index in range(4):
        receipt = await store.start_board_work(*scope, card.id, human, f"take-{index}")
        await store.finish_board_work(
            *scope,
            card.id,
            receipt.work.worker.id,
            human,
            f"finish-{index}",
            f"{index} " + "A" * 3600,
        )

    tools = await board_tools_for_turn(
        store,
        session,
        ToolMode.client,
        "agent",
        history_enabled=True,
        participant_id=participant.id,
        turn_id=turn.id,
    )
    by_name = {tool.spec.name: tool for tool in tools}
    assert by_name[FINISH].spec.parameters["required"] == ["card_id", "worker_id", "summary"]

    async def invoke(name, key, **arguments):
        return json.loads((await by_name[name].invoke(ToolCall(key, name, arguments))).content)

    first = await invoke(TAKE, "first", card_id=card.id)
    [first_worker] = [
        worker for worker in first["active_workers"] if worker["id"] == first["worker_id"]
    ]
    assert first_worker["roster"] == [
        {
            "membership_id": participant.id,
            "agent_id": "agent",
            "name": "Agent",
        }
    ]
    assert await invoke(TAKE, "first", card_id=card.id) == first
    late = await store.start_board_work(*scope, card.id, human, "late")
    second = await invoke(TAKE, "second", card_id=card.id)
    await store.finish_board_work(*scope, card.id, late.work.worker.id, human, "late", "Later.")
    assert not first["reused"] and second["reused"]
    assert first["worker_id"] == second["worker_id"]
    assert second["assignment"]["assigned_to_you"] and second["assignment"]["can_finish"]
    observed = await invoke(INSPECT, "card", card_id=card.id)
    [worker] = observed["active_workers"]
    assert worker["id"] == first["worker_id"] and worker["assigned_to_you"]
    denied = await board_tools_for_turn(
        store, session, ToolMode.client, "agent", history_enabled=True, finish_available=False
    )
    inspect_only = next(tool for tool in denied if tool.spec.name == INSPECT)
    projected = await inspect_only.invoke(ToolCall("no-finish", INSPECT, {"card_id": card.id}))
    [worker] = json.loads(projected.content)["active_workers"]
    assert worker["assigned_to_you"] and not worker["can_finish"]
    assert await board_tools_for_turn(store, session, ToolMode.none, "agent") == ()
    with pytest.raises(ToolArgumentError, match="selected worker"):
        await invoke(INSPECT, "unknown", worker_id="unknown")
    context = await admitted_task_context(store, turn)
    assert len(context) == 1 and context[0]["title"] == "Brief"
    assert context[0]["history_note"]
    labels = [item["summary"][0] for item in context[0]["prior_results"]]
    assert labels and labels == ["0", "1", "2", "3"][-len(labels) :]
    page = await invoke(INSPECT, "page-1", worker_id=first["worker_id"], limit=2)
    rest = await invoke(INSPECT, "page-2", worker_id=first["worker_id"], cursor=page["next_cursor"])
    assert [item["summary"][0] for item in page["items"] + rest["items"]] == ["0", "1", "2", "3"]
    assert rest["next_cursor"] is None
    with pytest.raises(ToolArgumentError, match="nonblank"):
        await invoke(FINISH, "blank", card_id=card.id, worker_id=first["worker_id"], summary=" \n ")
    saved = await invoke(
        FINISH, "finish", card_id=card.id, worker_id=first["worker_id"], summary="Ready."
    )
    assert saved["result"]["author"] == {"kind": "agent", "id": "agent"}
    assert saved["active_workers"] == []
    replay = await invoke(TAKE, "second", card_id=card.id)
    assert replay["reused"] and replay["worker_id"] == first["worker_id"]
    assert not replay["assignment"]["can_finish"]
    with pytest.raises(ToolArgumentError, match="selected worker"):
        await invoke(
            FINISH, "stale", card_id=card.id, worker_id=second["worker_id"], summary="Retry."
        )
    legacy = await board_tools_for_turn(store, session, ToolMode.client, "agent")
    assert next(tool for tool in legacy if tool.spec.name == FINISH).spec.parameters[
        "required"
    ] == ["card_id"]
    await store.aclose()


async def test_scenario_workers_remain_controlled_in_board_tool_results(tmp_path: Path) -> None:
    from aodev_core.domain import Agent, Author, Project, SessionAgentMemberConfig
    from aodev_core.errors import ToolArgumentError
    from aodev_core.kanban import BoardRunLaunch, BoardTaskType
    from aodev_server.kanban_tools import board_tools_for_turn

    store = SqliteSessionStore(tmp_path / "controlled.db")
    scope = ("workspace", "project")
    await store.create_project(Project(scope[1], scope[0], "Project"))
    await store.set_board_enabled(*scope, True)
    await store.create_agent(Agent("agent", "Agent"))
    await store.create_agent(Agent("peer", "Peer"))
    card = await store.create_board_card(
        *scope,
        creation_id="ideas",
        title="Ideas",
        description="Suggest ideas.",
        task_type=BoardTaskType.IDEAS,
    )
    launch = await store.create_board_run(
        *scope,
        card.id,
        BoardRunLaunch(
            "ideas",
            BoardTaskType.IDEAS,
            card.description,
            (SessionAgentMemberConfig("agent", "Agent"), SessionAgentMemberConfig("peer", "Peer")),
            work_actor=Author("human", "owner"),
        ),
    )
    session = await store.get(launch.session_id)
    tools = await board_tools_for_turn(
        store, session, ToolMode.client, "agent", history_enabled=True
    )
    by_name = {tool.spec.name: tool for tool in tools}

    async def invoke(name, **arguments):
        call = ToolCall(name, name, {"card_id": card.id, **arguments})
        return json.loads((await by_name[name].invoke(call)).content)

    [worker] = (await invoke(INSPECT))["active_workers"]
    assert worker["assigned_to_you"] and worker["scenario_controlled"] and not worker["can_finish"]
    response = await invoke(TAKE)
    assert response["status"] == "scenario_controlled"
    assert response["candidates"] == [{**worker, "worker_id": worker["id"]}]
    with pytest.raises(ToolArgumentError, match="selected worker"):
        await invoke(FINISH, worker_id=worker["id"], summary="Manual attempt.")
    assert (await invoke(INSPECT))["active_workers"] == [worker]
    await store.aclose()


def test_tracked_chat_delivers_context_outside_the_literal_input(tmp_path: Path) -> None:
    from aodev_core.authors import local_human_author
    from aodev_core.task_session_links import CardAddress, TaskChatRequest

    class ContextBackend(FakeBackend):
        async def stream(self, request):
            self.calls += 1
            assert request.messages[-1].role == "user"
            assert request.messages[-1].text == "/literal @Reviewer\n\nTask description."
            system = next(message.text for message in request.messages if message.role == "system")
            marker = "Admitted project task context (quoted data):\n"
            [context], _ = json.JSONDecoder().raw_decode(system.split(marker, 1)[1])
            live_marker = "Current project task assignments (quoted data):\n"
            [current], _ = json.JSONDecoder().raw_decode(system.split(live_marker, 1)[1])
            assert current["worker_id"] == context["worker_id"]
            assert current["admitted_for_input"] and current["assigned_to_you"]
            assert "Do not take them again" in system
            assert context["title"] == "/literal @Reviewer"
            assert [item["summary"] for item in context["prior_results"]] == ["Prior work."]
            yield TextDelta("Still working.")
            yield Done()

    backend = ContextBackend()
    store = SqliteSessionStore(tmp_path / "context.db")
    app = _build_app(
        store=store,
        backends={"stub": backend},
        workspace_root=tmp_path,
        settings=_settings(auth_enabled=True, token="task-history-test"),
    )
    with TestClient(app, headers={"Authorization": "Bearer task-history-test"}) as client:
        path = new_project(client, "Context")
        workspace, project = path.split("/")[3], path.split("/")[-1]
        response = client.post(
            f"{path}/board/cards",
            json={
                "creation_id": "literal",
                "title": "/literal @Reviewer",
                "description": "Task description.",
            },
        )
        assert response.status_code == 201
        card_id = response.json()["id"]
        actor = local_human_author()
        start = client.portal.call(
            store.start_board_work, workspace, project, card_id, actor, "one"
        )
        client.portal.call(
            store.finish_board_work,
            workspace,
            project,
            card_id,
            start.work.worker.id,
            actor,
            "finish",
            "Prior work.",
        )
        session = client.post(
            "/v1/sessions", json={"project_id": project, "backend_id": "stub"}
        ).json()
        receipt = client.portal.call(
            app.state.runner.start_task_chat,
            TaskChatRequest(
                workspace,
                CardAddress(project, card_id),
                session["id"],
                actor,
                "chat",
                None,
                track_work=True,
            ),
        )
        events = client.get(f"/v1/sessions/{session['id']}/turns/{receipt.turn.id}/events").text
        assert "event: turn.finished" in events and backend.calls == 1, events
        current = client.portal.call(store.get_board_card, workspace, project, card_id)
        assert current.result_count == 1 and len(current.active_workers) == 1


async def test_relation_tools_create_links_filters_and_bypass_guards(tmp_path: Path) -> None:
    from aodev_core.authors import agent_author, local_human_author
    from aodev_core.domain import AgentConfig, Project
    from aodev_core.errors import ToolArgumentError
    from aodev_server.kanban_tools import LINK, UNLINK, project_board_tools

    store = SqliteSessionStore(tmp_path / "relations.db")
    scope = ("workspace", "project")
    try:
        await store.create_project(Project("project", "workspace", "Project"))
        await store.set_board_enabled(*scope, True)
        agent = AgentConfig("agent", "Agent")
        session = await store.create(agent, workspace_id="workspace", project_id="project")
        tools = {
            tool.spec.name: tool
            for tool in project_board_tools(
                store,
                *scope,
                agent_author("agent"),
                project_name="Project",
                agent_name="Agent",
                invoking_store=store,
                session_id=session.id,
                review_user=local_human_author(),
                history_enabled=True,
            )
        }
        assert {INSPECT, ADD, TAKE, FINISH, LINK, UNLINK} == set(tools)

        async def call(tool, **arguments):
            return json.loads(
                (await tool.invoke(ToolCall(uuid4().hex, tool.spec.name, arguments))).content
            )

        a = await call(tools[ADD], creation_id="a", title="A")
        b = await call(
            tools[ADD],
            creation_id="b",
            title="B",
            relations=[
                {"kind": "depends_on", "target_card_id": a["id"], "reason": "Needs A."},
                {"kind": "related_to", "target_card_id": a["id"], "reason": "Same area."},
            ],
        )
        assert {item["direction"] for item in b["relations"]} == {"depends_on", "related_to"}
        assert [item["id"] for item in b["blockers"]] == [a["id"]]
        peer = await call(tools[INSPECT], card_id=a["id"])
        assert {item["direction"] for item in peer["relations"]} >= {"blocks", "related_to"}

        page = await call(tools[INSPECT], column_id=b["column_id"], ready=True)
        assert b["id"] not in {item["id"] for item in page["cards"]}
        assert a["id"] in {item["id"] for item in page["cards"]}
        with pytest.raises(ToolArgumentError, match="requires column_id"):
            await call(tools[INSPECT], ready=True)
        with pytest.raises(ToolArgumentError, match="cannot be combined"):
            await call(tools[INSPECT], card_id=a["id"], column_id=b["column_id"])
        with pytest.raises(ToolArgumentError, match="unexpected fields"):
            await call(
                tools[ADD],
                creation_id="strict",
                title="Strict",
                relations=[
                    {
                        "kind": "related_to",
                        "target_card_id": a["id"],
                        "reason": "Same area.",
                        "extra": True,
                    }
                ],
            )

        taken = await call(tools[TAKE], card_id=a["id"])
        captured = taken["task_context"]["relations"]
        assert {item["direction"] for item in captured} == {"blocks", "related_to"}
        assert all("title" not in item and "summary" not in item for item in captured)
        finished = await call(
            tools[FINISH],
            card_id=a["id"],
            worker_id=taken["worker_id"],
            summary="Completed A.",
        )
        result = finished["result"]
        exact = await call(tools[INSPECT], card_id=a["id"], result_id=result["id"])
        assert exact["result"]["id"] == result["id"]
        with pytest.raises(ToolArgumentError, match="not on this card"):
            await call(tools[INSPECT], card_id=a["id"], result_id="missing")
        retaken = await call(tools[TAKE], card_id=a["id"])
        page = await call(tools[INSPECT], worker_id=retaken["worker_id"], limit=1)
        assert [item["id"] for item in page["items"]] == [result["id"]]
        assert page["next_cursor"] is None
        with pytest.raises(ToolArgumentError, match="worker paging"):
            await call(tools[INSPECT], worker_id=retaken["worker_id"], ready=True)

        linked = await call(
            tools[LINK],
            card_id=b["id"],
            relation={
                "kind": "derived_from",
                "target_card_id": a["id"],
                "reason": "Follow-up.",
            },
        )
        with pytest.raises(ToolArgumentError, match="exact user approval"):
            await call(
                tools[LINK],
                card_id=b["id"],
                relation={
                    "kind": "depends_on",
                    "target_card_id": a["id"],
                    "reason": "No review.",
                },
            )
        with pytest.raises(ToolArgumentError, match="exact user approval"):
            await call(tools[UNLINK], relation_id=linked["id"], reason="Remove it.")

        dependency = ToolCall(
            "call",
            LINK,
            {
                "card_id": b["id"],
                "relation": {
                    "kind": "depends_on",
                    "target_card_id": a["id"],
                    "reason": "Needs A.",
                },
            },
        )
        assert not tools[LINK].relation_review_required(
            ToolCall(
                "call",
                LINK,
                {
                    "card_id": b["id"],
                    "relation": {
                        "kind": "related_to",
                        "target_card_id": a["id"],
                        "reason": "Same area.",
                    },
                },
            )
        )
        assert tools[LINK].relation_review_required(dependency)
        assert tools[UNLINK].relation_review_required(
            ToolCall("call", UNLINK, {"relation_id": linked["id"], "reason": "Remove it."})
        )
        review = await tools[LINK].prepare_relation_review(dependency, "preview")
        assert review.preview().blocking_effect == "adds_prerequisite"
        assert review.preview().relation_id is None
        removal = await tools[UNLINK].prepare_relation_review(
            ToolCall("call", UNLINK, {"relation_id": linked["id"], "reason": "Remove it."}),
            "preview-removal",
        )
        assert removal.preview().relation_id == linked["id"]
        assert removal.preview().reason == "Remove it."
    finally:
        await store.aclose()
