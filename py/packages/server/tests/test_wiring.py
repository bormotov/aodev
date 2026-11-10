"""Tests for the composition root wiring."""

from collections.abc import AsyncIterator

import pytest
from aodev_core.domain import (
    BackendConfig,
    BackendStatus,
    CompletionChunk,
    CompletionRequest,
    Done,
    TextDelta,
)
from aodev_core.events import TurnFinished
from aodev_inference import StubInferenceBackend
from aodev_server.config import LoadedBackends
from aodev_server.wiring import DEFAULT_BACKEND_ID, build_graph


class NoToolsBackend:
    """A backend that rejects requests carrying tool specs, like llama.cpp."""

    supports_tools = False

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


@pytest.mark.asyncio
async def test_build_graph_runs_stub_turn():
    loaded = make_loaded_backends()
    graph = await build_graph(
        loaded, DEFAULT_BACKEND_ID, system_prompt="Be nice.", session_id="session-1"
    )

    assert graph.session_id == "session-1"
    assert graph.agent.backend_id == DEFAULT_BACKEND_ID
    assert graph.agent.system_prompt == "Be nice."

    events = [event async for event in graph.loop.run(graph.agent, "session-1", "hello")]
    assert isinstance(events[-1], TurnFinished)
    assert events[-1].message.content is not None


@pytest.mark.asyncio
async def test_build_graph_selects_non_default_backend():
    loaded = make_loaded_backends()
    graph = await build_graph(loaded, "other", session_id="session-2")

    assert graph.agent.backend_id == "other"
    assert isinstance(graph.loop._backend, StubInferenceBackend)
    assert graph.loop._backend.name == "other"


@pytest.mark.asyncio
async def test_build_graph_does_not_advertise_tools_to_unsupported_backend():
    loaded = LoadedBackends(
        configs=(BackendConfig(id="local", kind="llamacpp"),),
        backends={"local": NoToolsBackend()},
    )
    graph = await build_graph(loaded, "local", session_id="session-3")

    events = [event async for event in graph.loop.run(graph.agent, "session-3", "hello")]
    assert isinstance(events[-1], TurnFinished)
    assert events[-1].message.content == "ok"
