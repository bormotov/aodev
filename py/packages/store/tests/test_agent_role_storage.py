import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.agent_roles import AgentRole, AgentRoleSettings, AgentSettingValues, RoleId
from aodev_core.domain import Agent
from aodev_core.errors import AgentNotFound, RoleArchived, RoleInUse, RoleNameConflict
from aodev_store import InMemorySessionStore, SqliteSessionStore


@pytest.fixture(params=("sqlite", "memory"))
def role_store(request: pytest.FixtureRequest, tmp_path: Path):
    if request.param == "memory":
        return InMemorySessionStore()
    return SqliteSessionStore(tmp_path / "sessions.db")


async def test_assign_and_archive_race(role_store) -> None:
    role = await role_store.create_role(AgentRole(RoleId("role"), "Role"))
    agent = Agent(id="agent", name="Agent", role_settings=AgentRoleSettings(role.id))
    results = await asyncio.gather(
        role_store.create_agent(agent), role_store.archive_role(role.id), return_exceptions=True
    )
    assigned, archived = results
    if isinstance(assigned, Agent):
        assert isinstance(archived, RoleInUse)
        assert (await role_store.list_role_agents(role.id, 50, None)).items[0].id == agent.id
        assert not (await role_store.get_role(role.id)).archived
    else:
        assert isinstance(assigned, RoleArchived)
        assert archived.archived
        assert (await role_store.list_role_agents(role.id, 50, None)).items == ()


async def test_cross_workspace_archived_references_and_independent_duplicate(role_store) -> None:
    role = await role_store.create_role(
        AgentRole(
            RoleId("role"),
            "Shared",
            AgentSettingValues(tools={"memory_read": False}),
        )
    )
    for suffix in ("a", "b"):
        await role_store.create_agent(
            Agent(
                id=f"agent-{suffix}",
                name=f"Agent {suffix}",
                workspace_id=f"workspace-{suffix}",
                role_settings=AgentRoleSettings(role.id),
            )
        )
    with pytest.raises(AgentNotFound):
        await role_store.create_for_agent("agent-a", workspace_id="workspace-b")
    await role_store.archive_agent("agent-b")
    assert (await role_store.list_agents(workspace_id="workspace-a")).items[0].id == "agent-a"
    page = await role_store.list_role_agents(role.id, 1, None)
    assert page.items[0].workspace_id == "workspace-a" and page.cursor == "agent-a"
    page = await role_store.list_role_agents(role.id, 1, page.cursor)
    assert page.items[0].workspace_id == "workspace-b" and page.items[0].archived
    with pytest.raises(RoleInUse):
        await role_store.archive_role(role.id)

    duplicate = await role_store.duplicate_role(role.id, RoleId("copy"), "Copy")
    assert duplicate.overrides == role.overrides
    assert (await role_store.list_role_agents(duplicate.id, 50, None)).items == ()
    await role_store.patch_role(
        duplicate.id, lambda current: replace(current, overrides=AgentSettingValues())
    )
    assert (await role_store.get_role(role.id)).overrides.tools == {"memory_read": False}


async def test_active_names_and_restore_conflict(role_store) -> None:
    role = await role_store.create_role(AgentRole(RoleId("a"), " Tester "))
    with pytest.raises(RoleNameConflict):
        await role_store.create_role(AgentRole(RoleId("b"), "Tester"))
    await role_store.create_role(AgentRole(RoleId("c"), "tester"))
    await role_store.archive_role(role.id)
    await role_store.duplicate_role(role.id, RoleId("b"), "Tester")
    with pytest.raises(RoleNameConflict):
        await role_store.restore_role(role.id)
    assert (await role_store.get_role(role.id)).archived
    with pytest.raises(RoleArchived):
        await role_store.patch_role(role.id, lambda current: replace(current, name="Other"))
    restored = await role_store.restore_role(role.id, "Other")
    assert restored.id == role.id and restored.name == "Other" and not restored.archived
