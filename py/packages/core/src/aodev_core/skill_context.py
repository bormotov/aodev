"""Pure Skill attachment resolution for an explicit session context."""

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
        if self.origin not in {"global", "workspace", "project", "built-in"}:
            raise ValueError("invalid Skill origin")
        if self.origin == "workspace" and self.workspace_id is None:
            raise ValueError("workspace Skills require a workspace identity")
        if self.origin == "project" and (self.workspace_id is None or self.project_id is None):
            raise ValueError("project Skills require workspace and project identities")


def agent_can_use_context(agent: Agent, context: SkillContext) -> bool:
    """Whether the active context is within a workspace-bound agent's scope."""
    return agent.is_eligible_in_workspace(context.workspace_id)


def visible_in_context(candidate: SkillCandidate, context: SkillContext) -> bool:
    if candidate.origin == "built-in":
        return True
    if candidate.origin == "global":
        return True
    if context.workspace_id is None or candidate.workspace_id != context.workspace_id:
        return False
    if candidate.origin == "workspace":
        return True
    return context.project_id is not None and candidate.project_id in {
        context.project_id,
        context.project_alias_id,
    }


def agent_can_attach_candidate(agent: Agent, candidate: SkillCandidate) -> bool:
    """Whether a candidate can be attached across the agent's eligible contexts."""
    if candidate.origin in {"global", "built-in"} or agent.workspace_id is None:
        return True
    return candidate.workspace_id == agent.workspace_id


def resolve_attached_skills(
    agent: Agent,
    context: SkillContext,
    candidates: tuple[SkillCandidate, ...],
) -> tuple[EffectiveSkill, ...]:
    """Resolve eligible attachments and choose the most local match per name."""
    disk_context_allowed = agent_can_use_context(agent, context)
    visible = tuple(
        candidate
        for candidate in candidates
        if visible_in_context(candidate, context)
        and (disk_context_allowed or candidate.origin in {"global", "built-in"})
    )
    attachments = agent.ordered_skill_attachments
    managed = {
        candidate.skill.id: candidate for candidate in visible if candidate.origin == "global"
    }
    exact_ids = {
        item.managed_id for item in attachments if item.managed_id and not item.legacy_managed
    }
    exact_only_ids = exact_ids - {item.managed_id for item in attachments if item.legacy_managed}
    legacy_by_name: dict[str, list[SkillCandidate]] = {}
    disk_by_ref: dict[tuple[str | None, str | None, str], list[SkillCandidate]] = {}
    for candidate in visible:
        name = candidate.skill.name.strip()
        if candidate.origin != "global":
            key = (candidate.workspace_id, candidate.project_id, name)
            disk_by_ref.setdefault(key, []).append(candidate)
        if candidate.origin != "global" or candidate.skill.id not in exact_only_ids:
            legacy_by_name.setdefault(name, []).append(candidate)

    rank = {"built-in": 0, "global": 1, "workspace": 2, "project": 3}
    winners: dict[str, SkillCandidate] = {}
    for item in attachments:
        if item.managed_id is not None:
            target = managed.get(item.managed_id)
            if target is None:
                continue
            name = target.skill.name.strip()
            matches = legacy_by_name.get(name, []) if item.legacy_managed else [target]
        else:
            assert item.ref is not None
            ref = item.ref
            name = ref.name
            if ref.legacy:
                matches = legacy_by_name.get(name, [])
            elif ref.built_in:
                matches = [
                    item
                    for item in disk_by_ref.get((None, None, name), [])
                    if item.origin == "built-in"
                ]
            else:
                matches = [
                    item
                    for item in disk_by_ref.get((ref.workspace_id, ref.project_id, name), [])
                    if item.origin != "built-in"
                ]
        if not matches:
            continue
        current = winners.get(name)
        pool = matches if current is None else [current, *matches]
        winners[name] = min(pool, key=lambda item: (-rank[item.origin], item.skill.id))
    return tuple(EffectiveSkill(item.skill, item.origin) for item in winners.values())
