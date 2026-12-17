from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

from aodev_core.agent_roles import (
    AccessScope,
    AgentRole,
    AgentRoleSettings,
    AgentSettingValues,
    RoleId,
)
from aodev_core.domain import (
    Agent,
    Done,
    Project,
    Skill,
    SkillContext,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
)
from aodev_core.integrations import IntegrationContribution, IntegrationTool
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.tools import StubTool, ToolRegistry
from aodev_inference import StubInferenceBackend
from aodev_server.agent_defaults import AgentDefaultsCatalog
from aodev_server.agent_role_settings import capture_turn_role_settings
from aodev_server.api.app import create_app
from aodev_server.composition import resolve_turn_capabilities
from aodev_server.conformance_backend import ConformanceBackend
from aodev_server.skill_discovery import resolve_skill_context
from aodev_server.wiring import build_graph
from aodev_store import InMemorySessionStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, InspectionBackend, _settings
from test_branch_continuation import wait_until
from test_wiring import NoToolsBackend, make_loaded_backends

PATCH = {"Content-Type": "application/merge-patch+json"}


class BlockingToolBackend(FakeBackend):
    def __init__(self) -> None:
        super().__init__()
        self.started = Event()
        self.release = Event()
        self.advertised: list[set[str]] = []

    async def stream(self, request):
        self.advertised.append({tool.name for tool in request.tools})
        if len(self.advertised) == 1:
            self.started.set()
            assert await asyncio.to_thread(self.release.wait, 5)
            yield ToolCallChunk(ToolCall("pwd-call", "pwd", {}))
        else:
            yield TextDelta("done")
        yield Done()


def run_turn(client: TestClient, session: str, text: str) -> None:
    response = client.post(f"{session}/turns", json={"text": text})
    assert response.status_code == 202, response.text
    terminal = wait_until(
        client, response.headers["location"], lambda turn: turn["status"] != "running"
    )
    assert terminal["status"] == "finished", terminal


def test_http_turn_keeps_role_snapshot_and_disabled_features_stay_unavailable(
    tmp_path: Path,
) -> None:
    backend = BlockingToolBackend()
    store = InMemorySessionStore()
    app = create_app(
        settings=_settings(),
        backends={"stub": backend},
        store=store,
        turn_store=store,
        workspace_root=tmp_path,
        exec_enabled=False,
        edit_enabled=False,
        write_enabled=False,
        system_information_enabled=False,
        memory_tools_enabled=False,
        subagent_delegation_enabled=False,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app) as client:
        role_response = client.post(
            "/v2/roles",
            json={
                "name": "Project",
                "overrides": {
                    "access_scope": "project",
                    "system_information": True,
                    "tools": dict.fromkeys(
                        ("pwd", "exec", "shell", "write", "edit", "memory_read", "delegate_task"),
                        True,
                    ),
                },
            },
        )
        assert role_response.status_code == 201, role_response.text
        role = role_response.json()
        agent = client.post(
            "/v2/agents",
            json={
                "name": "Operator",
                "backend_id": "stub",
                "settings": {"role_id": role["id"]},
            },
        ).json()
        assert agent["workspace_id"] is None
        assert agent["settings"]["effective"]["access_scope"] == "project"
        assert agent["settings"]["effective"]["tools"]["exec"] is True
        assert agent["id"] in {item["id"] for item in client.get("/v1/agents").json()["items"]}
        session = client.post("/v1/sessions", json={"agent_id": agent["id"]}).headers["location"]
        turn = client.post(f"{session}/turns", json={"text": "First turn"})
        assert turn.status_code == 202, turn.text
        try:
            assert backend.started.wait(5)
            patch = client.patch(
                role_response.headers["location"].replace("/v1/", "/v2/", 1),
                json={"overrides": {"tools": {"pwd": False}}},
                headers=PATCH,
            )
            assert patch.status_code == 200, patch.text
        finally:
            backend.release.set()

        terminal = wait_until(
            client, turn.headers["location"], lambda data: data["status"] != "running"
        )
        assert terminal["status"] == "finished", terminal
        run_turn(client, session, "Next turn in the same session")
        assert len(backend.advertised) == 3
        assert all("pwd" in tools for tools in backend.advertised[:2])
        assert "pwd" not in backend.advertised[2]
        excluded = {
            "exec",
            "shell",
            "write",
            "edit",
            "memory_search",
            "delegate_task",
            "system_info",
        }
        assert all(tools.isdisjoint(excluded) for tools in backend.advertised)
        assert all(not name.startswith("system_") for tools in backend.advertised for name in tools)


