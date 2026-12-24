from pathlib import Path
from unittest.mock import patch

import pytest
from aodev_core.agent_roles import AgentRole, AgentRoleSettings, RoleId
from aodev_core.catalog_order import CatalogCursorNotFound
from aodev_core.domain import Agent, Project, Skill
from aodev_store import InMemorySessionStore, SqliteSessionStore


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path):
    return (
        InMemorySessionStore()
        if request.param == "memory"
        else SqliteSessionStore(tmp_path / "store.db")
    )


async def test_name_order_scoped_catalogs(store):
    role = await store.create_role(AgentRole(RoleId("a"), "Role 10"))
    second = await store.create_role(AgentRole(RoleId("b"), "role 2"))
    await store.create_role(AgentRole(RoleId("c"), "ROLE 02", archived=True))
    assert (await store.list_roles(1, None, sort="name")).items == (second,)
    roles = await store.list_roles(10, None, sort="name", include_archived=True)
    assert [item.id for item in roles.items] == ["b", "c", "a"]

    for id_, name, workspace in (
        ("a", "Item 10", "local"),
        ("b", "item 2", None),
        ("c", "Alpha", "remote"),
    ):
        await store.create_agent(
            Agent(id_, name, workspace_id=workspace, role_settings=AgentRoleSettings(role.id))
        )
        await store.create_project(Project(id_, workspace or "local", name))
    await store.archive_agent("b")
    page = await store.list_agents(1, sort="name", workspace_id="local")
    assert [item.id for item in page.items] == ["b"] and page.items[0].archived
    page = await store.list_agents(1, page.cursor, sort="name", workspace_id="local")
    assert [item.id for item in page.items] == ["a"] and page.cursor is None
    references = await store.list_role_agents(role.id, 3, None, sort="name")
    assert [item.id for item in references.items] == ["c", "b", "a"]
    assert references.items[1].archived
    projects = await store.list_projects_page("local", 1, sort="name")
    assert [item.id for item in projects.items] == ["b"]
    assert (await store.list_projects_page("local", 1, projects.cursor, sort="name")).items[
        0
    ].id == "a"
    with pytest.raises(CatalogCursorNotFound):
        await store.list_projects_page("local", 1, "c", sort="name")
    await store.aclose()


async def test_skill_name_page(store):
    for id_, name in (("a", "Skill 10"), ("b", "Skill 2"), ("c", "skill 02")):
        await store.create_managed_skill(Skill(id_, name, "description", "body"))
    if isinstance(store, SqliteSessionStore):
        with patch.object(
            SqliteSessionStore, "_skill_from_row", wraps=store._skill_from_row
        ) as hydrate:
            page = await store.list_skills_page(1, sort="name")
            assert hydrate.call_count == 1
    else:
        page = await store.list_skills_page(1, sort="name")
    assert [item.id for item in page.items] == ["b"] and page.cursor == "b"
    page = await store.list_skills_page(2, page.cursor, sort="name")
    assert [item.id for item in page.items] == ["c", "a"] and page.cursor is None
    await store.aclose()
