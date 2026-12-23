"""Fixed lineage, admission races, and rollback for SQLite branches."""

import asyncio
import shutil
import sqlite3

import pytest
from aodev_core.authors import local_human_author
from aodev_core.command_history import CommandEvent, CommandInvocation, CommandResult
from aodev_core.domain import AgentConfig, TextPart, UserMessage
from aodev_core.errors import SessionBranchError, SessionNotFound
from aodev_store import sqlite as sqlite_store
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


async def text_branch(store, source_id, operation, *, boundary=None):
    return await store.admit_branch(
        source_id,
        local_human_author(),
        {
            "kind": "text",
            "operation_id": operation,
            "expected_boundary": boundary or await store.branch_boundary(source_id),
            "text": operation,
        },
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )


async def test_upgrade_from_27_and_restore_verified_backup(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    migrations = tuple(entry for entry in sqlite_store.MIGRATIONS if entry[0] <= 27)
    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 27)
        old.setattr(sqlite_store, "MIGRATIONS", migrations)
        store = SqliteSessionStore(path)
        source = await store.create(AgentConfig("agent", "Agent"))
        await store.append(source.id, [UserMessage("before", (TextPart("before"),))])

    store = SqliteSessionStore(path)
    assert await store.schema_version() == 36
    assert (await store.get(source.id)).lineage is None
    child = await text_branch(store, source.id, "after")
    assert (await store.get(child.session_id)).role_ids == ()
    backup = path.with_suffix(".db.bak-27")
    restored = tmp_path / "restored.db"
    shutil.copyfile(backup, restored)
    with sqlite3.connect(restored) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 27)
        old.setattr(sqlite_store, "MIGRATIONS", migrations)
        old_store = SqliteSessionStore(restored)
        assert await old_store.schema_version() == 27
        assert (await old_store.get(source.id)).messages[0].id == "before"
        with pytest.raises(SessionNotFound):
            await old_store.get(child.session_id)


async def test_nested_history_paginates_and_deletion_rechecks_membership(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    original = UserMessage("original", (TextPart("original"),))
    await store.append(root.id, [original])
    child = await text_branch(store, root.id, "child")
    await store.finish_turn(child.id, status="finished")
    count, confirmation = await store.preview_deletion(root.id, None)
    assert count == 2

    grandchild = await text_branch(store, child.session_id, "grandchild")
    with pytest.raises(SessionBranchError, match="session_busy"):
        await store.delete(root.id, confirmation=confirmation)
    await store.finish_turn(grandchild.id, status="finished")
    with pytest.raises(SessionBranchError, match="session_subtree_changed"):
        await store.delete(root.id, confirmation=confirmation)

    await store.append(root.id, [UserMessage("late-root", (TextPart("late-root"),))])
    await store.append(child.session_id, [UserMessage("late-child", (TextPart("late-child"),))])
    cursor = None
    messages = []
    while True:
        page = await store.list_messages(grandchild.session_id, 1, cursor)
        messages.extend(page.items)
        cursor = page.cursor
        if cursor is None:
            break
    assert [m.id for m in messages] == [
        "original",
        child.input_message_id,
        grandchild.input_message_id,
    ]
    with pytest.raises(SessionBranchError, match="session_has_descendants"):
        await store.delete(root.id)
    _, refreshed = await store.preview_deletion(root.id, None)
    await store.delete(root.id, confirmation=refreshed)
    assert await store.count_sessions() == 0


async def test_concurrent_same_operation_admits_one_branch(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Агент 🌟"), title="Заметка 🌟")
    await store.append(root.id, [UserMessage("m1", (TextPart("Привет 🌟"),))])
    boundary = await store.branch_boundary(root.id)
    assert boundary == await store.branch_boundary(root.id)
    payload = {
        "kind": "text",
        "operation_id": "utf8-branch",
        "expected_boundary": boundary,
        "text": "Продолжение 🚀",
    }
    child = await store.admit_branch(
        root.id,
        local_human_author(),
        payload,
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )
    replay = await store.admit_branch(
        root.id,
        local_human_author(),
        payload,
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )
    assert replay.id == child.id
    with pytest.raises(SessionBranchError, match="session_branch_operation_conflict"):
        await store.admit_branch(
            root.id,
            local_human_author(),
            {**payload, "text": "Другое содержание 😀"},
            workspace_id=None,
            backend_ids=frozenset({"stub"}),
        )
    await store.append(root.id, [UserMessage("m2", (TextPart("Ещё одна запись 🌈"),))])
    assert await store.branch_boundary(root.id) != boundary
    with pytest.raises(SessionBranchError, match="session_branch_stale"):
        await store.admit_branch(
            root.id,
            local_human_author(),
            {**payload, "operation_id": "stale-utf8", "expected_boundary": boundary},
            workspace_id=None,
            backend_ids=frozenset({"stub"}),
        )


async def test_concurrent_same_operation_admits_one_branch_ascii(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    boundary = await store.branch_boundary(root.id)
    first, second = await asyncio.gather(
        text_branch(store, root.id, "same", boundary=boundary),
        text_branch(store, root.id, "same", boundary=boundary),
    )
    assert first.id == second.id
    assert await store.count_sessions() == 2
    await store.append(root.id, [UserMessage("new", (TextPart("new"),))])
    with pytest.raises(SessionBranchError, match="session_branch_stale"):
        await text_branch(store, root.id, "different", boundary=boundary)


async def test_branch_preserves_compaction_and_only_captured_command_results(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    await store.append(root.id, [UserMessage("first", (TextPart("first"),))])
    stamp = "2026-12-12T20:00:00+00:00"

    async def compact(token, summary, boundary, count, previous):
        assert await store.claim_compaction(
            root.id,
            token=token,
            boundary_message_id=boundary,
            expected_message_count=count,
            previous_boundary_id=previous,
            claimed_at=stamp,
            stale_before="0",
        )
        event = CommandEvent(token, root.id, "compact", stamp, CommandResult("ok", summary))
        assert await store.publish_compaction(
            root.id,
            token=token,
            summary=summary,
            boundary_message_id=boundary,
            event=event,
            published_at=stamp,
        )

    await compact("old", "First summary", "first", 1, None)
    pending = CommandInvocation(
        "pending-search", root.id, "search", "system", stamp, status="running"
    )
    await store.begin_command_invocation(pending, "owner")
    child = await text_branch(store, root.id, "child")
    await store.append(root.id, [UserMessage("second", (TextPart("second"),))])
    await compact("new", "Later summary", "second", 2, "first")
    result = CommandEvent(
        pending.id,
        root.id,
        pending.name,
        stamp,
        CommandResult("ok", "Later result", resource="memory"),
    )
    assert await store.complete_command_invocation(result, "owner", finished_at=stamp)

    branch = await store.get(child.session_id)
    assert branch.compaction.summary == "First summary"
    assert (await store.get(root.id)).compaction.summary == "Later summary"
    invocations = (await store.list_command_invocations(branch.id, 10)).items
    assert [invocation.id for invocation in invocations] == ["old", pending.id]
    assert invocations[1].status == "running"
    assert invocations[1].result is None
    assert [event.id for event in (await store.list_command_events(branch.id, 10)).items] == ["old"]
    events = await store.list_session_feed_events(branch.id, "viewer", after=0)
    assert [(event.type, event.invocation.id) for event in events] == [
        ("command.invoked", pending.id)
    ]
