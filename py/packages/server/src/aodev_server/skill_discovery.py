"""Read live Skills from explicit scopes and build startup catalog metadata."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import yaml
from aodev_core.domain import Agent, AgentConfig, Project, Skill, SkillContext, SkillProvenance
from aodev_core.skill_context import SkillCandidate, resolve_attached_skills
from aodev_core.skill_refs import SkillRef, built_in_skill_path
from loguru import logger

from aodev_server.skill_ids import stable_skill_id
from aodev_server.skill_markdown import split_skill_markdown

SKILL_DIRECTORIES_TRUSTED = True
MAX_SKILL_DEPTH = 6
_SOURCES = (".claude/skills", ".agents/skills", ".opencode/skills")


@dataclass(frozen=True, slots=True)
class DiskSkillMetadata:
    id: str
    name: str
    description: str
    origin: str
    scope_id: str | None
    scope_label: str
    source_layout: str
    file_path: str
    skill_ref: str | None = None
    provenance: SkillProvenance | None = None


@dataclass(frozen=True, slots=True)
class SkillSourceSummary:
    origin: str
    root: str
    location: str
    outcome: str
    candidates: int


@dataclass(frozen=True, slots=True)
class SkillDiscovery:
    candidates: tuple[SkillCandidate, ...]
    catalog: tuple[DiskSkillMetadata, ...]
    summaries: tuple[SkillSourceSummary, ...]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _disk_scope_id(origin: str, canonical_root: Path) -> str:
    identity = f"{origin}\0{canonical_root}"
    return "scope-" + hashlib.sha256(identity.encode()).hexdigest()[:24]


def _canonical_skill_root(root: Path) -> Path:
    try:
        return root.resolve()
    except (OSError, RuntimeError):
        return root.absolute()


def resolve_skill_context(
    workspace_root: Path | None, context: SkillContext | None = None
) -> SkillContext:
    """Use an explicit workspace ID or derive one from the configured root."""
    if context is not None and context.workspace_id is not None:
        return context
    if workspace_root is None:
        return SkillContext()
    canonical = workspace_root.resolve()
    return SkillContext(_disk_scope_id("workspace", canonical), str(canonical))


def _parse(path: Path, fallback: str, skill_id: str) -> tuple[Skill | None, bool]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning(
            "Disk Skill file unreadable path={!r} reason={!r}; check file read permission",
            str(path),
            str(exc),
        )
        return None, True
    except UnicodeError:
        return None, False
    try:
        frontmatter, body = split_skill_markdown(text)
        metadata = {} if frontmatter is None else yaml.safe_load(frontmatter)
        if not isinstance(metadata, dict):
            return None, False
        name = metadata.get("name", fallback)
        description = metadata.get("description", "")
        if not isinstance(name, str) or not name.strip() or not isinstance(description, str):
            return None, False
        return Skill(skill_id, name.strip(), description, body), False
    except (OSError, UnicodeError, ValueError, yaml.YAMLError):
        return None, False


def _installed_provenance(path: Path) -> SkillProvenance | None:
    """Read the reserved metadata written by the confirmed install flow."""
    try:
        payload = json.loads(
            (path.parent / ".aodev-skill-install.json").read_text(encoding="utf-8")
        )
        source_url, commit = payload.get("source_url"), payload.get("commit")
        if (
            isinstance(source_url, str)
            and source_url.startswith("https://github.com/")
            and isinstance(commit, str)
            and len(commit) == 40
            and all(char in "0123456789abcdef" for char in commit)
        ):
            return SkillProvenance(source_url, commit)
    except (OSError, UnicodeError, json.JSONDecodeError, AttributeError):
        pass
    return None


def discover_skill_sources(
    root: Path | None,
    *,
    origin: str,
    workspace_id: str | None = None,
    project_id: str | None = None,
    within: Path | None = None,
    summarize: bool = False,
) -> SkillDiscovery:
    """Walk one configured root once and retain all valid candidates and outcomes."""
    if root is None or not SKILL_DIRECTORIES_TRUSTED:
        return SkillDiscovery((), (), ())
    summaries: list[SkillSourceSummary] = []
    candidates: list[SkillCandidate] = []
    catalog: list[DiskSkillMetadata] = []
    try:
        canonical = root.resolve(strict=True)
        if not canonical.is_dir():
            raise NotADirectoryError
        if within is not None and not canonical.is_relative_to(within):
            return SkillDiscovery((), (), ())
    except FileNotFoundError as exc:
        canonical = root.absolute()
        if summarize:
            logger.warning(
                "Disk Skill catalog root missing origin={} root={!r} reason={!r}; skipping root",
                origin,
                str(canonical),
                str(exc),
            )
        for source in _SOURCES:
            location = canonical / source
            summaries.append(
                SkillSourceSummary(origin, str(canonical), str(location), "missing", 0)
            )
            if summarize:
                logger.info(
                    "Disk Skill source origin={} root={!r} location={!r} "
                    "outcome=missing candidates=0",
                    origin,
                    str(canonical),
                    str(location),
                )
        return SkillDiscovery((), (), tuple(summaries))
    except (OSError, RuntimeError) as exc:
        canonical = root.absolute()
        if summarize:
            logger.warning(
                "Disk Skill catalog root unavailable origin={} root={!r} reason={!r}; "
                "check the configured path and read/search permissions",
                origin,
                str(canonical),
                str(exc),
            )
        for source in _SOURCES:
            location = canonical / source
            summaries.append(
                SkillSourceSummary(origin, str(canonical), str(location), "unavailable", 0)
            )
            if summarize:
                logger.info(
                    "Disk Skill source origin={} root={!r} location={!r} "
                    "outcome=unavailable candidates=0",
                    origin,
                    str(canonical),
                    str(location),
                )
        return SkillDiscovery((), (), tuple(summaries))

    built_in = origin == "built-in"
    scope_id = None if built_in else _disk_scope_id(origin, canonical)
    scope_label = "Built-in" if built_in else canonical.name or "root"
    for source in _SOURCES:
        source_path = canonical / source
        count = 0
        outcome = "empty"
        try:
            source_root = source_path.resolve(strict=True)
        except FileNotFoundError:
            outcome = "missing"
            summaries.append(
                SkillSourceSummary(origin, str(canonical), str(source_path), outcome, 0)
            )
            if summarize:
                logger.info(
                    "Disk Skill source origin={} root={!r} location={!r} outcome={} candidates=0",
                    origin,
                    str(canonical),
                    str(source_path),
                    outcome,
                )
            continue
        except (OSError, RuntimeError) as exc:
            outcome = "unavailable"
            summaries.append(
                SkillSourceSummary(origin, str(canonical), str(source_path), outcome, 0)
            )
            if summarize:
                logger.warning(
                    "Disk Skill source unavailable origin={} root={!r} location={!r} reason={!r}; "
                    "check the configured path and read/search permissions",
                    origin,
                    str(canonical),
                    str(source_path),
                    str(exc),
                )
            continue
        if not _inside(source_root, canonical):
            outcome = "rejected"
        elif not source_root.is_dir():
            outcome = "rejected"
        else:
            paths: list[Path] = []
            traversal_errors: list[OSError] = []

            def onerror(error: OSError, errors: list[OSError] = traversal_errors) -> None:
                errors.append(error)

            for current, dirs, files in os.walk(source_root, followlinks=False, onerror=onerror):
                directory = Path(current)
                try:
                    depth = len(directory.relative_to(source_root).parts)
                except ValueError:
                    traversal_errors.append(OSError("directory escaped source root"))
                    dirs.clear()
                    continue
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

            if traversal_errors:
                error = traversal_errors[0]
                logger.warning(
                    "Disk Skill traversal incomplete origin={} root={!r} path={!r} "
                    "reason={!r} errors={}; check read/search permissions",
                    origin,
                    str(canonical),
                    error.filename or str(source_root),
                    error.strerror or str(error),
                    len(traversal_errors),
                )

            rejected_paths = False
            read_errors = False
            for path in sorted(paths, key=lambda item: item.relative_to(source_root).as_posix()):
                try:
                    resolved = path.resolve(strict=True)
                except (OSError, RuntimeError):
                    rejected_paths = True
                    continue
                if not _inside(resolved, source_root) or not resolved.is_file():
                    rejected_paths = True
                    continue
                relative = path.relative_to(source_root)
                fallback = relative.stem if relative.name != "SKILL.md" else relative.parent.name
                skill_id = stable_skill_id(
                    "discovered",
                    origin,
                    workspace_id,
                    project_id,
                    str(canonical),
                    source,
                    relative.as_posix(),
                )
                skill, read_error = _parse(resolved, fallback, skill_id)
                read_errors = read_errors or read_error
                if skill is None:
                    continue
                provenance = None
                if not built_in and relative.name == "SKILL.md":
                    provenance = _installed_provenance(resolved)
                if provenance is not None:
                    skill = replace(skill, provenance=provenance)
                candidate = SkillCandidate(
                    skill,
                    origin,
                    None if built_in else workspace_id or scope_id,
                    None if built_in else project_id or (scope_id if origin == "project" else None),
                )
                candidates.append(candidate)
                count += 1
                layout = "package" if relative.name == "SKILL.md" else "flat"
                catalog.append(
                    DiskSkillMetadata(
                        id=skill_id,
                        name=skill.name,
                        description=skill.description,
                        origin=origin,
                        scope_id=scope_id,
                        scope_label=scope_label,
                        source_layout=layout,
                        file_path=relative.as_posix(),
                        skill_ref=built_in_skill_path(skill.name) if built_in else None,
                        provenance=provenance,
                    )
                )
                logger.info(
                    "Disk Skill discovered path={!r} id={!r} name={!r} origin={!r} source={!r}",
                    str(resolved),
                    skill.id,
                    skill.name,
                    origin,
                    source,
                )
            outcome = (
                "partial"
                if traversal_errors or rejected_paths or read_errors
                else "populated"
                if count
                else "empty"
            )
        summaries.append(
            SkillSourceSummary(origin, str(canonical), str(source_path), outcome, count)
        )
        if summarize:
            logger.info(
                "Disk Skill source origin={} root={!r} location={!r} outcome={} candidates={}",
                origin,
                str(canonical),
                str(source_path),
                outcome,
                count,
            )
    return SkillDiscovery(tuple(candidates), tuple(catalog), tuple(summaries))


def discover_skills(
    root: Path | None,
    *,
    origin: str,
    workspace_id: str | None = None,
    project_id: str | None = None,
    within: Path | None = None,
) -> tuple[SkillCandidate, ...]:
    """Discover and project the per-name winners for live turn resolution."""
    if root is None or not SKILL_DIRECTORIES_TRUSTED:
        return ()
    discovered = discover_skill_sources(
        root, origin=origin, workspace_id=workspace_id, project_id=project_id, within=within
    )
    winners: dict[str, SkillCandidate] = {}
    for candidate in discovered.candidates:
        winners[candidate.skill.name.strip()] = candidate
    return tuple(winners[name] for name in sorted(winners))


def discover_built_in_skills(roots: tuple[Path, ...]) -> tuple[SkillCandidate, ...]:
    """Select the first configured root with a valid definition of each name."""
    winners: dict[str, SkillCandidate] = {}
    for root in dict.fromkeys(map(_canonical_skill_root, roots)):
        for candidate in discover_skills(root, origin="built-in"):
            winners.setdefault(candidate.skill.name, candidate)
    return tuple(winners.values())


def build_disk_skill_catalog(
    workspace_root: Path | None,
    *,
    workspace_roots: tuple[Path, ...] = (),
    project_roots: tuple[Path, ...] = (),
    built_in_roots: tuple[Path, ...] = (),
    stored_projects: tuple[Project, ...] = (),
    workspace_roots_by_id: Mapping[str, Path] | None = None,
    context: SkillContext | None = None,
) -> tuple[DiskSkillMetadata, ...]:
    """Build a stable metadata-only snapshot, deduplicated per role and root."""
    configured: list[tuple[str, Path]] = []
    if workspace_root is not None:
        configured.append(("workspace", workspace_root))
    configured.extend(("workspace", root) for root in workspace_roots)
    configured.extend(("project", root) for root in project_roots)
    configured.extend(("built-in", root) for root in built_in_roots)
    stored_scopes: dict[Path, list[tuple[str, str, str | None]]] = {}
    stored_workspace_ids: dict[Path, str] = {}
    for project in stored_projects:
        owner_root = (workspace_roots_by_id or {}).get(project.workspace_id)
        if owner_root is None or project.directory is None:
            continue
        try:
            owner = owner_root.resolve(strict=True)
            canonical = Path(project.directory).resolve(strict=True)
            if not owner.is_dir() or not canonical.is_dir() or not canonical.is_relative_to(owner):
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        stored_scopes.setdefault(canonical, []).append(
            (project.workspace_id, project.id, project.legacy_scope_id)
        )
        stored_workspace_ids[owner] = project.workspace_id
        configured.append(("project", canonical))
    roots = dict.fromkeys((origin, _canonical_skill_root(root)) for origin, root in configured)

    workspace_ids = {
        root: _disk_scope_id(origin, root) for origin, root in roots if origin == "workspace"
    }
    workspace_ids.update(
        {root: workspace_id for root, workspace_id in stored_workspace_ids.items()}
    )
    if context is not None and context.workspace_root is not None:
        explicit_workspace = Path(context.workspace_root).resolve()
        if explicit_workspace in workspace_ids and context.workspace_id is not None:
            workspace_ids[explicit_workspace] = context.workspace_id

    entries: list[DiskSkillMetadata] = []
    for origin, canonical in roots:
        result = discover_skill_sources(canonical, origin=origin, summarize=True)
        if origin == "built-in":
            entries.extend(result.catalog)
            continue
        workspace_id = workspace_ids.get(canonical)
        project_id = None
        if origin == "project":
            owner = max(
                (root for root in workspace_ids if _inside(canonical, root)),
                key=lambda root: len(root.parts),
                default=None,
            )
            workspace_id = workspace_ids.get(owner) if owner is not None else None
            project_id = _disk_scope_id(origin, canonical)
            if (
                context is not None
                and context.project_root is not None
                and Path(context.project_root).resolve() == canonical
            ):
                workspace_id = context.workspace_id
                project_id = context.project_id
        qualifications = [(workspace_id, project_id, None)]
        if origin == "project":
            qualifications.extend(stored_scopes.get(canonical, ()))
        for scoped_workspace, scoped_project, alias in qualifications:
            for item in result.catalog:
                if scoped_workspace is not None:
                    item = replace(
                        item,
                        id=stable_skill_id(
                            "catalog",
                            item.origin,
                            scoped_workspace,
                            scoped_project,
                            item.id,
                        ),
                        scope_id=scoped_project or scoped_workspace,
                        skill_ref=str(
                            SkillRef(item.name.strip(), scoped_workspace, scoped_project)
                        ),
                    )
                entries.append(item)
                if (
                    alias is not None
                    and scoped_workspace is not None
                    and scoped_project is not None
                ):
                    entries.append(
                        replace(
                            item,
                            id=stable_skill_id(
                                "catalog", item.origin, scoped_workspace, alias, item.id
                            ),
                            scope_id=alias,
                            skill_ref=str(SkillRef(item.name.strip(), scoped_workspace, alias)),
                        )
                    )
    return tuple(sorted(entries, key=lambda item: item.id))


def publish_workspace_catalog_entry(
    snapshot: tuple[DiskSkillMetadata, ...],
    *,
    workspace_root: Path,
    workspace_id: str,
    source: str,
    package_path: Path,
    replaced_id: str | None = None,
) -> tuple[DiskSkillMetadata, ...]:
    """Replace only the affected startup catalog row after an install commit."""
    canonical = workspace_root.resolve(strict=True)
    source_root = canonical / source
    relative = (package_path / "SKILL.md").relative_to(source_root).as_posix()
    source_id = stable_skill_id(
        "discovered", "workspace", None, None, str(canonical), source, relative
    )
    skill_id = stable_skill_id("catalog", "workspace", workspace_id, None, source_id)
    discovered = discover_skill_sources(canonical, origin="workspace").catalog
    installed = next((item for item in discovered if item.id == source_id), None)
    if installed is None:
        raise ValueError("the committed workspace Skill was not discoverable")
    installed = replace(
        installed,
        id=skill_id,
        scope_id=workspace_id,
        skill_ref=str(SkillRef(installed.name.strip(), workspace_id)),
    )
    replaced_catalog_id = (
        stable_skill_id("catalog", "workspace", workspace_id, None, replaced_id)
        if replaced_id is not None
        else None
    )
    preserved = tuple(
        item for item in snapshot if item.id not in {replaced_id, replaced_catalog_id, skill_id}
    )
    return tuple(sorted((*preserved, installed), key=lambda item: item.id))


def discover_context_skills(context: SkillContext) -> tuple[SkillCandidate, ...]:
    """Resolve live workspace and project Skill definitions for a session."""
    project_candidates = discover_skills(
        Path(context.project_root) if context.project_root is not None else None,
        origin="project",
        workspace_id=context.workspace_id,
        project_id=context.project_id,
        within=Path(context.workspace_root) if context.workspace_root is not None else None,
    )
    if context.project_alias_id is not None:
        project_candidates = (
            *project_candidates,
            *(replace(item, project_id=context.project_alias_id) for item in project_candidates),
        )
    return (
        *discover_skills(
            Path(context.workspace_root) if context.workspace_root is not None else None,
            origin="workspace",
            workspace_id=context.workspace_id,
        ),
        *project_candidates,
    )


def resolve_effective_agent(
    agent: AgentConfig,
    context: SkillContext,
    built_in_roots: tuple[Path, ...] = (),
    *,
    built_in_skills: tuple[SkillCandidate, ...] | None = None,
    context_skills: tuple[SkillCandidate, ...] | None = None,
) -> AgentConfig:
    """Capture managed and disk definitions into one immutable turn value."""
    if built_in_skills is None:
        built_in_skills = discover_built_in_skills(built_in_roots)
    if context_skills is None:
        context_skills = discover_context_skills(context)
    managed = tuple(SkillCandidate(skill, "global") for skill in agent.skills)
    candidates = (*managed, *context_skills, *built_in_skills)
    durable = replace(
        Agent.from_snapshot(agent),
        skill_ids=tuple(skill.id for skill in agent.skills),
    )
    effective = resolve_attached_skills(durable, context, candidates)
    return replace(
        agent,
        skills=tuple(item.skill for item in effective),
        skill_origins=tuple(item.origin for item in effective),
    )
