import pytest
from aodev_core.domain import (
    MemoryContext,
    MemoryInput,
    MemoryScope,
    MemoryScopeKind,
)
from aodev_core.memory import MemoryService
from aodev_store.memory_sqlite import SqliteMemoryStore

pytestmark = pytest.mark.asyncio

CONTEXT = MemoryContext(workspace_id="w1", project_id="p1", agent_id="a1", user_id="u1")


async def test_contextual_counts_share_the_recall_predicate(tmp_path):
    store = SqliteMemoryStore(tmp_path / "memory.db")
    await store.initialize()
    entries = [
        ("system", MemoryScope(MemoryScopeKind.system)),
        ("workspace", MemoryScope(MemoryScopeKind.workspace, "w1")),
        ("project", MemoryScope(MemoryScopeKind.project, "p1")),
        ("agent", MemoryScope(MemoryScopeKind.agent, "a1")),
        ("user", MemoryScope(MemoryScopeKind.user, "u1")),
        ("foreign workspace", MemoryScope(MemoryScopeKind.workspace, "w2")),
        ("foreign project", MemoryScope(MemoryScopeKind.project, "p2")),
        ("foreign agent", MemoryScope(MemoryScopeKind.agent, "a2")),
        ("deleted", MemoryScope(MemoryScopeKind.workspace, "w1")),
    ]
    ids = {}
    for text, scope in entries:
        record = await store.add(MemoryInput(text, scope))
        ids[text] = record.id
    await store.delete(ids["deleted"])

    counts = await store.contextual_counts(CONTEXT)
    assert counts.total == 5
    assert counts.by_scope == {
        "system": 1,
        "workspace": 1,
        "project": 1,
        "agent": 1,
        "user": 1,
    }

    service = MemoryService(store)
    assert await service.contextual_counts(CONTEXT) == counts


async def test_contextual_counts_without_a_workspace_are_global_only(tmp_path):
    store = SqliteMemoryStore(tmp_path / "memory.db")
    await store.initialize()
    await store.add(MemoryInput("system", MemoryScope(MemoryScopeKind.system)))
    await store.add(MemoryInput("workspace", MemoryScope(MemoryScopeKind.workspace, "w1")))
    await store.add(MemoryInput("agent", MemoryScope(MemoryScopeKind.agent, "agent")))
    counts = await store.contextual_counts(MemoryContext(agent_id="agent"))
    assert counts.total == 2
    assert counts.by_scope["system"] == 1
    assert counts.by_scope["agent"] == 1
