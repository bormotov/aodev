"""Read live, read-only OpenCode Skills from explicit workspace/project roots."""

from __future__ import annotations

import hashlib
import os
from dataclasses import replace
from pathlib import Path

import yaml
from aodev_core.domain import Agent, AgentConfig, Skill, SkillContext
from aodev_core.skill_context import SkillCandidate, resolve_attached_skills
from loguru import logger

SKILL_DIRECTORIES_TRUSTED = True
MAX_SKILL_DEPTH = 6
_SOURCES = (".claude/skills", ".agents/skills", ".opencode/skills")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _parse(path: Path, fallback: str, skill_id: str) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8")
        if text.startswith("---\n"):
            _, frontmatter, body = text.split("---\n", 2)
            metadata = yaml.safe_load(frontmatter)
            if not isinstance(metadata, dict):
                return None
            body = body.lstrip("\r\n")
        else:
            metadata, body = {}, text
        name = metadata.get("name", fallback)
        description = metadata.get("description", "")
        if not isinstance(name, str) or not name.strip() or not isinstance(description, str):
            return None
        return Skill(skill_id, name.strip(), description, body)
    except (OSError, UnicodeError, ValueError, yaml.YAMLError):
        return None


def discover_skills(
    root: Path | None,
    *,
    origin: str,
    workspace_id: str | None = None,
    project_id: str | None = None,
) -> tuple[SkillCandidate, ...]:
    """Discover Skills under one already-selected scope, skipping unsafe files."""
    if root is None or not SKILL_DIRECTORIES_TRUSTED:
        return ()
    try:
        canonical = root.resolve(strict=True)
        if not canonical.is_dir():
            return ()
    except OSError:
        return ()
    winners: dict[str, SkillCandidate] = {}
    for source in _SOURCES:
        source_root = canonical / source
        try:
            source_canonical = source_root.resolve(strict=True)
            if not _inside(source_canonical, canonical) or not source_canonical.is_dir():
                continue
            paths: list[Path] = []
            for current, dirs, files in os.walk(source_canonical, followlinks=False):
                directory = Path(current)
                depth = len(directory.relative_to(source_canonical).parts)
                dirs[:] = sorted(
                    name
                    for name in dirs
                    if not name.startswith(".")
                    and name != "node_modules"
                    and not (directory / name).is_symlink()
                    and depth < MAX_SKILL_DEPTH
                )
                if depth == 0:
                    paths.extend(
                        directory / name
                        for name in files
                        if name.endswith(".md") and not name.startswith(".")
                    )
                if depth > 0 and "SKILL.md" in files:
                    paths.append(directory / "SKILL.md")
                    dirs.clear()
            for path in sorted(
                paths, key=lambda item: item.relative_to(source_canonical).as_posix()
            ):
                resolved = path.resolve(strict=True)
                if not _inside(resolved, source_canonical) or not resolved.is_file():
                    continue
                relative = path.relative_to(source_canonical)
                fallback = relative.stem if relative.name != "SKILL.md" else relative.parent.name
                identity = ":".join(
                    (
                        origin,
                        workspace_id or "",
                        project_id or "",
                        source,
                        relative.as_posix(),
                    )
                )
                skill_id = "disk-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
                skill = _parse(resolved, fallback, skill_id)
                if skill is not None:
                    logger.info(
                        "Disk Skill discovered path={!r} id={!r} name={!r} origin={!r} source={!r}",
                        str(resolved),
                        skill.id,
                        skill.name,
                        origin,
                        source,
                    )
                    winners[skill.name.strip()] = SkillCandidate(
                        skill, origin, workspace_id, project_id
                    )
        except OSError:
            continue
    return tuple(winners[name] for name in sorted(winners))


def resolve_effective_agent(agent: AgentConfig, context: SkillContext) -> AgentConfig:
    """Capture managed and disk definitions into one immutable turn value."""
    managed = tuple(SkillCandidate(skill, "global") for skill in agent.skills)
    candidates = (
        *managed,
        *discover_skills(
            Path(context.workspace_root) if context.workspace_root is not None else None,
            origin="workspace",
            workspace_id=context.workspace_id,
        ),
        *discover_skills(
            Path(context.project_root) if context.project_root is not None else None,
            origin="project",
            workspace_id=context.workspace_id,
            project_id=context.project_id,
        ),
    )
    durable = Agent(
        id=agent.id,
        name=agent.name,
        system_prompt=agent.system_prompt,
        max_steps=agent.max_steps,
        backend_id=agent.backend_id,
        model=agent.model,
        workspace_id=agent.workspace_id,
        skill_ids=tuple(skill.id for skill in agent.skills),
        skill_names=agent.skill_names,
    )
    effective = resolve_attached_skills(
        durable, context, tuple(candidates), managed_skill_ids=durable.skill_ids
    )
    return replace(
        agent,
        skills=tuple(item.skill for item in effective),
        skill_origins=tuple(item.origin for item in effective),
    )
