from pathlib import Path

import pytest
from aodev_core.domain import Project, SkillContext
from aodev_server.projects import (
    bind_legacy_project_scopes,
    project_workspace_roots,
    register_project,
)
from aodev_server.skill_discovery import _disk_scope_id, resolve_skill_context
from aodev_store import InMemorySessionStore


async def test_register_project_resolves_relative_directory_and_accepts_no_directory(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    directory = workspace / "plain-directory"
    directory.mkdir(parents=True)
    extra = tmp_path / "extra"
    extra.mkdir()
    default = SkillContext("explicit-workspace", str(workspace))
    roots = project_workspace_roots(default, (workspace, extra))
    extra_id = resolve_skill_context(extra).workspace_id
    assert roots == {"explicit-workspace": workspace.resolve(), extra_id: extra.resolve()}

    store = InMemorySessionStore()
    registered = await register_project(
        store, Project("plain", "explicit-workspace", "Plain", directory.name), roots
    )
    assert registered.directory == str(directory.resolve())

    assert extra_id is not None
    directoryless = Project("label", extra_id, "Label")
    assert await register_project(store, directoryless, roots) == directoryless
    assert await store.get_project(registered.id) == registered


async def test_register_project_rejects_invalid_workspace_and_directory(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (workspace / "escape").symlink_to(outside, target_is_directory=True)
    (workspace / "file").touch()
    roots = project_workspace_roots(SkillContext("workspace", str(workspace)))
    store = InMemorySessionStore()

    for directory in ("missing", "file", "escape", str(outside)):
        with pytest.raises(ValueError, match="inside its workspace"):
            await register_project(
                store, Project("project", "workspace", "Project", directory), roots
            )
    with pytest.raises(ValueError, match="workspace is unknown"):
        await register_project(store, Project("project", "unknown", "Unknown"), roots)
    assert await store.list_projects() == ()


async def test_legacy_scope_binds_once_to_deepest_matching_workspace(tmp_path: Path) -> None:
    outer = tmp_path / "outer"
    nested = outer / "nested"
    project_dir = nested / "project"
    project_dir.mkdir(parents=True)
    roots = project_workspace_roots(SkillContext("outer-id", str(outer)), (nested,))
    nested_id = resolve_skill_context(nested).workspace_id
    assert nested_id is not None
    store = InMemorySessionStore()
    project = Project("project-id", nested_id, "Project", str(project_dir))
    other = Project("other-id", "outer-id", "Other", str(project_dir))
    await store.create_project(project)
    await store.create_project(other)

    configured = await bind_legacy_project_scopes(store, (project, other), roots, (project_dir,))
    assert configured[0].legacy_scope_id == _disk_scope_id("project", project_dir.resolve())
    assert configured[1].legacy_scope_id is None
    again = await bind_legacy_project_scopes(store, configured, roots, (project_dir,))
    assert again == configured
