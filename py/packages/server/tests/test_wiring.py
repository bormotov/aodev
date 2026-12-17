"""Tests for the composition root wiring."""

from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from aodev_core.agent_roles import AgentSettingValues
from aodev_core.domain import (
    Agent,
    AgentConfig,
    BackendConfig,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    MemoryMode,
    Project,
    Skill,
    SkillContext,
    TextDelta,
    ToolMode,
)
from aodev_core.events import TurnFinished
from aodev_core.integrations import IntegrationContribution, IntegrationTool
from aodev_core.memory import MemoryService
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_core.tools import StubTool, ToolRegistry
from aodev_inference import StubInferenceBackend
from aodev_server.composition import resolve_turn_capabilities
from aodev_server.config import LoadedBackends
from aodev_server.projects import project_workspace_roots, register_project
from aodev_server.skill_discovery import resolve_effective_agent, resolve_skill_context
from aodev_server.wiring import DEFAULT_BACKEND_ID, build_graph
from aodev_server.workspace import PwdTool
from aodev_store import InMemorySessionStore, SqliteMemoryStore, SqliteSessionStore, StubMemory
from memory_prompt_helpers import recalled_texts


@pytest.mark.asyncio
async def test_automatic_system_guide_respects_skill_exclusion(tmp_path):
    root = tmp_path / "built-in"
    guide = root / ".agents/skills/understanding-aodev/SKILL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("Bundled body", encoding="utf-8")
    agent = AgentConfig(
        "agent",
        "Agent",
        captured_role_values=AgentSettingValues(skills={"/!/understanding-aodev": False}),
    )
    resolved, _ = await resolve_turn_capabilities(
        agent,
        SkillContext(),
        StubInferenceBackend(),
        ToolRegistry(),
        None,
        (root,),
        system_information_eligible=True,
    )
    assert resolved.skills == ()
    enabled, _ = await resolve_turn_capabilities(
        AgentConfig("agent", "Agent"),
        SkillContext(),
        StubInferenceBackend(),
        ToolRegistry(),
        None,
        (root,),
        system_information_eligible=True,
    )
    assert [skill.name for skill in enabled.skills] == ["understanding-aodev"]


class NoToolsBackend:
    """A backend that rejects requests carrying tool specs, like llama.cpp."""

    supports_tools = False

    capabilities = Capabilities(tool_mode=ToolMode.none, stateful=False, reports_usage=False)

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        if request.tools:
            raise AssertionError("wiring advertised tools to a backend that cannot use them")
        yield TextDelta("ok")
        yield Done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True)

    async def aclose(self) -> None: ...


def make_loaded_backends():
    stub = StubInferenceBackend("stub")
    other = StubInferenceBackend("other")
    return LoadedBackends(
        configs=(
            BackendConfig(id="stub", kind="stub"),
            BackendConfig(id="other", kind="stub"),
        ),
        backends={"stub": stub, "other": other},
    )


def make_loaded_backends_with_models():
    stub = StubInferenceBackend("stub")
    ollama = StubInferenceBackend("ollama")
    return LoadedBackends(
        configs=(
            BackendConfig(id="stub", kind="stub"),
            BackendConfig(id="ollama", kind="ollama", params={"model": "gemma4:12b"}),
        ),
        backends={"stub": stub, "ollama": ollama},
    )


@pytest.mark.asyncio
async def test_build_graph_runs_stub_turn():
    loaded = make_loaded_backends()
    store = InMemorySessionStore()
    agent = AgentConfig(
        id="agent-1", name="aodev", system_prompt="Be nice.", backend_id=DEFAULT_BACKEND_ID
    )
    session = await store.create(agent)
    graph = await build_graph(loaded, store, DEFAULT_BACKEND_ID, session_id=session.id)

    assert graph.session_id == session.id
    assert graph.agent.backend_id == DEFAULT_BACKEND_ID
    assert graph.agent.system_prompt == "Be nice."
    assert graph.agent.max_steps == 100

    events = [event async for event in graph.loop.run(graph.agent, session.id, user_input="hello")]
    assert isinstance(events[-1], TurnFinished)
    assert recalled_texts(events[-1].message.text) == []


@pytest.mark.asyncio
async def test_build_graph_selects_non_default_backend():
    loaded = make_loaded_backends()
    store = InMemorySessionStore()
    agent = AgentConfig(id="agent-1", name="aodev", backend_id="other")
    session = await store.create(agent)
    graph = await build_graph(loaded, store, "other", session_id=session.id)

    assert graph.agent.backend_id == "other"
    assert isinstance(graph.loop._backend, StubInferenceBackend)
    assert graph.loop._backend.name == "other"


