from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.domain import (
    Agent,
    MemoryInput,
    MemoryScope,
    MemoryScopeKind,
    Project,
    Skill,
    SkillContext,
)
from aodev_core.memory import MemoryService
from aodev_server.system_info import (
    SystemInspectionReader,
    build_inspection_scope,
)
from aodev_store.memory_sqlite import SqliteMemoryStore
from aodev_store.sessions import InMemorySessionStore

pytestmark = pytest.mark.asyncio


def _write_skill(root: Path, name: str, description: str) -> None:
    path = root / ".agents" / "skills" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\nBody for {name}.\n",
        encoding="utf-8",
    )


async def _fixture(tmp_path):
    one = tmp_path / "one"
    two = tmp_path / "two"
    for root in (one, two):
        root.mkdir()
        _write_skill(root, "Shared", f"{root.name} description")
    (one / "project").mkdir()
    _write_skill(one / "project", "Shared", "Project description")

    store = InMemorySessionStore()
    await store.create_managed_skill(
        Skill("managed", "Shared", "Global description", "Global body")
    )
    await store.create_agent(Agent("global", "Global"))
    await store.create_agent(Agent("one-agent", "One", workspace_id="w1"))
    await store.create_agent(Agent("two-agent", "Two", workspace_id="w2"))
    await store.create_project(Project("p1", "w1", "One", "project"))
    await store.create_project(Project("p2", "w2", "Two"))
    session = await store.create(
        (await store.get_agent("one-agent")).snapshot(), workspace_id="w1", project_id="p1"
    )
    return store, session, one, two


async def test_scoped_agent_workspace_and_project_reads(tmp_path):
    store, session, one, two = await _fixture(tmp_path)
    roots = {"w1": one, "w2": two}
    agent = await store.get_agent("one-agent")
    scope = await build_inspection_scope(store, session, agent, SkillContext("w1", str(one)), roots)
    reader = SystemInspectionReader(store, scope)

    first = await reader.list_agents(limit=1)
    assert [item.id for item in first.items] == ["global"]
    assert first.next_cursor is not None
    second = await reader.list_agents(limit=10, cursor=first.next_cursor)
    assert [item.id for item in second.items] == ["one-agent"]
    assert second.next_cursor is None
    assert await reader.get_agent("two-agent") is None
    assert (await reader.get_agent("global")).id == "global"

    workspaces = await reader.list_workspaces()
    assert [item.id for item in workspaces.items] == ["w1"]
    assert await reader.get_workspace("w2") is None

    projects = await reader.list_projects(limit=1)
    assert [item.id for item in projects.items] == ["p1"]
    assert projects.next_cursor is None
    assert await reader.get_project("p2") is None
    assert (await reader.get_project("p1")).name == "One"


async def test_same_name_skill_origins_and_visibility(tmp_path):
    store, session, one, two = await _fixture(tmp_path)
    agent = await store.get_agent("one-agent")
    scope = await build_inspection_scope(
        store, session, agent, SkillContext("w1", str(one)), {"w1": one, "w2": two}
    )
    reader = SystemInspectionReader(store, scope)

    first = await reader.list_skills(limit=1)
    all_skills = list(first.items)
    cursor = first.next_cursor
    while cursor is not None:
        page = await reader.list_skills(limit=1, cursor=cursor)
        all_skills.extend(page.items)
        cursor = page.next_cursor

    by_origin = {item.origin: item for item in all_skills}
    assert set(by_origin) == {"global", "workspace", "project"}
    assert by_origin["project"].effective is True
    assert by_origin["workspace"].effective is False
    assert by_origin["global"].effective is False
    assert len({item.skill_ref for item in all_skills}) == 3
    assert await reader.get_skill(by_origin["project"].skill_ref) is not None
    assert await reader.get_skill("/w2/Shared") is None


async def test_project_session_scope_survives_a_missing_directory(tmp_path):
    store, session, one, two = await _fixture(tmp_path)
    project = await store.get_project("p1")
    await store.patch_project("w1", "p1", lambda current: replace(current, directory=None))
    agent = await store.get_agent("one-agent")
    scope = await build_inspection_scope(
        store, session, agent, SkillContext("w1", str(one)), {"w1": one, "w2": two}
    )
    assert scope.workspace_id == "w1"
    assert scope.project_id == project.id
    assert scope.project_root is None

    reader = SystemInspectionReader(store, scope)
    workspace_skills = [
        item for item in (await reader.list_skills(limit=50)).items if item.origin == "workspace"
    ]
    assert workspace_skills


async def test_memory_reader_counts_only_contextual_entries(tmp_path):
    store, session, one, two = await _fixture(tmp_path)
    agent = await store.get_agent("one-agent")
    scope = await build_inspection_scope(
        store, session, agent, SkillContext("w1", str(one)), {"w1": one, "w2": two}
    )
    memory = SqliteMemoryStore(tmp_path / "memory.db")
    await memory.initialize()
    await memory.add(MemoryInput("global", MemoryScope(MemoryScopeKind.system)))
    await memory.add(MemoryInput("mine", MemoryScope(MemoryScopeKind.workspace, "w1")))
    await memory.add(MemoryInput("foreign", MemoryScope(MemoryScopeKind.workspace, "w2")))
    reader = SystemInspectionReader(store, scope, memory=MemoryService(memory))
    counts = await reader.memory_counts()
    assert counts is not None
    assert counts.total == 2
    assert counts.by_scope["workspace"] == 1


async def test_project_workspace_and_agent_mismatches_fall_back_to_global(tmp_path):
    store, session, one, two = await _fixture(tmp_path)
    agent = await store.get_agent("one-agent")
    scope = await build_inspection_scope(
        store, session, agent, SkillContext("w1", str(one)), {"w1": one}
    )
    assert (scope.workspace_id, scope.project_id) == ("w1", "p1")

    two_agent = await store.get_agent("two-agent")
    scope = await build_inspection_scope(
        store, session, two_agent, SkillContext("w1", str(one)), {"w1": one, "w2": two}
    )
    assert (scope.workspace_id, scope.project_id) == (None, None)

    unresolved = replace(session, project_id="missing-project")
    scope = await build_inspection_scope(
        store, unresolved, agent, SkillContext("w1", str(one)), {"w1": one}
    )
    assert (scope.workspace_id, scope.project_id) == (None, None)
    reader = SystemInspectionReader(store, scope)
    assert [item.id for item in (await reader.list_agents(limit=50)).items] == ["global"]
    assert (await reader.list_projects()).items == ()
    assert (await reader.list_workspaces()).items == ()
