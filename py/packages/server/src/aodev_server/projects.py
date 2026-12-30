"""Host-side workspace lookup and directory validation for stored projects."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from stat import S_ISDIR

from aodev_core.change_plans import DirectoryIdentity, RegisteredWorkspace
from aodev_core.domain import Project, Session, SkillContext
from aodev_core.errors import ProjectConflict, StorageError
from aodev_core.protocols import ProjectStore, RegisteredWorkspaceStore, SessionStore

from aodev_server.skill_discovery import _disk_scope_id, resolve_skill_context


def project_workspace_roots(
    default: SkillContext, additional_roots: tuple[Path, ...] = ()
) -> dict[str, Path]:
    """Map the host's configured workspace identities to their canonical roots."""
    roots: dict[str, Path] = {}
    if default.workspace_id is not None and default.workspace_root is not None:
        try:
            roots[default.workspace_id] = Path(default.workspace_root).resolve()
        except (OSError, RuntimeError):
            pass

    for path in additional_roots:
        try:
            context = resolve_skill_context(path)
        except (OSError, RuntimeError):
            continue
        assert context.workspace_id is not None and context.workspace_root is not None
        root = Path(context.workspace_root)
        if root not in roots.values():
            roots.setdefault(context.workspace_id, root)
    return roots


def _directory_identity(path: Path) -> DirectoryIdentity | None:
    info = path.stat(follow_symlinks=False)
    if not S_ISDIR(info.st_mode):
        return None
    return DirectoryIdentity(info.st_dev, info.st_ino)


def registered_workspace_roots(
    parent: Path, workspaces: tuple[RegisteredWorkspace, ...]
) -> dict[str, Path]:
    try:
        if parent.resolve(strict=True) != parent:
            return {}
        identity = _directory_identity(parent)
        if identity is None:
            return {}
    except (OSError, RuntimeError):
        return {}
    roots: dict[str, Path] = {}
    for workspace in workspaces:
        if workspace.parent_path != str(parent) or workspace.parent_identity != identity:
            continue
        root = parent / workspace.directory
        try:
            if root.resolve(strict=True) == root and (
                _directory_identity(root) == workspace.directory_identity
                and os.access(root, os.R_OK | os.X_OK)
            ):
                roots[workspace.id] = root
        except (OSError, RuntimeError):
            continue
    return roots


async def resolve_project_workspace_roots(
    store: SessionStore, configured: Mapping[str, Path], workspace_parent: Path | None
) -> Mapping[str, Path]:
    """Add available durable roots without changing configured workspace identities."""
    if workspace_parent is None or not isinstance(store, RegisteredWorkspaceStore):
        return configured
    registered = await store.list_registered_workspaces()
    roots = await asyncio.to_thread(registered_workspace_roots, workspace_parent, registered)
    return {**roots, **configured}


def _available_workspace(root: Path) -> bool:
    try:
        return root.resolve(strict=True) == root and root.is_dir()
    except (OSError, RuntimeError):
        return False


def resolve_project_directory(
    directory: str, workspace_root: Path, *, relative_only: bool = False
) -> Path:
    # Relative registrations are resolved from the workspace, independent of cwd.
    path = Path(directory)
    if relative_only and path.is_absolute():
        raise ValueError("project directory must be relative to its workspace")
    try:
        canonical = (workspace_root / path).resolve(strict=True)
        if (
            canonical.is_relative_to(workspace_root)
            and canonical.is_dir()
            and os.access(canonical, os.R_OK | os.X_OK)
        ):
            return canonical
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError(
        "project directory must be an existing, accessible directory inside its workspace"
    )


async def register_project(
    store: ProjectStore, project: Project, workspace_roots: Mapping[str, Path]
) -> Project:
    """Validate a host project registration before persisting it."""
    root = workspace_roots.get(project.workspace_id)
    if root is None or not _available_workspace(root):
        raise ValueError("project workspace is unknown or unavailable")
    if project.directory is not None:
        project = replace(
            project, directory=str(resolve_project_directory(project.directory, root))
        )
    return await store.create_project(project)


async def bind_legacy_project_scopes(
    store: ProjectStore,
    projects: tuple[Project, ...],
    workspace_roots: Mapping[str, Path],
    configured_project_roots: tuple[Path, ...],
) -> tuple[Project, ...]:
    """Persist one matching configured legacy scope on its owning project."""
    roots: list[Path] = []
    for root in configured_project_roots:
        try:
            roots.append(root.resolve(strict=True))
        except (OSError, RuntimeError):
            continue
    updated: list[Project] = []
    for project in projects:
        if project.legacy_scope_id is not None or project.directory is None:
            updated.append(project)
            continue
        try:
            canonical = await asyncio.to_thread(Path(project.directory).resolve, strict=True)
        except (OSError, RuntimeError):
            updated.append(project)
            continue
        owner = max(
            (root for root in workspace_roots.values() if canonical.is_relative_to(root)),
            key=lambda root: len(root.parts),
            default=None,
        )
        matching = owner is not None and owner == workspace_roots.get(project.workspace_id)
        legacy = next((root for root in roots if root == canonical), None) if matching else None
        if legacy is None:
            updated.append(project)
            continue
        alias = _disk_scope_id("project", legacy)
        try:
            project = await store.bind_project_legacy_scope(project.id, alias)
        except ProjectConflict:
            # One legacy reference can belong to only one stored project.
            pass
        updated.append(project)
    return tuple(updated)


async def session_skill_context(
    store: SessionStore,
    session: Session,
    default: SkillContext,
    workspace_roots: Mapping[str, Path],
) -> SkillContext:
    """Choose the Skill layers from the session's durable project membership."""
    if session.project_id is None:
        return SkillContext(default.workspace_id, default.workspace_root)
    if not isinstance(store, ProjectStore):
        raise StorageError("the session store cannot resolve its project")
    project = await store.get_project(session.project_id)
    return project_skill_context(project, workspace_roots)


def project_skill_context(project: Project, workspace_roots: Mapping[str, Path]) -> SkillContext:
    workspace_root = workspace_roots.get(project.workspace_id)
    if workspace_root is None or not _available_workspace(workspace_root):
        return SkillContext()

    project_root = None
    if project.directory is not None:
        try:
            project_root = str(resolve_project_directory(project.directory, workspace_root))
        except ValueError:
            # The association survives a missing or ineligible disk directory.
            pass
    return SkillContext(
        project.workspace_id,
        str(workspace_root),
        project.id,
        project_root,
        project.legacy_scope_id,
    )
