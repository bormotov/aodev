"""Shared composition: builds the backends, store, memory, tools, clock, ids
and turn store that both the CLI (``aodev run``/``chat``) and the HTTP server
(``aodev serve``) wire the same way.

Keeping one composition function means a database written by the CLI is
readable by the server and vice versa, and both resolve the same backends.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from aodev_core.domain import (
    AgentConfig,
    BackendConfig,
    Skill,
    SkillContext,
    ToolMode,
)
from aodev_core.integrations import IntegrationContribution, compose_integrations
from aodev_core.loop import AgentLoop
from aodev_core.memory import DEFAULT_MEMORY_DIGEST_BUDGET_BYTES, MemoryService
from aodev_core.memory_tools import MEMORY_SKILL_NAME, memory_tools_available
from aodev_core.protocols import (
    Clock,
    DocumentationSource,
    IdGenerator,
    InferenceBackend,
    Memory,
    SessionStore,
    Tool,
    ToolRegistry,
    TurnStore,
)
from aodev_core.repetition import DEFAULT_MIN_FRAGMENT_LENGTH, DEFAULT_REPEAT_COUNT
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.skill_refs import SkillRef, built_in_skill_path
from aodev_core.tools import LoadSkillTool
from aodev_core.tools import ToolRegistry as CoreToolRegistry

from aodev_server.config import LoadedBackends
from aodev_server.integrations import IntegrationProvider
from aodev_server.kanban_tools import BOARD_GUIDES
from aodev_server.linear import LINEAR_TOOL_NAMES
from aodev_server.mcp.runtime import McpTool
from aodev_server.skill_discovery import discover_built_in_skills, resolve_effective_agent
from aodev_server.tools import CombinedToolRegistry, EchoTool
from aodev_server.workspace import (
    CatTool,
    CdTool,
    CreateTool,
    EditTool,
    ExecTool,
    GrepTool,
    LsTool,
    PwdTool,
    ReadTool,
    ShellTool,
    Workspace,
    WriteTool,
)

DEFAULT_AGENT_ID = "agent-1"
DEFAULT_AGENT_NAME = "aodev"
ASKING_THE_USER_SKILL_NAME = "asking-the-user"
LINEAR_GUIDE_SKILL_NAME = "using-linear"
BLENDER_GUIDE_SKILL_NAME = "using-blender"
BLENDER_EXECUTION_TOOLS = frozenset({"execute_blender_code", "execute_blender_code_for_cli"})
DEFAULT_BACKEND_ID = "stub"
DEFAULT_TOOL_NAME = "echo"

# Built-in system guides offered on demand when the system information suite is
# callable in the turn. Each name resolves to a SKILL.md package under the
# configured built-in roots.
SYSTEM_GUIDE_SKILL_NAMES = (
    "understanding-aodev",
    "configuring-agents-and-skills",
    "working-with-projects-and-workspaces",
    "configuring-memory",
    "configuring-integrations-and-capabilities",
)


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
    memory: MemoryService
    clock: Clock
    ids: IdGenerator
    turn_store: TurnStore


def build_services(
    backends: LoadedBackends,
    store: SessionStore,
    memory: Memory,
    *,
    clock: Clock | None = None,
    ids: IdGenerator | None = None,
    turn_store: TurnStore | None = None,
    documentation: DocumentationSource | None = None,
) -> Services:
    """Build the shared service set from resolved backends and a session store.

    Entry points select the memory adapter and optionally load the packaged
    documentation source. The clock and ID generator default to the system
    clock and UUID4. Tools are built per turn by :func:`build_tools`.
    """
    clock = clock if clock is not None else SystemClock()
    return Services(
        backends=backends,
        store=store,
        memory=MemoryService(memory, clock=clock, documentation=documentation),
        clock=clock,
        ids=ids or Uuid4IdGenerator(),
        turn_store=turn_store,
    )


def build_tools(
    backend: InferenceBackend,
    workspace_root: Path | None = None,
    exec_enabled: bool = False,
    edit_enabled: bool = False,
    write_enabled: bool = False,
    initial_directory: Path | str | None = None,
    *,
    workspace: Workspace | None = None,
) -> CoreToolRegistry:
    """Build the tool registry for one turn, keyed by the backend's tool mode.

    Tool mode ``none`` receives an empty registry. Otherwise the registry
    carries ``echo`` plus the read-only workspace tools when a root is
    configured, ``edit`` when the operator has enabled editing and ``exec`` and
    ``shell`` when the operator has enabled execution.
    A fresh registry (and thus a fresh turn-local working directory) is
    returned on every call.
    """

    if backend.capabilities.tool_mode is ToolMode.none:
        return CoreToolRegistry()

    tools: list[Tool] = [EchoTool()]
    if workspace_root is not None:
        workspace = workspace or Workspace(workspace_root, initial_directory)
        tools.extend(
            [
                PwdTool(workspace),
                CdTool(workspace),
                LsTool(workspace),
                ReadTool(workspace),
                CatTool(workspace),
                GrepTool(workspace),
            ]
        )
        if edit_enabled:
            tools.append(EditTool(workspace))
        if write_enabled:
            tools.extend([CreateTool(workspace), WriteTool(workspace)])
        if exec_enabled:
            tools.extend([ExecTool(workspace), ShellTool(workspace)])
    return CoreToolRegistry(tools)


def inventory_tool_registry(
    backends: LoadedBackends,
    workspace_root: Path | None = None,
    exec_enabled: bool = False,
    edit_enabled: bool = False,
    write_enabled: bool = False,
) -> CoreToolRegistry:
    """Build the inventory tool snapshot for regular serve.

    Uses the default backend when it is usable and falls back to the first
    available backend, so an inert default ID does not block startup. With no
    usable backend at all the snapshot is empty.
    """

    backend = backends.backends.get(DEFAULT_BACKEND_ID)
    if backend is None:
        backend = next(iter(backends.backends.values()), None)
    if backend is None:
        return CoreToolRegistry()
    return build_tools(backend, workspace_root, exec_enabled, edit_enabled, write_enabled)


def _eligible_session_skill_grants(
    grants: tuple[str, ...], skills: tuple[Skill, ...], context: SkillContext
) -> tuple[str, ...]:
    """Keep granted references that resolve to a Skill visible in this context."""
    names = {skill.name.strip() for skill in skills}
    managed = {skill.id for skill in skills}
    eligible: list[str] = []
    for reference in grants:
        ref = SkillRef.parse(reference)
        if ref.managed_id is not None:
            match = ref.managed_id in managed
        elif ref.built_in:
            match = ref.name in names
        elif ref.workspace_id is not None:
            match = (
                ref.workspace_id == context.workspace_id
                and (ref.project_id is None or ref.project_id == context.project_id)
                and ref.name in names
            )
        else:
            match = ref.name in names
        if match and reference not in eligible:
            eligible.append(reference)
    return tuple(eligible)


def _blender_tools_available(
    agent: AgentConfig, contributions: Sequence[IntegrationContribution]
) -> bool:
    ceiling = agent.capability_ceiling

    def allowed(name: str) -> bool:
        return name not in agent.disabled_tools and (ceiling is None or name in ceiling)

    return allowed(LoadSkillTool.spec.name) and any(
        isinstance(entry.tool, McpTool)
        and entry.operation_key in BLENDER_EXECUTION_TOOLS
        and allowed(entry.tool.spec.name)
        for contribution in contributions
        for entry in contribution.tools
    )


async def resolve_turn_capabilities(
    agent: AgentConfig,
    context: SkillContext,
    backend: InferenceBackend,
    tools: ToolRegistry,
    integrations: IntegrationProvider | None,
    built_in_roots: tuple[Path, ...] = (),
    *,
    memory_tools_service: MemoryService | None = None,
    ask_user_eligible: bool = False,
    system_information_eligible: bool = False,
    board_tools: tuple[Tool, ...] = (),
    session_id: str | None = None,
) -> tuple[AgentConfig, ToolRegistry]:
    mode = backend.capabilities.tool_mode
    if mode is ToolMode.none and agent.captured_role_values is not None:
        return replace(agent, skills=(), skill_origins=()), tools
    built_in_skills = discover_built_in_skills(built_in_roots)
    agent = resolve_effective_agent(agent, context, built_in_skills=built_in_skills)
    agent = replace(
        agent,
        session_skill_grants=_eligible_session_skill_grants(
            agent.session_skill_grants, agent.skills, context
        ),
    )
    contributions: Sequence[IntegrationContribution] = ()
    if integrations is not None and mode is not ToolMode.none:
        if getattr(integrations, "supports_sessions", False):
            contributions = await integrations.contributions(
                agent.integration_ids, session_id=session_id
            )
        else:
            contributions = await integrations.contributions(agent.integration_ids)
        agent, tools = compose_integrations(agent, tools, contributions)
    automatic_guides = (
        (MEMORY_SKILL_NAME, memory_tools_available(agent.memory_tools, memory_tools_service, mode)),
        (ASKING_THE_USER_SKILL_NAME, ask_user_eligible),
        (BLENDER_GUIDE_SKILL_NAME, _blender_tools_available(agent, contributions)),
    )
    if mode is not ToolMode.none and not LINEAR_TOOL_NAMES.isdisjoint(
        spec.name for spec in tools.specs()
    ):
        automatic_guides += ((LINEAR_GUIDE_SKILL_NAME, True),)
    if system_information_eligible and mode is not ToolMode.none:
        automatic_guides += tuple((name, True) for name in SYSTEM_GUIDE_SKILL_NAMES)
    if board_tools and mode is not ToolMode.none:
        tools = CombinedToolRegistry(tools, board_tools)
        board_tool_names = {tool.spec.name for tool in board_tools}
        ceiling = agent.capability_ceiling
        automatic_guides += tuple(
            (name, tool_name in board_tool_names and (ceiling is None or tool_name in ceiling))
            for name, tool_name in BOARD_GUIDES.items()
        )
    for name, eligible in automatic_guides:
        if (
            agent.captured_role_values is not None
            and agent.captured_role_values.skills.get(built_in_skill_path(name)) is False
        ):
            continue
        if not eligible or any(skill.name.strip() == name for skill in agent.skills):
            continue
        guide = next((item for item in built_in_skills if item.skill.name == name), None)
        if guide is not None:
            agent = replace(
                agent,
                skills=(*agent.skills, guide.skill),
                skill_origins=(*agent.skill_origins, guide.origin),
            )
    return agent, tools


def build_loop(
    services: Services,
    backend_id: str = DEFAULT_BACKEND_ID,
    *,
    system_prompt: str = "",
    max_steps: int = 100,
    tools: ToolRegistry | None = None,
    workspace_root: Path | None = None,
    edit_enabled: bool = False,
    workspace_id: str | None = None,
    memory_digest_budget_bytes: int = DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    repetition_min_fragment_length: int = DEFAULT_MIN_FRAGMENT_LENGTH,
    repetition_repeat_count: int = DEFAULT_REPEAT_COUNT,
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
        workspace_id=workspace_id,
        memory_tools_service=services.memory,
        memory_digest_budget_bytes=memory_digest_budget_bytes,
        repetition_min_fragment_length=repetition_min_fragment_length,
        repetition_repeat_count=repetition_repeat_count,
    )