def test_proposal_and_read_permissions_apply_independently_on_next_turn(tmp_path: Path) -> None:
    backend = BlockingToolBackend()
    backend.release.set()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = create_app(
        settings=_settings(),
        backends={"stub": backend},
        store=store,
        turn_store=store,
        workspace_root=tmp_path,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app) as client:
        role = client.post("/v2/roles", json={"name": "Operator"})
        assert role.status_code == 201, role.text
        agent = client.post(
            "/v2/agents",
            json={
                "name": "Operator",
                "backend_id": "stub",
                "settings": {"role_id": role.json()["id"]},
            },
        )
        assert agent.status_code == 201, agent.text
        response = client.post("/v1/sessions", json={"agent_id": agent.json()["id"]})
        assert response.status_code == 201, response.text
        session = response.headers["location"]
        for read, propose in [(False, False), (False, True), (True, False), (True, True)]:
            updated = client.patch(
                role.headers["location"].replace("/v1/", "/v2/", 1),
                json={"overrides": {"system_information": read, "change_plans": propose}},
                headers=PATCH,
            )
            assert updated.status_code == 200, updated.text
            run_turn(client, session, "Next turn")
            actual = backend.advertised[-1]
            assert not any("approve" in name or "apply_change_plan" in name for name in actual)
            assert ("system_describe" in actual) is read
            assert ("submit_change_plan" in actual) is propose

        updated = client.patch(
            agent.headers["location"].replace("/v1/", "/v2/", 1),
            json={
                "settings": {
                    "overrides": {"tools": {"system_describe": False, "submit_change_plan": False}}
                }
            },
            headers=PATCH,
        )
        assert updated.status_code == 200, updated.text
        run_turn(client, session, "Turn after filtering")
        assert "system_list" in backend.advertised[-1]
        assert {"system_describe", "submit_change_plan"}.isdisjoint(backend.advertised[-1])
        assert client.portal is not None
        client.portal.call(
            store.create_agent,
            Agent(
                "ceiling",
                "Bounded operator",
                role_settings=AgentRoleSettings(RoleId(role.json()["id"])),
                capability_ceiling=("system_list",),
            ),
        )
        bounded = client.post("/v1/sessions", json={"agent_id": "ceiling"})
        assert bounded.status_code == 201, bounded.text
        run_turn(client, bounded.headers["location"], "Turn with a stored ceiling")
        assert backend.advertised[-1] == {"system_list"}


def test_system_self_reports_the_turn_backend_limits_and_filtered_tools(tmp_path: Path) -> None:
    from test_system_tools import _decode

    selected = InspectionBackend([ToolCall("self", "system_self", {})])
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = create_app(
        settings=_settings(),
        backends={"stub": FakeBackend(), "selected": selected},
        store=store,
        turn_store=store,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app) as client:
        agent = client.post(
            "/v2/agents",
            json={
                "name": "Operator",
                "backend_id": "stub",
                "settings": {
                    "overrides": {
                        "system_information": True,
                        "change_plans": True,
                        "delegation_max_depth": 1,
                        "delegation_max_active": 0,
                        "tools": {"system_list": False},
                    }
                },
            },
        ).json()
        session = client.post("/v1/sessions", json={"agent_id": agent["id"]})
        turn = client.post(
            f"{session.headers['location']}/turns",
            json={
                "text": "Which tools can this turn call?",
                "overrides": {"backend_id": "selected", "max_steps": 12},
            },
        )
        assert turn.status_code == 202, turn.text
        terminal = wait_until(
            client, turn.headers["location"], lambda data: data["status"] != "running"
        )
        assert terminal["status"] == "finished", terminal
        result = next(
            item for item in selected.requests[1].messages if isinstance(item, ToolMessage)
        )
        report = _decode(result.text)
        assert report["backend_id"] == "selected" and report["model_status"] == "unknown"
        assert report["max_steps"] == 12
        assert report["delegation"]["max_depth"] == 1 and report["delegation"]["max_active"] == 0
        statuses = {item["name"]: item["status"] for item in report["tools"]}
        assert statuses["system_list"] == "disabled"
        assert statuses["submit_change_plan"] == "callable"
        assert {name for name, status in statuses.items() if status == "callable"} == {
            spec.name for spec in selected.requests[0].tools
        }


