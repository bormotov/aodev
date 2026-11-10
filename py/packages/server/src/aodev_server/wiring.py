"""Composition root: builds the stub graph the CLI runs against."""

from __future__ import annotations

from dataclasses import dataclass

from aodev_core.domain import AgentConfig
from aodev_core.loop import AgentLoop
from aodev_core.tools import StubTool, ToolRegistry
from aodev_inference import StubInferenceBackend
from aodev_store import InMemorySessionStore, StubMemory

DEFAULT_AGENT_ID = "agent-1"
DEFAULT_AGENT_NAME = "aodev"
DEFAULT_BACKEND_NAME = "stub"
DEFAULT_TOOL_NAME = "echo"


@dataclass(frozen=True, slots=True)
class StubGraph:
    """The wired loop, its agent configuration and the created session id."""

    loop: AgentLoop
    agent: AgentConfig
    session_id: str


async def build_stub_graph(
    *,
    system_prompt: str = "",
    max_steps: int = 8,
    backend_name: str = DEFAULT_BACKEND_NAME,
    session_id: str,
) -> StubGraph:
    """Build the default stub graph and create its session."""

    sessions = InMemorySessionStore()
    await sessions.create(session_id)
    loop = AgentLoop(
        backend=StubInferenceBackend(backend_name),
        sessions=sessions,
        memory=StubMemory(),
        tools=ToolRegistry([StubTool(DEFAULT_TOOL_NAME)]),
    )
    agent = AgentConfig(
        id=DEFAULT_AGENT_ID,
        name=DEFAULT_AGENT_NAME,
        system_prompt=system_prompt,
        max_steps=max_steps,
    )
    return StubGraph(loop=loop, agent=agent, session_id=session_id)
