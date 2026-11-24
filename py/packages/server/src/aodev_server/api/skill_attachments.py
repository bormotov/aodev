"""Translate between API paths and durable Skill attachments."""

from collections.abc import Mapping

from aodev_core.domain import Agent, Skill
from aodev_core.errors import SkillNotFound
from aodev_core.skill_refs import SkillAttachment, SkillRef, managed_skill_paths


class InvalidSkillAttachment(ValueError):
    pass


def attachment_path(
    attachment: SkillAttachment, managed: Mapping[str, Skill], paths: Mapping[str, str]
) -> str:
    if attachment.ref is not None:
        return str(attachment.ref)
    assert attachment.managed_id is not None
    if attachment.legacy_managed:
        skill = managed[attachment.managed_id]
        return str(SkillRef(skill.name.strip(), managed_id=skill.id, legacy=True))
    return paths[attachment.managed_id]


def resolve_skill_attachments(
    agent: Agent,
    skills: tuple[Skill, ...],
    refs: tuple[SkillRef, ...],
    disk_paths: set[str],
    workspace_id: str | None,
) -> Agent:
    managed = {skill.id: skill for skill in skills}
    paths = managed_skill_paths(skills)
    current = {
        attachment_path(item, managed, paths): item for item in agent.ordered_skill_attachments
    }
    managed_by_path = {path: skill_id for skill_id, path in paths.items()}
    attachments = []
    for ref in refs:
        path = str(ref)
        if ref.workspace_id is not None and workspace_id not in (None, ref.workspace_id):
            raise InvalidSkillAttachment("Skill reference is outside the agent workspace")
        if path in current:
            item = current[path]
        elif ref.legacy:
            raise InvalidSkillAttachment("Legacy selectors can only be retained or removed")
        elif path in disk_paths:
            item = SkillAttachment(ref=ref)
        elif path in managed_by_path:
            item = SkillAttachment(managed_id=managed_by_path[path])
        else:
            raise SkillNotFound(path)
        attachments.append(item)
    return agent.with_skill_attachments(tuple(attachments))


def replace_managed_attachments(agent: Agent, skill_ids: tuple[str, ...]) -> Agent:
    if agent.skill_ids == skill_ids:
        return agent
    attached = agent.ordered_skill_attachments
    by_id: dict[str, list[SkillAttachment]] = {}
    managed_positions = []
    for index, item in enumerate(attached):
        if item.managed_id is not None:
            managed_positions.append(index)
            by_id.setdefault(item.managed_id, []).append(item)
    replacements = [
        item
        for skill_id in skill_ids
        for item in by_id.get(skill_id, [SkillAttachment(managed_id=skill_id, legacy_managed=True)])
    ]
    if not managed_positions:
        return agent.with_skill_attachments((*attached, *replacements))
    last = managed_positions[-1]
    remaining = iter(replacements)
    result = []
    for index, item in enumerate(attached):
        replacement = item if item.managed_id is None else next(remaining, None)
        if replacement is not None:
            result.append(replacement)
        if index == last:
            result.extend(remaining)
    return agent.with_skill_attachments(tuple(result))