async def test_cli_graph_resolves_current_project_skills_and_event_memory_policy(
    tmp_path: Path,
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    workspace_id = resolve_skill_context(workspace).workspace_id
    for name in ("first", "second"):
        root = workspace / name
        skill_dir = root / ".agents" / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"Instructions for {name}")
        await store.create_project(Project(name, workspace_id, name, str(root)))
    role = await store.create_role(
        AgentRole(
            RoleId("project-role"),
            "Project",
            AgentSettingValues(
                skills={f"/{workspace_id}/first/first": True},
                access_scope=AccessScope.project,
                memory_save_on_events=False,
            ),
        )
    )
    agent = await store.create_agent(
        Agent("agent", "Agent", role_settings=AgentRoleSettings(role.id))
    )
    sessions = [
        await store.create_for_agent(agent.id, workspace_id=workspace_id, project_id=name)
        for name in ("first", "second")
    ]
    loaded = make_loaded_backends()
    first, second = [
        await build_graph(
            loaded,
            store,
            session_id=session.id,
            workspace_root=workspace,
            memory_save_on_events=True,
        )
        for session in sessions
    ]
    assert first.skill_context.project_id == "first"
    assert second.skill_context.project_id == "second"
    assert first.turn_agent.access_scope == second.turn_agent.access_scope == AccessScope.project
    assert [skill.name for skill in first.turn_agent.skills] == ["first"]
    assert second.turn_agent.skills == ()
    assert first.turn_agent.memory_save_on_events is False
    await store.patch_role(
        role.id,
        lambda previous: replace(
            previous,
            overrides=previous.overrides.patch(
                {
                    "memory_save_on_events": None,
                    "skills": {f"/{workspace_id}/first/first": False},
                }
            ),
        ),
    )
    reopened = SqliteSessionStore(store.db_path)
    later = await build_graph(
        loaded,
        reopened,
        session_id=sessions[0].id,
        workspace_root=workspace,
        memory_save_on_events=True,
    )
    assert later.turn_agent.memory_save_on_events is True
    assert later.turn_agent.skills == ()
    assert [skill.name for skill in first.turn_agent.skills] == ["first"]


async def test_integration_skills_stop_with_their_source_and_independent_selection_remains() -> (
    None
):
    store = InMemorySessionStore()
    independent = await store.create_skill(
        Skill("independent", "Independent", "Description", "Body")
    )
    supplied = Skill("supplied", "Supplied", "Description", "Body")
    catalog = AgentDefaultsCatalog(store, {}, integration_ids=("demo",))
    role = await store.create_role(AgentRole(RoleId("role"), "Role"))
    agent = await store.create_agent(
        Agent("agent", "Agent", role_settings=AgentRoleSettings(role.id))
    )
    session = await store.create_for_agent(agent.id)

    async def contributions(ids):
        if "demo" in ids:
            return (
                IntegrationContribution(
                    "demo", (IntegrationTool("demo", StubTool("demo")),), supplied
                ),
            )
        return ()

    async def turn():
        current = (await store.get(session.id)).agent
        configured = await capture_turn_role_settings(current, catalog)
        return await resolve_turn_capabilities(
            configured,
            SkillContext(),
            StubInferenceBackend(),
            ToolRegistry(),
            SimpleNamespace(contributions=contributions),
        )

    enabled, tools = await turn()
    assert enabled.skills == (independent, supplied)
    assert {spec.name for spec in tools.specs()} == {"demo"}
    await store.patch_role(
        role.id,
        lambda current: replace(
            current, overrides=AgentSettingValues(integrations={"demo": False})
        ),
    )
    disabled, tools = await turn()
    assert disabled.skills == (independent,)
    assert tools.specs() == ()