@pytest.mark.asyncio
async def test_build_graph_uses_stored_project_and_ignores_default_project(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    workspace = workspace.resolve()
    extra = tmp_path / "additional"
    extra.mkdir()
    extra = extra.resolve()
    default = SkillContext("workspace-id", str(workspace), "injected", str(workspace / "injected"))
    roots = project_workspace_roots(default, (extra,))
    extra_id = resolve_skill_context(extra).workspace_id
    assert extra_id is not None

    store = InMemorySessionStore()
    loaded = make_loaded_backends()
    agent = AgentConfig("shared", "Shared")
    projectless = await store.create(agent)
    default_graph = await build_graph(
        loaded, store, session_id=projectless.id, skill_context=default
    )
    assert default_graph.skill_context == SkillContext("workspace-id", str(workspace))

    for name in ("first", "sibling"):
        path = extra / name
        path.mkdir()
        project = await register_project(store, Project(name, extra_id, name, name), roots)
        session = await store.create(agent, workspace_id=extra_id, project_id=project.id)
        graph = await build_graph(
            loaded,
            store,
            session_id=session.id,
            workspace_root=extra,
            skill_context=default,
            skill_workspace_roots=(extra,),
        )
        assert graph.agent.id == default_graph.agent.id
        assert graph.skill_context == SkillContext(extra_id, str(extra), project.id, str(path))
        pwd = next(tool for tool in graph.loop._tools._tools.values() if isinstance(tool, PwdTool))
        assert pwd._workspace.cwd == name


async def test_build_graph_project_directory_and_workspace_fallback(tmp_path: Path) -> None:
    default = resolve_skill_context(tmp_path)
    workspace_id = default.workspace_id
    assert workspace_id is not None and default.workspace_root is not None
    workspace = Path(default.workspace_root)
    directory = workspace / "project"
    directory.mkdir()
    roots = {workspace_id: workspace}
    store = InMemorySessionStore()
    projects = [
        await register_project(
            store, Project("missing", workspace_id, "Missing", str(directory)), roots
        ),
        await register_project(store, Project("label", workspace_id, "Label"), roots),
    ]
    directory.rmdir()
    loaded = make_loaded_backends()
    for project in projects:
        session = await store.create(
            AgentConfig("agent", "Agent"), workspace_id=workspace_id, project_id=project.id
        )
        fallback = await build_graph(loaded, store, session_id=session.id, workspace_root=workspace)
        assert fallback.skill_context == SkillContext(workspace_id, str(workspace), project.id)
        global_only = await build_graph(loaded, store, session_id=session.id)
        assert global_only.skill_context == SkillContext()


@pytest.mark.asyncio
async def test_reopened_project_and_projectless_sessions_resolve_cli_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    project_root = workspace / "project"
    skill_file = project_root / ".agents/skills/guide.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text(
        "---\nname: guide\ndescription: Project instructions\n---\nProject body",
        encoding="utf-8",
    )
    default = resolve_skill_context(workspace)
    assert default.workspace_id is not None
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await register_project(
        store,
        Project("project", default.workspace_id, "Project", str(project_root)),
        {default.workspace_id: workspace.resolve()},
    )
    agent = Agent("agent", "Agent", workspace_id=default.workspace_id).with_skill_attachments(
        (SkillAttachment(ref=SkillRef("guide", default.workspace_id, project.id)),)
    )
    await store.create_agent(agent)
    project_session = await store.create_for_agent(
        agent.id, workspace_id=default.workspace_id, project_id=project.id
    )
    projectless_session = await store.create_for_agent(agent.id, workspace_id=default.workspace_id)
    await store.aclose()

    digest_queries = []
    stub_list = StubMemory.list

    async def record_list(self, limit, cursor=None, *, query):
        digest_queries.append((query.context.workspace_id, query.context.project_id, query.mode))
        return await stub_list(self, limit, cursor, query=query)

    monkeypatch.setattr(StubMemory, "list", record_list)
    reopened = SqliteSessionStore(tmp_path / "sessions.db")
    loaded = make_loaded_backends()
    project_graph = await build_graph(
        loaded,
        reopened,
        session_id=project_session.id,
        workspace_root=workspace,
    )
    projectless_graph = await build_graph(
        loaded,
        reopened,
        session_id=projectless_session.id,
        workspace_root=workspace,
    )
    assert resolve_effective_agent(project_graph.agent, project_graph.skill_context).skills[
        0
    ].body == ("Project body")
    assert (
        resolve_effective_agent(projectless_graph.agent, projectless_graph.skill_context).skills
        == ()
    )
    for graph in (project_graph, projectless_graph):
        events = [
            event
            async for event in graph.loop.run(graph.agent, graph.session_id, user_input="fact")
        ]
        assert isinstance(events[-1], TurnFinished)
    assert digest_queries == [
        (default.workspace_id, project.id, MemoryMode.relevant),
        (default.workspace_id, None, MemoryMode.relevant),
    ]
    await reopened.aclose()


