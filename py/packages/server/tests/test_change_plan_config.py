import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.change_plans import DirectoryIdentity, RegisteredWorkspace
from aodev_core.domain import Agent, Project, Session, SkillContext
from aodev_server.change_plan_config import ChangePlanSettings, load_change_plan_settings
from aodev_server.config_validation import ConfigOptionError, validate_file_options
from aodev_server.errors import ConfigError
from aodev_server.managed_config import resolve_configuration
from aodev_server.projects import (
    register_project,
    resolve_project_workspace_roots,
    session_skill_context,
)
from aodev_server.system_config import build_system_config
from aodev_store.sqlite import SqliteSessionStore


def test_change_plan_config_precedence_and_revocation(tmp_path: Path) -> None:
    def settings(**kwargs) -> ChangePlanSettings:
        return load_change_plan_settings(resolve_configuration(data_dir=tmp_path, **kwargs).values)

    assert settings(environ={}) == ChangePlanSettings()
    parent = tmp_path / "workspaces"
    (tmp_path / "aodev.toml").write_text(
        f'[change_plans]\nworkspace_parent = "{parent}"\nglobal_proposer_ids = ["Agent"]\n'
    )
    agent = Agent("Agent", "Setup agent", change_plans_enabled=True)
    managed = settings(environ={})
    assert managed.workspace_parent == parent
    assert managed.allows_global_creation(agent)
    for replacement in (
        {"id": "agent"},
        {"archived": True},
        {"change_plans_enabled": False},
        {"workspace_id": "scoped"},
    ):
        assert not managed.allows_global_creation(replace(agent, **replacement))

    override = tmp_path / "host.toml"
    override.write_text('[change_plans]\nglobal_proposer_ids = ["Other"]\n')
    assert not settings(config_paths=[override], environ={}).allows_global_creation(agent)
    restored = settings(
        config_paths=[override], environ={"AODEV_CHANGE_PLANS_GLOBAL_PROPOSER_IDS": "Agent,Other"}
    )
    assert restored.allows_global_creation(agent)
    cleared = settings(
        environ={
            "AODEV_CHANGE_PLANS_GLOBAL_PROPOSER_IDS": "",
            "AODEV_CHANGE_PLANS_WORKSPACE_PARENT": "",
        }
    )
    assert cleared == ChangePlanSettings()
    assert not cleared.allows_global_creation(agent)
    assert all(
        option.key[0] != "change_plans"
        for option in build_system_config(
            resolve_configuration(data_dir=tmp_path, environ={})
        ).options
    )
    with pytest.raises(ConfigOptionError, match="unknown option"):
        validate_file_options({"change_plans": {"global_proposer_ids": ["someone"]}}, patch=True)


@pytest.mark.parametrize(
    "section",
    [
        {"workspace_parent": "relative"},
        {"workspace_parent": False},
        {"global_proposer_ids": "text"},
        {"global_proposer_ids": ["same", "same"]},
        {"global_proposer_ids": [" "]},
        [],
    ],
)
def test_change_plan_host_settings_reject_invalid_values(section: object) -> None:
    with pytest.raises(ConfigError, match="change_plans"):
        load_change_plan_settings({"change_plans": section})


def _identity(path: Path) -> DirectoryIdentity:
    info = path.stat()
    return DirectoryIdentity(info.st_dev, info.st_ino)


@pytest.mark.asyncio
async def test_registered_workspace_live_lookup_and_reopen(tmp_path: Path) -> None:
    db = tmp_path / "db" / "session.db"
    parent = (await asyncio.to_thread(tmp_path.resolve)) / "workspaces"
    root = parent / "created"
    project_dir = root / "project"
    project_dir.mkdir(parents=True)
    configured = {"configured-id": tmp_path / "configured"}
    store = SqliteSessionStore(db)
    assert await resolve_project_workspace_roots(store, configured, parent) == configured
    workspace = RegisteredWorkspace(
        "durable-id", "Created", "created", str(parent), _identity(parent), _identity(root)
    )
    assert await store.create_registered_workspace(workspace)
    roots = await resolve_project_workspace_roots(store, configured, parent)
    assert roots == {**configured, workspace.id: root}
    await register_project(store, Project("project", workspace.id, "Project", "project"), roots)
    session = Session("session", project_id="project")

    reopened = SqliteSessionStore(db)
    roots = await resolve_project_workspace_roots(reopened, configured, parent)
    context = await session_skill_context(reopened, session, SkillContext(), roots)
    assert context.workspace_id == workspace.id
    assert Path(context.project_root) == project_dir

    assert await resolve_project_workspace_roots(reopened, configured, None) == configured
    root.rename(root.with_name("old"))
    root.mkdir()
    assert await resolve_project_workspace_roots(reopened, configured, parent) == configured
    root.rmdir()
    root.symlink_to(root.with_name("old"), target_is_directory=True)
    assert await resolve_project_workspace_roots(reopened, configured, parent) == configured
