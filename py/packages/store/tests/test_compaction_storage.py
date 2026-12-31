"""Durable compaction reservations and atomic checkpoint publication."""

import asyncio
import sqlite3
from contextlib import closing

import pytest
from aodev_core.authors import builtin_tool_author
from aodev_core.command_history import CommandEvent, CommandResult
from aodev_core.domain import AgentConfig, TextPart, ToolMessage, Turn, UserMessage
from aodev_core.errors import SessionConflict, StorageError
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store
from test_session_branching import text_branch


def event(session_id: str, event_id: str = "event") -> CommandEvent:
    return CommandEvent(
        event_id,
        session_id,
        "compact",
        "2026-12-05T00:00:00+00:00",
        CommandResult("ok", "Session context compacted.", {"compaction": {}}),
    )


@pytest.mark.parametrize("persistent", [False, True])
async def test_skill_result_marker_is_stored_with_its_original_message(tmp_path, persistent):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path) if persistent else InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    result = ToolMessage(
        "result",
        "load",
        (TextPart("Original instructions."),),
        author=builtin_tool_author("load_skill"),
        participant_id=session.agent_participant.id,
        turn_id="turn",
        loaded_skill_id="definition",
    )
    with pytest.raises(SessionConflict):
        await store.append(session.id, [result], expected_count=1)
    assert (await store.get(session.id)).messages == ()
    [committed] = await store.append(session.id, [result], expected_count=0)
    if persistent:
        previous = sqlite_store.LOADED_SKILL_SCHEMA_VERSION - 1
        assert not path.with_suffix(f".db.bak-{previous}").exists()
        await store.aclose()
        store = SqliteSessionStore(path)
    assert (await store.get(session.id)).messages == (committed,)
    assert (await store.list_messages(session.id, 5)).items == (committed,)
    assert committed.loaded_skill_id == "definition"
    assert (committed.text, committed.turn_id, committed.participant_id) == (
        result.text,
        result.turn_id,
        result.participant_id,
    )
    await store.aclose()