@pytest.mark.asyncio
async def test_build_graph_does_not_advertise_tools_to_unsupported_backend():
    loaded = LoadedBackends(
        configs=(BackendConfig(id="local", kind="llamacpp"),),
        backends={"local": NoToolsBackend()},
    )
    store = InMemorySessionStore()
    agent = AgentConfig(id="agent-1", name="aodev", backend_id="local")
    session = await store.create(agent)
    graph = await build_graph(loaded, store, "local", session_id=session.id)

    events = [event async for event in graph.loop.run(graph.agent, session.id, user_input="hello")]
    assert isinstance(events[-1], TurnFinished)
    assert events[-1].message.text == "ok"


@pytest.mark.asyncio
async def test_build_graph_new_session_captures_model_binding():
    loaded = make_loaded_backends_with_models()
    store = InMemorySessionStore()
    graph = await build_graph(loaded, store, "ollama", system_prompt="Be nice.")
    assert graph.session_id is not None
    assert graph.agent.id == "agent-1"
    assert graph.agent.name == "aodev"
    assert graph.agent.backend_id == "ollama"
    assert graph.agent.model == "gemma4:12b"
    assert graph.agent.system_prompt == "Be nice."


@pytest.mark.asyncio
async def test_build_graph_continuation_preserves_captured_model():
    loaded = make_loaded_backends_with_models()
    store = InMemorySessionStore()
    agent = AgentConfig(
        id="agent-1",
        name="aodev",
        backend_id="ollama",
        model="gemma4:12b",
        system_prompt="Be nice.",
    )
    session = await store.create(agent)
    graph = await build_graph(loaded, store, "ollama", session_id=session.id)
    assert graph.session_id == session.id
    assert graph.agent.backend_id == "ollama"
    assert graph.agent.model == "gemma4:12b"
    assert graph.agent.system_prompt == "Be nice."


@pytest.mark.asyncio
async def test_build_graph_continuation_uses_current_max_steps_unless_overridden():
    loaded = make_loaded_backends()
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(id="agent-1", name="aodev", backend_id="stub", max_steps=17)
    )
    current = await build_graph(loaded, store, "stub", session_id=session.id)
    explicit = await build_graph(loaded, store, "stub", session_id=session.id, max_steps=4)
    assert current.agent.max_steps == 17
    assert explicit.agent.max_steps == 4


@pytest.mark.asyncio
async def test_build_graph_continuation_override_to_different_backend_uses_that_backend():
    loaded = make_loaded_backends_with_models()
    store = InMemorySessionStore()
    agent = AgentConfig(
        id="agent-1",
        name="aodev",
        backend_id="ollama",
        model="gemma4:12b",
        system_prompt="Be nice.",
    )
    session = await store.create(agent)
    graph = await build_graph(loaded, store, "stub", session_id=session.id)
    assert graph.agent.backend_id == "stub"
    assert graph.agent.model is None
    assert isinstance(graph.loop._backend, StubInferenceBackend)
    assert graph.loop._backend.name == "stub"


