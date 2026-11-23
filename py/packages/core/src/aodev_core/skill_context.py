"""Pure name-based Skill resolution for an explicit session context."""

from __future__ import annotations

from dataclasses import dataclass

from aodev_core.domain import Agent, EffectiveSkill, Skill, SkillContext


@dataclass(frozen=True, slots=True)
class SkillCandidate:
    skill: Skill
    origin: str
    workspace_id: str | None = None
    project_id: str | None = None

    def __post_init__(self) -> None:
        if self.origin not in {"global", "workspace", "project"}:
            raise ValueError("invalid Skill origin")
        if self.origin == "workspace" and self.workspace_id is None:
            raise ValueError("workspace Skills require a workspace identity")
        if self.origin == "project" and (self.workspace_id is None or self.project_id is None):
            raise ValueError("project Skills require workspace and project identities")


def agent_can_use_context(agent: Agent, context: SkillContext) -> bool:
    """Whether the active context is within a workspace-bound agent's scope."""
    return agent.workspace_id is None or agent.workspace_id == context.workspace_id


def visible_in_context(candidate: SkillCandidate, context: SkillContext) -> bool:
    if candidate.origin == "global":
        return True
    if context.workspace_id is None or candidate.workspace_id != context.workspace_id:
        return False
    if candidate.origin == "workspace":
        return True
    return context.project_id is not None and candidate.project_id == context.project_id


def agent_can_attach_candidate(agent: Agent, candidate: SkillCandidate) -> bool:
    """Whether a candidate can be attached across the agent's eligible contexts."""
    if candidate.origin == "global" or agent.workspace_id is None:
        return True
    return candidate.workspace_id == agent.workspace_id


def resolve_attached_skills(
    agent: Agent,
    context: SkillContext,
    candidates: tuple[SkillCandidate, ...],
    *,
    managed_skill_ids: tuple[str, ...] = (),
) -> tuple[EffectiveSkill, ...]:
    """Resolve explicit name attachments, preferring project, workspace, then global.

    Managed links contribute their current name and retain their original order.
    The resolver never exposes un-attached candidates and skips unresolved names.
    """
    disk_context_allowed = agent_can_use_context(agent, context)
    attached = list(agent.skill_names)
    by_id = {
        candidate.skill.id: candidate.skill
        for candidate in candidates
        if candidate.origin == "global"
    }
    for skill_id in managed_skill_ids:
        managed = by_id.get(skill_id)
        if managed is not None:
            attached.append(managed.name)
    selected: list[EffectiveSkill] = []
    seen: set[str] = set()
    rank = {"global": 0, "workspace": 1, "project": 2}
    for raw_name in attached:
        name = raw_name.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        matches = [
            item
            for item in candidates
            if item.skill.name.strip() == name
            and visible_in_context(item, context)
            and (disk_context_allowed or item.origin == "global")
        ]
        if not matches:
            continue
        winner = min(matches, key=lambda item: (-rank[item.origin], item.skill.id))
        selected.append(EffectiveSkill(winner.skill, winner.origin))
    return tuple(selected)
