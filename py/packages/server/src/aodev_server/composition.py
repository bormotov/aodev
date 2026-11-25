"""Shared composition: builds the backends, store, memory, tools, clock, ids
and turn store that both the CLI (``aodev run``/``chat``) and the HTTP server
(``aodev serve``) wire the same way.

Keeping one composition function means a database written by the CLI is
readable by the server and vice versa, and both resolve the same backends.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from aodev_core.domain import (
    DEFAULT_MEMORY_SCOPE,
    AgentConfig,
    BackendConfig,
    MemoryScope,
    ToolMode,
)
from aodev_core.loop import AgentLoop
from aodev_core.protocols import (
    Clock,
    IdGenerator,
    InferenceBackend,
    Memory,
    SessionStore,
    Tool,
    TurnStore,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.tools import ToolRegistry as CoreToolRegistry
from aodev_store import StubMemory

from aodev_server.config import LoadedBackends
from aodev_server.tools import EchoTool
from aodev_server.workspace import (
    CdTool,
    CreateTool,
    EditTool,
    ExecTool,
    GrepTool,
    LsTool,
    ReadTool,
    Workspace,
    WriteTool,
)

DEFAULT_AGENT_ID = "agent-1"
DEFAULT_AGENT_NAME = "aodev"
DEFAULT_BACKEND_ID = "stub"
DEFAULT_TOOL_NAME = "echo"


def backend_model_bindings(configs: Mapping[str, BackendConfig]) -> dict[str, str | None]:
    """Resolve each configured backend's model binding from its startup params.

    A backend that exposes no concrete model (the stub, or a provider that only
    reports a default) binds to ``None``, which means the backend's own default
    at generation time.
    """

    return {config_id: config.params.get("model") for config_id, config in configs.items()}


def inline_agent_config(
    backend_id: str,
    *,
    system_prompt: str = "",
    max_steps: int = 100,
    backend_models: Mapping[str, str | None] | None = None,
) -> AgentConfig:
    """Build the inline agent config for a new session, capturing the backend's
    configured model as the binding when one exists.

    CLI and HTTP composition share these defaults and the model-resolution rule
    while preserving their own input validation and output mapping.
    """

    model = backend_models.get(backend_id) if backend_models is not None else None
    return AgentConfig(
        id=DEFAULT_AGENT_ID,
        name=DEFAULT_AGENT_NAME,
        system_prompt=system_prompt,
        max_steps=max_steps,
        backend_id=backend_id,
        model=model,
    )


@dataclass(frozen=True, slots=True)
class Services:
    """All shared runtime pieces owned by one process."""

    backends: LoadedBackends
    store: SessionStore
    memory: Memory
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

    Memory, the clock and the id generator default to the stub, system and
    UUID4 implementations. The turn store defaults to an in-memory
    implementation when the session store is in-memory, otherwise a fresh
    in-memory turn store (the SQLite turn store is wired separately by the
    server/runtime layer). Tools are built per turn by :func:`build_tools`.
    """
    return Services(
        backends=backends,
        store=store,
        memory=StubMemory(),
        clock=clock or SystemClock(),
        ids=ids or Uuid4IdGenerator(),
        turn_store=turn_store,
    )


def build_tools(
    backend: InferenceBackend,
    workspace_root: Path | None = None,
    exec_enabled: bool = False,
    edit_enabled: bool = False,
    write_enabled: bool = False,
) -> CoreToolRegistry:
    """Build the tool registry for one turn, keyed by the backend's tool mode.

    Tool mode ``none`` receives an empty registry. Otherwise the registry
    carries ``echo`` plus the read-only workspace tools when a root is
    configured, ``edit`` when the operator has enabled editing and ``exec``
    when the operator has enabled execution. The two switches are independent.
    A fresh registry (and thus a fresh turn-local working directory) is
    returned on every call.
    """

    if backend.capabilities.tool_mode is ToolMode.none:
        return CoreToolRegistry()

    tools: list[Tool] = [EchoTool()]
    if workspace_root is not None:
        workspace = Workspace(workspace_root)
        tools.extend(
            [CdTool(workspace), LsTool(workspace), ReadTool(workspace), GrepTool(workspace)]
        )
        if edit_enabled:
            tools.append(EditTool(workspace))
        if write_enabled:
            tools.extend([CreateTool(workspace), WriteTool(workspace)])
        if exec_enabled:
            tools.append(ExecTool(workspace))
    return CoreToolRegistry(tools)


def build_loop(
    services: Services,
    backend_id: str = DEFAULT_BACKEND_ID,
    *,
    system_prompt: str = "",
    max_steps: int = 100,
    tools: CoreToolRegistry | None = None,
    workspace_root: Path | None = None,
    edit_enabled: bool = False,
    default_memory_scope: MemoryScope = DEFAULT_MEMORY_SCOPE,
) -> AgentLoop:
    """Build an :class:`aodev_core.loop.AgentLoop` over the shared services.

    Only advertises tools to backends that support tool calling. When ``tools``
    is not given, the registry is built once for this turn by :func:`build_tools`.
    """

    backend = services.backends.select(backend_id)
    if tools is None:
        tools = build_tools(backend, workspace_root, edit_enabled=edit_enabled)
    return AgentLoop(
        backend=backend,
        sessions=services.store,
        memory=services.memory,
        tools=tools,
        clock=services.clock,
        ids=services.ids,
        default_memory_scope=default_memory_scope,
    )
