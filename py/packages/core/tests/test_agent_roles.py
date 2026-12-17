from dataclasses import replace

import pytest
from aodev_core.agent_roles import (
    AccessScope,
    AgentRole,
    AgentRoleSettings,
    AgentSettingValues,
    ResolvedAgentSettings,
    RoleId,
)


@pytest.mark.parametrize("key", ["name", "model", "system_prompt", "backend_id", "max_steps"])
def test_agent_identity_and_model_configuration_are_excluded(key: str) -> None:
    with pytest.raises(TypeError):
        AgentSettingValues().patch({key: "ignored"})


def test_resolution_keeps_matching_pins_until_reset() -> None:
    defaults = AgentSettingValues(
        tools={"memory_read": True, "memory_delete": True},
        delegation_max_depth=2,
        access_scope=AccessScope.everywhere,
    )
    role = AgentRole(
        RoleId("role-a"),
        " Developer ",
        AgentSettingValues(
            tools={"memory_delete": False},
            access_scope=AccessScope.workspace,
        ),
    )
    choices = AgentRoleSettings(role.id, AgentSettingValues(tools={"memory_delete": False}))
    initial = ResolvedAgentSettings.capture(defaults, role, choices)
    assert role.name == "Developer"
    assert initial.effective.tools == {"memory_read": True, "memory_delete": False}
    assert initial.effective.access_scope == AccessScope.workspace
    assert initial.effective.delegation_max_depth == 2

    changed_role = replace(role, overrides=AgentSettingValues(tools={"memory_delete": True}))
    changed = ResolvedAgentSettings.capture(defaults, changed_role, choices)
    assert changed.role_values.tools["memory_delete"] is True
    assert changed.effective.tools["memory_delete"] is False

    reset = replace(choices, overrides=choices.overrides.patch({"tools": {"memory_delete": None}}))
    assert (
        ResolvedAgentSettings.capture(defaults, changed_role, reset).effective.tools[
            "memory_delete"
        ]
        is True
    )
    assert reset.overrides.to_dict() == {}


def test_new_items_inherit_and_enabled_additions_append() -> None:
    old_defaults = AgentSettingValues(skills={"/a": True, "/b": True})
    choices = AgentRoleSettings(overrides=AgentSettingValues(skills={"/b": False, "/extra": True}))
    assert ResolvedAgentSettings.capture(old_defaults, None, choices).effective.enabled(
        "skills"
    ) == (
        "/a",
        "/extra",
    )
    new_defaults = old_defaults.patch({"skills": {"/c": True}})
    assert ResolvedAgentSettings.capture(new_defaults, None, choices).effective.enabled(
        "skills"
    ) == (
        "/a",
        "/c",
        "/extra",
    )


def test_memory_read_reset_follows_role_without_resetting_mutations() -> None:
    defaults = AgentSettingValues(tools={"memory_read": True, "memory_add": True})
    role = AgentRole(RoleId("role"), "Role", AgentSettingValues(tools={"memory_read": False}))
    settings = AgentRoleSettings(
        role.id, AgentSettingValues(tools={"memory_read": True, "memory_add": False})
    )
    assert ResolvedAgentSettings.capture(defaults, role, settings).effective.tools == {
        "memory_read": True,
        "memory_add": False,
    }
    reset = replace(settings, overrides=settings.overrides.patch({"tools": {"memory_read": None}}))
    assert ResolvedAgentSettings.capture(defaults, role, reset).effective.tools == {
        "memory_read": False,
        "memory_add": False,
    }
