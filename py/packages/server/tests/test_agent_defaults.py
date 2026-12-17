from pathlib import Path

import pytest
from aodev_core.agent_roles import (
    AccessScope,
    AgentRole,
    AgentRoleSettings,
    AgentSettingValues,
    ResolvedAgentSettings,
    RoleId,
)
from aodev_core.domain import Project, Skill
from aodev_server.agent_defaults import AgentDefaultsCatalog, AgentDefaultsUnavailable
from aodev_store import InMemorySessionStore


def define_skill(root: Path, name: str) -> None:
    directory = root / ".agents" / "skills" / name
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Test\n---\nBody\n")


def test_release_defaults_match_global_and_workspace_creation_forms(tmp_path: Path) -> None:
    built_in = tmp_path / "built-in"
    workspace = tmp_path / "workspace"
    project = workspace / "project"
    define_skill(built_in, "starter")
    define_skill(workspace, "workspace-guide")
    define_skill(project, "project-guide")
    projects = (Project("project", "workspace", "Project", str(project)),)
    managed = (
        Skill(id="sys-z", name="z", description="Test", body="Body"),
        Skill(id="sys-a", name="a", description="Test", body="Body"),
    )
    catalog = AgentDefaultsCatalog(
        InMemorySessionStore(),
        {"workspace": workspace},
        (built_in,),
        integration_ids=("linear", "sample"),
    )

    globally = catalog.values(None, managed, projects)
    assert globally.enabled("skills") == ("/a", "/z", "/!/starter")
    assert globally.enabled("integrations") == ("linear", "sample")
    assert globally.enabled("tools") == (
        "memory_read",
        "memory_add",
        "memory_update",
        "memory_delete",
    )
    assert globally.system_information is True
    assert globally.memory_save_on_events is True
    assert globally.access_scope == AccessScope.everywhere
    assert globally.delegation().executors == ()
    assert globally.delegation().max_active == 3
    assert globally.delegation().max_depth == 2

    scoped = catalog.values("workspace", managed, projects, strict=True)
    assert scoped.enabled("skills") == (
        "/a",
        "/z",
        "/!/starter",
        "/workspace/workspace-guide",
        "/workspace/project/project-guide",
    )
    assert scoped == catalog.values("workspace", managed[::-1], projects, strict=True)
    assert scoped.access_scope == AccessScope.workspace
    with pytest.raises(AgentDefaultsUnavailable):
        catalog.values("elsewhere", managed, projects, strict=True)


def test_new_defaults_preserve_unresolved_pins_and_order(tmp_path: Path) -> None:
    root = tmp_path / "built-in"
    define_skill(root, "new")
    defaults = AgentDefaultsCatalog(
        InMemorySessionStore(),
        {},
        (root,),
        ("new-integration",),
        memory_tools=False,
        system_information=False,
        memory_save_on_events=True,
    ).values(None, (), ())
    pins = AgentRoleSettings(
        overrides=AgentSettingValues(
            skills={"/workspace/missing": True},
            integrations={"old-integration": True},
        )
    )
    effective = ResolvedAgentSettings.capture(defaults, None, pins).effective
    assert effective.enabled("skills") == ("/!/new", "/workspace/missing")
    assert effective.enabled("integrations") == ("new-integration", "old-integration")
    assert effective.tools == {}
    assert effective.system_information is False
    assert effective.memory_save_on_events is True


def test_memory_save_default_can_be_opted_out_by_role_or_agent() -> None:
    defaults = AgentDefaultsCatalog(InMemorySessionStore(), {}).values(None, (), ())
    assert defaults.memory_save_on_events is True
    role = AgentRole(RoleId("role"), "Role", AgentSettingValues(memory_save_on_events=False))
    inherited = ResolvedAgentSettings.capture(
        defaults, role, AgentRoleSettings(role_id=role.id)
    ).effective
    assert inherited.memory_save_on_events is False
    agent_override = ResolvedAgentSettings.capture(
        defaults,
        role,
        AgentRoleSettings(
            role_id=role.id,
            overrides=AgentSettingValues(memory_save_on_events=True),
        ),
    ).effective
    assert agent_override.memory_save_on_events is True
    explicit_opt_out = ResolvedAgentSettings.capture(
        defaults,
        None,
        AgentRoleSettings(overrides=AgentSettingValues(memory_save_on_events=False)),
    ).effective
    assert explicit_opt_out.memory_save_on_events is False