@pytest.mark.asyncio
async def test_build_graph_resolves_builtin_skill_for_cli_turns(tmp_path: Path) -> None:
    root = tmp_path / "application"
    skill_file = root / ".agents/skills/guide.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text("---\nname: Guide\n---\nBuilt-in body", encoding="utf-8")
    store = InMemorySessionStore()
    agent = Agent(
        "agent",
        "Agent",
        skill_attachments=(SkillAttachment(ref=SkillRef("Guide", built_in=True)),),
    )
    saved = await store.create_agent(agent)
    session = await store.create_for_agent(saved.id)
    graph = await build_graph(
        make_loaded_backends(), store, session_id=session.id, built_in_roots=(root,)
    )
    assert graph.turn_agent is not None
    assert [skill.body for skill in graph.turn_agent.skills] == ["Built-in body"]
    assert graph.turn_agent.skill_origins == ("built-in",)


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["attachment", "integration"])
async def test_automatic_memory_skill_preserves_effective_namesake(tmp_path, source):
    root = tmp_path / "built-in"
    guide = root / ".agents/skills/using-memory.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("Bundled body", encoding="utf-8")
    namesake = Skill("custom", "using-memory", "", "Custom body")
    other = Skill("other", "other", "", "Other body")
    skills = (other, namesake) if source == "attachment" else (other,)
    agent = AgentConfig(
        "agent",
        "Agent",
        skills=skills,
        integration_ids=("integration",) if source == "integration" else (),
        memory_tools=("memory_search",),
    )

    async def contributions(ids):
        assert ids == ("integration",)
        return (IntegrationContribution("integration", (), namesake),)

    resolved, _ = await resolve_turn_capabilities(
        agent,
        SkillContext(),
        StubInferenceBackend(),
        ToolRegistry(),
        SimpleNamespace(contributions=contributions) if source == "integration" else None,
        (root,),
        memory_tools_service=MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
    )
    assert resolved.skills == (other, namesake)
    assert resolved.skill_origins == ("global", "global")


@pytest.mark.asyncio
async def test_linear_tools_automatically_offer_using_linear_guide(tmp_path):
    root = tmp_path / "built-in"
    guide = root / ".agents/skills/using-linear/SKILL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("Bundled Linear body", encoding="utf-8")
    contribution = IntegrationContribution(
        "linear",
        (IntegrationTool("list_teams", StubTool("linear_list_teams")),),
    )

    async def contributions(_ids):
        return (contribution,)

    agent = AgentConfig("agent", "Agent", integration_ids=("linear",))
    resolved, tools = await resolve_turn_capabilities(
        agent,
        SkillContext(),
        StubInferenceBackend(),
        ToolRegistry(),
        SimpleNamespace(contributions=contributions),
        (root,),
    )
    assert [skill.name for skill in resolved.skills] == ["using-linear"]
    assert resolved.skill_origins == ("built-in",)
    assert resolved.skills[0].body == "Bundled Linear body"
    assert "linear_list_teams" in {spec.name for spec in tools.specs()}


@pytest.mark.asyncio
async def test_using_linear_guide_is_absent_without_linear_tools(tmp_path):
    root = tmp_path / "built-in"
    guide = root / ".agents/skills/using-linear/SKILL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("Bundled Linear body", encoding="utf-8")

    async def no_contributions(_ids):
        return ()

    agent = AgentConfig("agent", "Agent")
    resolved, _ = await resolve_turn_capabilities(
        agent,
        SkillContext(),
        StubInferenceBackend(),
        ToolRegistry(),
        SimpleNamespace(contributions=no_contributions),
        (root,),
    )
    assert resolved.skills == ()


@pytest.mark.asyncio
async def test_using_linear_guide_is_absent_without_tool_support(tmp_path):
    root = tmp_path / "built-in"
    guide = root / ".agents/skills/using-linear/SKILL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("Bundled Linear body", encoding="utf-8")

    async def contributions(_ids):
        raise AssertionError("integrations must not compose without tool support")

    agent = AgentConfig("agent", "Agent", integration_ids=("linear",))
    resolved, tools = await resolve_turn_capabilities(
        agent,
        SkillContext(),
        NoToolsBackend(),
        ToolRegistry(),
        SimpleNamespace(contributions=contributions),
        (root,),
    )
    assert resolved.skills == ()
    assert tools.specs() == ()


@pytest.mark.asyncio
async def test_using_linear_namesake_wins_over_the_builtin_guide(tmp_path):
    root = tmp_path / "built-in"
    guide = root / ".agents/skills/using-linear/SKILL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("Bundled Linear body", encoding="utf-8")
    namesake = Skill("custom", "using-linear", "", "Custom Linear body")
    contribution = IntegrationContribution(
        "linear",
        (IntegrationTool("list_teams", StubTool("linear_list_teams")),),
    )

    async def contributions(_ids):
        return (contribution,)

    agent = AgentConfig("agent", "Agent", skills=(namesake,), integration_ids=("linear",))
    resolved, _ = await resolve_turn_capabilities(
        agent,
        SkillContext(),
        StubInferenceBackend(),
        ToolRegistry(),
        SimpleNamespace(contributions=contributions),
        (root,),
    )
    assert resolved.skills == (namesake,)
    assert "Bundled Linear body" not in resolved.skills[0].body
