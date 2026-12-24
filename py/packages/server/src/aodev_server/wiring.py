"""Composition root: builds the agent loop from a resolved backend configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aodev_core.domain import AgentConfig, SkillContext
from aodev_core.loop import AgentLoop
from aodev_core.memory import DEFAULT_MEMORY_DIGEST_BUDGET_BYTES
from aodev_core.protocols import AgentRoleStore, DocumentationSource, Memory, SkillStore
from aodev_core.repetition import DEFAULT_MIN_FRAGMENT_LENGTH, DEFAULT_REPEAT_COUNT
from aodev_store import StubMemory
from loguru import logger

from aodev_server.agent_defaults import AgentDefaultsCatalog, AgentDefaultsUnavailable
from aodev_server.agent_role_settings import (
    active_turn_role_ids,
    capture_turn_role_settings,
    migrate_role_settings,
    resolve_session_roles,
)
from aodev_server.composition import (
    backend_model_bindings,
    build_loop,
    build_services,
    build_tools,
    inline_agent_config,
    resolve_turn_capabilities,
)
from aodev_server.integrations import configured_integrations
from aodev_server.kanban_tools import board_tools_for_turn
from aodev_server.projects import (
    project_workspace_roots,
    resolve_project_workspace_roots,
    session_skill_context,
)
from aodev_server.skill_discovery import resolve_skill_context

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
    skill_context: SkillContext = SkillContext()
    project_id: str | None = None
    turn_agent: AgentConfig | None = None
    turn_role_ids: tuple[str, ...] = ()
    backend_model: str | None = None


async def build_graph(
    backends,
    store,
    backend_id: str = DEFAULT_BACKEND_ID,
    *,
    system_prompt: str = "",
    max_steps: int | None = None,
    session_id: str | None = None,
    title: str | None = None,
    workspace_root: Path | None = None,
    exec_enabled: bool = False,
    edit_enabled: bool = False,
    write_enabled: bool = False,
    skill_context: SkillContext | None = None,
    skill_workspace_roots: tuple[Path, ...] = (),
    registered_workspace_parent: Path | None = None,
    built_in_roots: tuple[Path, ...] = (),
    memory: Memory | None = None,
    documentation: DocumentationSource | None = None,
    memory_digest_budget_bytes: int = DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    memory_save_on_events: bool = True,
    repetition_min_fragment_length: int = DEFAULT_MIN_FRAGMENT_LENGTH,
    repetition_repeat_count: int = DEFAULT_REPEAT_COUNT,
) -> Graph:
    """Build the agent graph from a resolved backend configuration.

    Wires the loop with the supplied session store. When ``session_id`` is
    given the stored session is continued (its current referenced agent is
    resolved); otherwise a new session is created with a durable agent
    reference. The tool registry is built once for this turn from
    ``build_tools`` so the backend's declared tool mode and the configured
    workspace root drive which tools are advertised.
    """

    services = build_services(
        backends,
        store,
        memory if memory is not None else StubMemory(),
        documentation=documentation,
    )
    backend = backends.select(backend_id)
    default = resolve_skill_context(workspace_root, skill_context)
    backend_models = backend_model_bindings({config.id: config for config in backends.configs})
    workspace_roots = await resolve_project_workspace_roots(
        store, project_workspace_roots(default, skill_workspace_roots), registered_workspace_parent
    )
    integrations = configured_integrations(store)
    role_catalog = None
    if isinstance(store, SkillStore):
        role_catalog = AgentDefaultsCatalog(
            skills=store,
            workspace_roots=workspace_roots,
            built_in_roots=built_in_roots,
            integration_ids=integrations.ids if integrations is not None else (),
            memory_save_on_events=memory_save_on_events,
        )
        try:
            await migrate_role_settings(store, role_catalog)
        except (AgentDefaultsUnavailable, OSError, ValueError) as exc:
            logger.warning("Agent role migration deferred ({})", type(exc).__name__)
    if session_id is not None:
        session = await store.get(session_id)
        stored_agent = session.agent
        if stored_agent is None:
            agent = AgentConfig(
                id=DEFAULT_AGENT_ID,
                name=DEFAULT_AGENT_NAME,
                system_prompt=system_prompt,
                max_steps=100 if max_steps is None else max_steps,
                backend_id=backend_id,
            )
        else:
            agent = stored_agent.for_turn(backend_id=backend_id, max_steps=max_steps)
    else:
        agent = inline_agent_config(
            backend_id,
            system_prompt=system_prompt,
            max_steps=100 if max_steps is None else max_steps,
            backend_models=backend_models,
        )
        session = await store.create(agent, title=title)
    context = await session_skill_context(store, session, default, workspace_roots)
    tools = build_tools(
        backend,
        workspace_root,
        exec_enabled,
        edit_enabled,
        write_enabled,
        initial_directory=context.project_root,
    )
    session_roles = ()
    if role_catalog is not None:
        session_roles = (
            await resolve_session_roles(store, session.selected_role_ids)
            if isinstance(store, AgentRoleStore)
            else ()
        )
        agent = await capture_turn_role_settings(agent, role_catalog, session_roles=session_roles)
    turn_agent, tools = await resolve_turn_capabilities(
        agent,
        context,
        backend,
        tools,
        integrations,
        built_in_roots,
        memory_tools_service=services.memory,
        board_tools=await board_tools_for_turn(
            store, session, backend.capabilities.tool_mode, agent.id
        ),
    )
    loop = build_loop(
        services,
        backend_id,
        tools=tools,
        system_prompt=system_prompt,
        max_steps=max_steps,
        workspace_id=default.workspace_id,
        memory_digest_budget_bytes=memory_digest_budget_bytes,
        repetition_min_fragment_length=repetition_min_fragment_length,
        repetition_repeat_count=repetition_repeat_count,
    )
    return Graph(
        loop=loop,
        agent=agent,
        session_id=session.id,
        skill_context=context,
        project_id=session.project_id,
        turn_agent=turn_agent,
        turn_role_ids=active_turn_role_ids(turn_agent, session_roles),
        backend_model=backend_models.get(backend_id),
    )
