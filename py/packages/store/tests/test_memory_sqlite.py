import asyncio
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.domain import (
    AgentConfig,
    MemoryContext,
    MemoryInput,
    MemoryMode,
    MemoryPatch,
    MemoryQuery,
    MemoryScope,
    MemoryScopeKind,
    MemorySource,
)
from aodev_core.errors import MemoryNotFound, StorageError
from aodev_core.protocols import Memory
from aodev_store import SqliteMemoryStore, SqliteSessionStore


async def test_memory_initializes_concurrently_without_touching_stub_installation(
    tmp_path: Path,
) -> None:
    sessions_path = tmp_path / "aodev.db"
    sessions = SqliteSessionStore(sessions_path)
    session = await sessions.create(AgentConfig(id="agent", name="Agent"))
    await sessions.aclose()
    original_database = sessions_path.read_bytes()
    path = tmp_path / "memory.db"
    one, two = SqliteMemoryStore(path), SqliteMemoryStore(path)

    await asyncio.gather(*(store.initialize() for store in (one, two, one)))
    assert isinstance(one, Memory)
    assert one.author == two.author
    assert one.author.kind == "memory"
    assert (await two.list(10)).items == ()
    assert sessions_path.read_bytes() == original_database
    entry = await one.add(MemoryInput("A durable fact."))
    reopened = SqliteMemoryStore(path)
    assert (await reopened.list(10)).items == (entry,)
    assert await reopened.search("durable", 5) == (entry,)
    assert (await SqliteSessionStore(sessions_path).get(session.id)).id == session.id


async def test_unknown_database_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA user_version = 999")
    with pytest.raises(StorageError, match="schema version 999"):
        await SqliteMemoryStore(path).initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (999,)


async def test_memory_update_and_soft_delete_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    store = SqliteMemoryStore(path)
    entry = await store.add(
        MemoryInput(
            "Oolong tea.",
            MemoryScope(MemoryScopeKind.agent, "source"),
            MemorySource("source", "session"),
            {"tags": ["tea"], "nested": {"temperature": 90}},
        )
    )
    scoped = MemoryQuery(MemoryContext(agent_id="source"))
    assert await store.get(entry.id, query=scoped) == entry
    with pytest.raises(MemoryNotFound):
        await store.get(entry.id)

    updated = await store.update(
        entry.id, MemoryPatch(text="Sencha tea.", scope=MemoryScope(), metadata={})
    )
    assert updated.source == entry.source
    assert updated.id == entry.id
    assert updated.created_at == entry.created_at
    assert updated.updated_at > entry.updated_at
    assert await store.get(entry.id) == updated
    assert await store.search("oolong", 5) == ()
    assert await store.search("sencha", 5) == (updated,)
    await store.delete(entry.id)
    including_deleted = MemoryQuery(include_deleted=True)
    deleted = await store.get(entry.id, query=including_deleted)
    assert deleted.deleted_at is not None
    assert deleted.deleted_at >= updated.updated_at

    reopened = SqliteMemoryStore(path)
    await reopened.delete(entry.id)
    assert await reopened.get(entry.id, query=including_deleted) == deleted
    assert await reopened.search("sencha", 5, query=including_deleted) == (deleted,)
    assert (await reopened.list(5, query=including_deleted)).items == (deleted,)
    assert await reopened.search("sencha", 5) == ()
    assert (await reopened.list(5)).items == ()
    with pytest.raises(MemoryNotFound):
        await reopened.get(entry.id)
    with pytest.raises(MemoryNotFound):
        await reopened.update(entry.id, MemoryPatch(text="New text"))
    with pytest.raises(MemoryNotFound):
        await reopened.update("missing", MemoryPatch())
    with pytest.raises(MemoryNotFound):
        await reopened.delete("missing")


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC)


async def test_exact_scope_uses_stored_binding_independently_of_provenance(tmp_path: Path) -> None:
    store = SqliteMemoryStore(tmp_path / "memory.db", clock=FixedClock())
    scope = MemoryScope(MemoryScopeKind.user, "same")
    user = await store.add(MemoryInput("oolong", scope, MemorySource("agent", "session")))
    agent_scope = MemoryScope(MemoryScopeKind.agent, "same")
    await store.add(MemoryInput("oolong", agent_scope))
    await store.add(MemoryInput("oolong", source=MemorySource("same", "session")))
    query = MemoryQuery(mode=MemoryMode.all, exact_scope=scope)
    assert (await store.list(1, query=query)).items == (user,)
    assert await store.search("oolong", 1, query=query) == (user,)


