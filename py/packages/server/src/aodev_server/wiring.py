"""Composition root: builds the agent loop from a resolved backend configuration."""

from __future__ import annotations

from dataclasses import dataclass

from aodev_core.domain import AgentConfig
from aodev_core.loop import AgentLoop
from aodev_core.tools import StubTool, ToolRegistry
from aodev_store import InMemorySessionStore, StubMemory

DEFAULT_AGENT_ID = "agent-1"
DEFAULT_AGENT_NAME = "aodev"
DEFAULT_BACKEND_ID = "stub"
DEFAULT_TOOL_NAME = "echo"


@dataclass(frozen=True, slots=True)
class Graph:
    """The wired loop, its agent configuration and the created session id."""

    loop: AgentLoop
    agent: AgentConfig
    session_id: str


async def build_graph(
    backends,
    backend_id: str = DEFAULT_BACKEND_ID,
    *,
    system_prompt: str = "",
    max_steps: int = 8,
    session_id: str,
) -> Graph:
    """Build the agent graph from a resolved backend configuration.

    Creates the session and wires the loop with the selected backend.
    """

    sessions = InMemorySessionStore()
    await sessions.create(session_id)
    backend = backends.select(backend_id)
    # Only advertise tools to backends that can use them. Backends that do not
    # support tool calling reject any request carrying tool specs.
    tools = (
        ToolRegistry([StubTool(DEFAULT_TOOL_NAME)])
        if getattr(backend, "supports_tools", True)
        else ToolRegistry()
    )
    loop = AgentLoop(
        backend=backend,
        sessions=sessions,
        memory=StubMemory(),
        tools=tools,
    )
    agent = AgentConfig(
        id=DEFAULT_AGENT_ID,
        name=DEFAULT_AGENT_NAME,
        system_prompt=system_prompt,
        max_steps=max_steps,
        backend_id=backend_id,
    )
    return Graph(loop=loop, agent=agent, session_id=session_id)
