"""Compose integration contributions through the existing turn interfaces."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from aodev_core.authors import TOOL_KIND, tool_author_id
from aodev_core.domain import AgentConfig, Author, Skill, ToolSpec
from aodev_core.protocols import Tool
from aodev_core.protocols import ToolRegistry as ToolRegistryProtocol
from aodev_core.tools import LoadSkillTool


@dataclass(frozen=True, slots=True)
class IntegrationSettings:
    """Durable overrides for one catalog entry."""

    endpoint: str
    skill_id: str | None = None
    credential: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class IntegrationTool:
    operation_key: str
    tool: Tool


@dataclass(frozen=True, slots=True)
class IntegrationContribution:
    id: str
    tools: tuple[IntegrationTool, ...]
    skill: Skill | None = None


class _IntegratedTools:
    def __init__(
        self, base: ToolRegistryProtocol, contributions: Sequence[IntegrationContribution]
    ) -> None:
        self._base = base
        self._entries: dict[str, tuple[Tool, Author]] = {}
        names = {spec.name for spec in base.specs()} | {LoadSkillTool.spec.name}
        for contribution in contributions:
            for entry in contribution.tools:
                name = entry.tool.spec.name
                if name in names:
                    raise ValueError(f"duplicate integration tool name: {name}")
                names.add(name)
                author = Author(
                    kind=TOOL_KIND,
                    id=tool_author_id("integration", contribution.id, entry.operation_key),
                )
                self._entries[name] = (entry.tool, author)

    def get(self, name: str) -> Tool:
        entry = self._entries.get(name)
        return self._base.get(name) if entry is None else entry[0]

    def author_for(self, name: str) -> Author:
        entry = self._entries.get(name)
        return self._base.author_for(name) if entry is None else entry[1]

    def specs(self) -> Sequence[ToolSpec]:
        return (*self._base.specs(), *(tool.spec for tool, _ in self._entries.values()))


def compose_integrations(
    agent: AgentConfig,
    tools: ToolRegistryProtocol,
    contributions: Sequence[IntegrationContribution],
) -> tuple[AgentConfig, ToolRegistryProtocol]:
    if not contributions:
        return agent, tools
    skills = list(agent.skills)
    origins = list(agent.skill_origins or ("global",) * len(skills))
    names = {skill.name.strip() for skill in skills}
    ids = {skill.id for skill in skills}
    for contribution in contributions:
        skill = contribution.skill
        if skill is not None and skill.id not in ids and skill.name.strip() not in names:
            skills.append(skill)
            origins.append("global")
            names.add(skill.name.strip())
            ids.add(skill.id)
    return (
        replace(agent, skills=tuple(skills), skill_origins=tuple(origins)),
        _IntegratedTools(tools, contributions),
    )
