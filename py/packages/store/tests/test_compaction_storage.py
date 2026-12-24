"""Durable compaction reservations and atomic checkpoint publication."""

import asyncio
import sqlite3
from contextlib import closing

import pytest
from aodev_core.command_history import CommandEvent, CommandResult
from aodev_core.domain import AgentConfig, TextPart, Turn, UserMessage
from aodev_core.errors import SessionConflict
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store


def event(session_id: str, event_id: str = "event") -> CommandEvent:
    return CommandEvent(
        event_id,
        session_id,
        "compact",
        "2026-12-05T00:00:00+00:00",
        CommandResult("ok", "Session context compacted.", {"compaction": {}}),
    )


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
