"""Release defaults for the agent editor and configured turn capabilities."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from aodev_core.agent_roles import AccessScope, AgentSettingValues
from aodev_core.domain import MemoryPermission, MemoryToolName, Project, Skill
from aodev_core.protocols import ProjectStore, SkillStore
from aodev_core.skill_refs import managed_skill_paths

from aodev_server.api.skill_catalog import discover_catalog_skills
from aodev_server.mcp.service import McpIntegrationService


class AgentDefaultsUnavailable(RuntimeError):
    """A catalog could not be resolved for the agent's workspace binding."""


@dataclass(frozen=True, slots=True)
class AgentDefaultsCatalog:
    skills: SkillStore
    workspace_roots: Mapping[str, Path]
    built_in_roots: tuple[Path, ...] = ()
    integration_ids: tuple[str, ...] = ()
    tool_names: tuple[str, ...] = ()
    memory_tools: bool = True
    system_information: bool = True
    memory_save_on_events: bool = True
    mcp_service: McpIntegrationService | None = None

    async def read(
        self,
        workspace_id: str | None,
        *,
        strict: bool = False,
        managed: tuple[Skill, ...] | None = None,
    ) -> AgentSettingValues:
        if managed is None:
            managed = await self.skills.list_skills()
        projects = (
            await self.skills.list_projects()
            if workspace_id is not None and isinstance(self.skills, ProjectStore)
            else ()
        )
        values = await asyncio.to_thread(
            self.values, workspace_id, managed, projects, strict=strict
        )
        if self.mcp_service is None:
            return values
        mcp = await self.mcp_service.store.list_mcp_integrations()
        return values.patch({"integrations": dict.fromkeys((record.id for record in mcp), False)})

    def values(
        self,
        workspace_id: str | None,
        managed: tuple[Skill, ...],
        projects: tuple[Project, ...],
        *,
        strict: bool = False,
    ) -> AgentSettingValues:
        paths = managed_skill_paths(tuple(sorted(managed, key=lambda skill: skill.id)))
        workspace_root = self.workspace_roots.get(workspace_id) if workspace_id else None
        if strict and workspace_id is not None and workspace_root is None:
            raise AgentDefaultsUnavailable("Workspace Skill catalog is unavailable")
        entries = discover_catalog_skills(
            workspace_id,
            workspace_root,
            projects,
            built_in_roots=self.built_in_roots,
            strict=strict,
        )
        origin_order = {"built-in": 0, "workspace": 1, "project": 2}
        disk = tuple(
            entry.skill_ref
            for entry in sorted(
                entries, key=lambda entry: (origin_order[entry.origin.value], entry.id)
            )
        )
        tools = dict.fromkeys(
            (name for name in self.tool_names if name not in MemoryToolName), True
        )
        if self.memory_tools:
            tools.update(dict.fromkeys((tool.value for tool in MemoryPermission), True))
        return AgentSettingValues(
            skills=dict.fromkeys((*paths.values(), *disk), True),
            integrations=dict.fromkeys(self.integration_ids, True),
            tools=tools,
            system_information=self.system_information,
            change_plans=False,
            memory_save_on_events=self.memory_save_on_events,
            delegation_max_active=3,
            delegation_max_depth=2,
            access_scope=AccessScope.workspace
            if workspace_id is not None
            else AccessScope.everywhere,
        )