async def test_scope_and_stable_pagination(tmp_path: Path) -> None:
    store = SqliteMemoryStore(tmp_path / "memory.db", clock=FixedClock())
    definitions = {
        "global": MemoryScope(),
        "own workspace": MemoryScope(MemoryScopeKind.workspace, "w"),
        "other workspace": MemoryScope(MemoryScopeKind.workspace, "w2"),
        "own project": MemoryScope(MemoryScopeKind.project, "p"),
        "other project": MemoryScope(MemoryScopeKind.project, "p2"),
        "own agent": MemoryScope(MemoryScopeKind.agent, "a"),
        "other agent": MemoryScope(MemoryScopeKind.agent, "u"),
        "own user": MemoryScope(MemoryScopeKind.user, "u"),
        "other user": MemoryScope(MemoryScopeKind.user, "a"),
    }
    records = {
        name: await store.add(MemoryInput("Café tea.", scope, MemorySource("elsewhere", "s")))
        for name, scope in definitions.items()
    }
    context = MemoryContext("w", "p", "a", "u")
    relevant = MemoryQuery(context)
    widened = MemoryQuery(context, MemoryMode.all)
    eligible = {record.id for name, record in records.items() if not name.startswith("other")}
    assert {row.id for row in await store.search('("café")*', 10, query=relevant)} == eligible
    assert await store.search("tea", 1, query=widened) == (records["own project"],)
    assert await store.search("cafe\u0301", 1, query=widened) == (records["own project"],)
    assert await store.search("tea", 10) == (records["global"],)
    assert await store.search("!", 10) == ()
    assert await store.search("", 10) == ()
    assert await store.search('"unmatched"', 10) == ()
    assert await store.search("tea", 0) == ()
    projectless = MemoryQuery(MemoryContext("w", None, "a", "u"))
    assert {row.id for row in await store.search("tea", 10, query=projectless)} == (
        eligible - {records["own project"].id}
    )

    async def page_ids(query: MemoryQuery) -> list[str]:
        ids = []
        cursor = None
        while True:
            page = await store.list(2, cursor, query=query)
            ids.extend(record.id for record in page.items)
            if page.cursor is None:
                return ids
            cursor = page.cursor

    assert await page_ids(relevant) == sorted(eligible)
    assert await page_ids(widened) == [
        records["own project"].id,
        *sorted(records[name].id for name in ("own workspace", "own agent", "own user")),
        *sorted(
            record.id for name, record in records.items() if name == "global" or "other" in name
        ),
    ]


async def test_statistics_include_deleted_entries_and_scope_changes(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    store = SqliteMemoryStore(path)
    assert await store.statistics() == {
        "total_entries": 0,
        "deleted_entries": 0,
        "by_scope": {kind.value: 0 for kind in MemoryScopeKind},
        "by_project": {},
        "last_write_at": None,
        "storage_location": str(path.resolve()),
        "storage_size_bytes": path.stat().st_size,
    }
    project = MemoryScope(MemoryScopeKind.project, "p")
    first = await store.add(MemoryInput("one", project))
    second = await store.add(MemoryInput("two", project))
    await store.update(first.id, MemoryPatch(scope=MemoryScope()))
    await store.delete(second.id)
    deleted = await store.get(
        second.id,
        query=MemoryQuery(MemoryContext(project_id="p"), include_deleted=True),
    )
    before_repeat = await store.statistics()
    await store.delete(second.id)
    reopened = SqliteMemoryStore(path)
    stats = await reopened.statistics()
    assert stats["total_entries"] == 2
    assert stats["deleted_entries"] == 1
    assert stats["by_scope"] == {"system": 1, "workspace": 0, "project": 1, "agent": 0, "user": 0}
    assert stats["by_project"] == {"p": 1}
    assert stats["last_write_at"] == before_repeat["last_write_at"]
    assert stats["last_write_at"] == deleted.deleted_at


async def test_statistics_return_null_when_storage_diagnostics_are_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteMemoryStore(tmp_path / "memory.db")
    await store.initialize()
    original_stat = Path.stat

    def unavailable_stat(path: Path, *args, **kwargs):
        if path == store._path:
            raise OSError("diagnostic unavailable")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", unavailable_stat)
    stats = await store.statistics()
    assert stats["storage_location"] is None
    assert stats["storage_size_bytes"] is None
