"""Tests for the composition root wiring."""

from collections.abc import AsyncIterator

import pytest
from aodev_core.domain import (
    AgentConfig,
    BackendConfig,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    SkillContext,
    TextDelta,
    ToolMode,
)
from aodev_core.events import TurnFinished
from aodev_inference import StubInferenceBackend
from aodev_server.config import LoadedBackends
from aodev_server.wiring import DEFAULT_BACKEND_ID, build_graph
from aodev_store import InMemorySessionStore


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
    assert events[-1].message.content is not None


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
async def test_build_graph_uses_workspace_default_and_accepts_explicit_project(tmp_path):
    workspace = tmp_path / "workspace"
    project = tmp_path / "external-project"
    graph = await build_graph(
        make_loaded_backends(),
        InMemorySessionStore(),
        workspace_root=workspace,
        skill_context=SkillContext("workspace-id", str(workspace), "project-id", str(project)),
    )
    assert graph.skill_context == SkillContext(
        "workspace-id", str(workspace), "project-id", str(project)
    )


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
