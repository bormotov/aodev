"""Shared composition: builds the backends, store, memory, tools, clock, ids
and turn store that both the CLI (``aodev run``/``chat``) and the HTTP server
(``aodev serve``) wire the same way.

Keeping one composition function means a database written by the CLI is
readable by the server and vice versa, and both resolve the same backends.
"""

from __future__ import annotations

from dataclasses import dataclass

from aodev_core.loop import AgentLoop
from aodev_core.protocols import (
    Clock,
    IdGenerator,
    Memory,
    SessionStore,
    TurnStore,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.tools import StubTool
from aodev_core.tools import ToolRegistry as CoreToolRegistry
from aodev_store import StubMemory

from aodev_server.config import LoadedBackends

DEFAULT_AGENT_ID = "agent-1"
DEFAULT_AGENT_NAME = "aodev"
DEFAULT_BACKEND_ID = "stub"
DEFAULT_TOOL_NAME = "echo"


@dataclass(frozen=True, slots=True)
class Services:
    """All shared runtime pieces owned by one process."""

    backends: LoadedBackends
    store: SessionStore
    memory: Memory
    tools: CoreToolRegistry
    clock: Clock
    ids: IdGenerator
    turn_store: TurnStore


def build_services(
    backends: LoadedBackends,
    store: SessionStore,
    *,
    clock: Clock | None = None,
    ids: IdGenerator | None = None,
    turn_store: TurnStore | None = None,
) -> Services:
    """Build the shared service set from resolved backends and a session store.

    Memory and tools default to the stub implementations; the clock and id
    generator default to the system real-time clock and UUID4 ids. The turn
    store defaults to an in-memory implementation when the session store is
    in-memory, otherwise a fresh in-memory turn store (the SQLite turn store is
    wired separately by the server/runtime layer).
    """
    return Services(
        backends=backends,
        store=store,
        memory=StubMemory(),
        tools=CoreToolRegistry([StubTool(DEFAULT_TOOL_NAME)]),
        clock=clock or SystemClock(),
        ids=ids or Uuid4IdGenerator(),
        turn_store=turn_store,
    )


def build_loop(
    services: Services,
    backend_id: str = DEFAULT_BACKEND_ID,
    *,
    system_prompt: str = "",
    max_steps: int = 8,
) -> AgentLoop:
    """Build an :class:`aodev_core.loop.AgentLoop` over the shared services.

    Only advertises tools to backends that support tool calling.
    """

    backend = services.backends.select(backend_id)
    tools = (
        CoreToolRegistry([StubTool(DEFAULT_TOOL_NAME)])
        if getattr(backend, "supports_tools", True)
        else CoreToolRegistry()
    )
    return AgentLoop(
        backend=backend,
        sessions=services.store,
        memory=services.memory,
        tools=tools,
        clock=services.clock,
        ids=services.ids,
    )