def test_delegation_captures_the_workers_current_role(tmp_path: Path) -> None:
    class RecordingBackend(ConformanceBackend):
        def __init__(self):
            super().__init__()
            self.worker_tools = None

        async def stream(self, request):
            if any(message.text.startswith("Worker instructions") for message in request.messages):
                self.worker_tools = {tool.name for tool in request.tools}
            async for chunk in super().stream(request):
                yield chunk

    store = SqliteSessionStore(tmp_path / "sessions.db")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    backend = RecordingBackend()
    app = create_app(
        settings=_settings(),
        backends={"conformance": backend},
        store=store,
        turn_store=store,
        workspace_root=workspace,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app) as client:
        worker_role = client.post("/v2/roles", json={"name": "Worker"}).json()
        worker = client.post(
            "/v2/agents",
            json={
                "name": "Worker",
                "backend_id": "conformance",
                "system_prompt": "Worker instructions",
                "settings": {"role_id": worker_role["id"]},
            },
        ).json()
        launcher_role = client.post(
            "/v2/roles",
            json={
                "name": "Launcher",
                "overrides": {"delegation_executors": {worker["id"]: "Inspect the project"}},
            },
        ).json()
        launcher = client.post(
            "/v2/agents",
            json={
                "name": "Launcher",
                "backend_id": "conformance",
                "settings": {"role_id": launcher_role["id"]},
            },
        ).json()
        session = client.post("/v1/sessions", json={"agent_id": launcher["id"]}).headers["location"]
        edit = client.patch(
            f"/v2/roles/{worker_role['id']}",
            json={"overrides": {"tools": {"pwd": False}}},
            headers=PATCH,
        )
        assert edit.status_code == 200, edit.text
        run_turn(
            client,
            session,
            "/delegation-fixture "
            + json.dumps(
                [
                    {
                        "name": "delegate_task",
                        "arguments": {"executor_id": worker["id"], "task": "Inspect"},
                    }
                ]
            ),
        )
        wait_until(
            client,
            "/v1/sessions",
            lambda page: any(item["agent_id"] == worker["id"] for item in page["items"]),
        )
        child_id = next(
            item["id"]
            for item in client.get("/v1/sessions").json()["items"]
            if item["agent_id"] == worker["id"]
        )
        wait_until(
            client,
            f"/v1/sessions/{child_id}/messages",
            lambda data: any(message["role"] == "assistant" for message in data["items"]),
        )
        assert backend.worker_tools is not None
        assert "pwd" not in backend.worker_tools


def test_waiting_turn_retains_its_role_values_after_restart(tmp_path: Path) -> None:
    class RecordingBackend(ConformanceBackend):
        def __init__(self):
            super().__init__()
            self.advertised = []

        async def stream(self, request):
            self.advertised.append({tool.name for tool in request.tools})
            async for chunk in super().stream(request):
                yield chunk

    database = tmp_path / "sessions.db"

    def app(backend):
        store = SqliteSessionStore(database)
        return create_app(
            settings=_settings(),
            backends={"conformance": backend},
            store=store,
            turn_store=store,
            workspace_root=tmp_path,
            clock=SystemClock(),
            ids=Uuid4IdGenerator(),
        )

    before = RecordingBackend()
    with TestClient(app(before)) as client:
        role = client.post("/v2/roles", json={"name": "Role"})
        assert role.status_code == 201, role.text
        agent = client.post(
            "/v2/agents",
            json={
                "name": "Agent",
                "backend_id": "conformance",
                "settings": {"role_id": role.json()["id"]},
            },
        )
        assert agent.status_code == 201, agent.text
        session = client.post("/v1/sessions", json={"agent_id": agent.json()["id"]}).headers[
            "location"
        ]
        turn = client.post(f"{session}/turns", json={"text": "/ask-user"})
        assert turn.status_code == 202, turn.text
        pending = wait_until(client, f"{session}/user-input", lambda data: bool(data["items"]))
        request_id = pending["items"][0]["id"]
        changed = client.patch(
            role.headers["location"].replace("/v1/", "/v2/", 1),
            json={"overrides": {"tools": {"echo": False}}},
            headers=PATCH,
        )
        assert changed.status_code == 200, changed.text
        assert "echo" in before.advertised[0]

    after = RecordingBackend()
    with TestClient(app(after)) as client:
        dismissed = client.post(f"{session}/user-input/{request_id}/dismiss")
        assert dismissed.status_code == 202, dismissed.text
        terminal = wait_until(
            client, turn.headers["location"], lambda data: data["status"] != "running"
        )
        assert terminal["status"] == "finished", terminal
        run_turn(client, session, "Next turn")
        assert "echo" in after.advertised[0]
        assert "echo" not in after.advertised[-1]


def test_configured_skills_do_not_enable_tools_on_toolless_backend():
    store = InMemorySessionStore()
    app = create_app(
        settings=_settings(),
        backends={"stub": NoToolsBackend()},
        store=store,
        turn_store=store,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app) as client:
        skill = client.post(
            "/v1/skills",
            json={
                "name": "Guide",
                "description": "Test guide",
                "body": "Instructions",
            },
        )
        assert skill.status_code == 201, skill.text
        agent = client.post(
            "/v2/agents",
            json={
                "name": "Agent",
                "backend_id": "stub",
                "settings": {},
            },
        )
        assert agent.status_code == 201, agent.text
        assert agent.json()["settings"]["effective"]["skills"] == {"/Guide": True}
        session = client.post("/v1/sessions", json={"agent_id": agent.json()["id"]}).headers[
            "location"
        ]
        run_turn(client, session, "Go")