async def test_retention_migration_retries_without_overwriting_verified_backup(
    tmp_path, monkeypatch
):
    path = tmp_path / "sessions.db"
    version = sqlite_store.LOADED_SKILL_SCHEMA_VERSION
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", version - 1)
        old.setattr(
            sqlite_store, "MIGRATIONS", tuple(item for item in migrations if item[0] < version)
        )
        store = SqliteSessionStore(path)
        source = await store.create(AgentConfig("agent", "Agent"))
        [old_result] = await store.append(
            source.id,
            [
                ToolMessage(
                    "old-result",
                    "old-call",
                    (TextPart("Old instructions."),),
                    author=builtin_tool_author("load_skill"),
                    participant_id=source.agent_participant.id,
                    turn_id="old-turn",
                )
            ],
        )
        assert await store.claim_compaction(
            source.id,
            token="compact",
            boundary_message_id=old_result.id,
            expected_message_count=1,
            previous_boundary_id=None,
            claimed_at="100",
            stale_before="50",
        )
        assert await store.publish_compaction(
            source.id,
            token="compact",
            summary="Summary",
            boundary_message_id=old_result.id,
            event=event(source.id),
            published_at="2026-12-05",
        )
        child = await text_branch(store, source.id, "child-after-checkpoint")
        lineage = (await store.get(child.session_id)).lineage
        checkpoint = (await store.get(source.id)).compaction
        await store.aclose()

    with monkeypatch.context() as failing:
        failing.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple((v, "INVALID SQL;" if v == version else sql) for v, sql in migrations),
        )
        with pytest.raises(sqlite3.OperationalError):
            await SqliteSessionStore(path).schema_version()
    backup_path = path.with_suffix(f".db.bak-{version - 1}")
    backup_bytes = backup_path.read_bytes()
    with closing(sqlite3.connect(backup_path)) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (version - 1,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT count(*) FROM messages").fetchone() == (2,)
    assert backup_path.read_bytes() == backup_bytes
    for _ in range(2):
        upgraded = SqliteSessionStore(path)
        assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
        session = await upgraded.get(source.id)
        assert session.messages == (old_result,) and session.compaction == checkpoint
        assert (await upgraded.get(child.session_id)).lineage == lineage
        await upgraded.aclose()
    assert backup_path.read_bytes() == backup_bytes
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA user_version = {sqlite_store.SCHEMA_VERSION + 1}")
    with pytest.raises(StorageError, match="newer"):
        await SqliteSessionStore(path).schema_version()


async def test_compaction_migration_preserves_history_and_backup(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 20)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] <= 20),
        )
        store = SqliteSessionStore(path)
        session = await store.create(AgentConfig("agent", "Agent"))
        await store.append(
            session.id,
            [
                UserMessage("one", (TextPart("One"),)),
                UserMessage("two", (TextPart("Two"),)),
            ],
        )
        await store.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    reopened = await upgraded.get(session.id)
    assert [message.id for message in reopened.messages] == ["one", "two"]
    assert reopened.compaction is None
    with closing(sqlite3.connect(f"{path}.bak-20")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (20,)
        assert backup.execute("SELECT count(*) FROM messages").fetchone() == (2,)


@pytest.mark.parametrize("persistent", [False, True])
async def test_publish_is_atomic_and_advances_only_with_a_reservation(tmp_path, persistent):
    store = SqliteSessionStore(tmp_path / "sessions.db") if persistent else InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    await store.append(
        session.id,
        [UserMessage(f"m{index}", (TextPart(f"Message {index}"),)) for index in range(3)],
    )
    success = event(session.id)

    assert not await store.publish_compaction(
        session.id,
        token="missing",
        summary="summary",
        boundary_message_id="m2",
        event=success,
        published_at="2026-12-05T00:00:00+00:00",
    )
    assert (await store.get(session.id)).compaction is None
    assert (await store.list_command_events(session.id, 10)).items == ()

    assert await store.claim_compaction(
        session.id,
        token="token",
        boundary_message_id="m2",
        expected_message_count=3,
        previous_boundary_id=None,
        claimed_at="100",
        stale_before="50",
    )
    assert await store.compaction_reserved(session.id)
    with pytest.raises(SessionConflict):
        await store.append(session.id, [UserMessage("late", (TextPart("Late"),))])
    with pytest.raises(SessionConflict):
        await store.create_turn(Turn("turn", session.id, "running"))

    assert not await store.publish_compaction(
        session.id,
        token="wrong",
        summary="summary",
        boundary_message_id="m2",
        event=success,
        published_at="2026-12-05T00:00:00+00:00",
    )
    assert (await store.get(session.id)).compaction is None
    assert (await store.list_command_events(session.id, 10)).items == ()

    assert await store.publish_compaction(
        session.id,
        token="token",
        summary="summary",
        boundary_message_id="m2",
        event=success,
        published_at="2026-12-05T00:00:00+00:00",
    )
    compacted = await store.get(session.id)
    assert compacted.compaction is not None
    assert compacted.compaction.summary == "summary"
    assert compacted.compaction.boundary_message_id == "m2"
    owner = await store.get_participant_state(session.id, session.agent_participant.id)
    assert owner.compaction == compacted.compaction
    assert (
        await store.get_participant_state(session.id, session.user_participant.id)
    ).compaction is None
    assert (await store.list_command_events(session.id, 10)).items == (success,)
    assert not await store.compaction_reserved(session.id)
    assert await store.claim_compaction(
        session.id,
        token="next",
        boundary_message_id="m2",
        expected_message_count=3,
        previous_boundary_id="m2",
        claimed_at="200",
        stale_before="100",
    )
    with pytest.raises(ValueError, match="summary is required"):
        await store.publish_compaction(
            session.id,
            token="next",
            summary="",
            boundary_message_id="m2",
            event=event(session.id, "invalid"),
            published_at="2026-12-05T00:01:00+00:00",
        )
    assert await store.get_participant_state(session.id, session.agent_participant.id) == owner
    assert (await store.list_command_events(session.id, 10)).items == (success,)
    await store.aclose()


@pytest.mark.parametrize("persistent", [False, True])
async def test_claims_conflict_across_processes_and_stale_reservations_recover(
    tmp_path, persistent
):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path) if persistent else InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    await store.append(session.id, [UserMessage("m1", (TextPart("One"),))])

    other = SqliteSessionStore(path) if persistent else store
    outcomes = await asyncio.gather(
        store.claim_compaction(
            session.id,
            token="first",
            boundary_message_id="m1",
            expected_message_count=1,
            previous_boundary_id=None,
            claimed_at="100",
            stale_before="50",
        ),
        other.claim_compaction(
            session.id,
            token="second",
            boundary_message_id="m1",
            expected_message_count=1,
            previous_boundary_id=None,
            claimed_at="101",
            stale_before="50",
        ),
    )
    assert sorted(outcomes) == [False, True]

    # An abandoned reservation becomes reclaimable once it is older than the
    # recovery window.
    assert await store.claim_compaction(
        session.id,
        token="third",
        boundary_message_id="m1",
        expected_message_count=1,
        previous_boundary_id=None,
        claimed_at="150",
        stale_before="120",
    )
    await store.release_compaction(session.id, "third")
    assert not await store.compaction_reserved(session.id)
    if persistent:
        await store.aclose()
        await other.aclose()


async def test_active_turn_blocks_claim_and_delete_removes_reservation(tmp_path):
    store = InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    await store.append(session.id, [UserMessage("m1", (TextPart("One"),))])
    await store.create_turn(Turn("turn", session.id, "running"))
    assert not await store.claim_compaction(
        session.id,
        token="token",
        boundary_message_id="m1",
        expected_message_count=1,
        previous_boundary_id=None,
        claimed_at="100",
        stale_before="50",
    )
    await store.finish_turn("turn", status="finished")
    assert await store.claim_compaction(
        session.id,
        token="token",
        boundary_message_id="m1",
        expected_message_count=1,
        previous_boundary_id=None,
        claimed_at="100",
        stale_before="50",
    )
    await store.delete(session.id)
    assert not await store.compaction_reserved(session.id)
