"""Command history and replay use durable identities and ordered cursors."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from aodev_core.change_plans import PendingChangePlan
from aodev_core.command_history import CommandEvent, CommandInvocation, CommandResult
from aodev_core.domain import (
    AgentConfig,
    CommandArgumentRange,
    CommandDisplay,
    CommandProvenance,
    TextPart,
    Turn,
    UserMessage,
)
from aodev_core.errors import SessionNotFound, StorageError
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store

STAMP = "2026-12-05T00:00:00+00:00"


@pytest.mark.parametrize("durable", [False, True])
async def test_template_admission_commits_or_rolls_back_as_a_unit(tmp_path, durable):
    path = tmp_path / "session.db"
    store = SqliteSessionStore(path) if durable else InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    prior = CommandInvocation("taken", session.id, "help", "system", STAMP, status="running")
    await store.begin_command_invocation(prior, "owner")
    turn = Turn("turn", session.id, "running", input_message_id="message", started_at=STAMP)
    content = (TextPart("Expanded content"),)
    duplicate = UserMessage(
        "message", content, command=CommandProvenance("taken", "review", "project")
    )
    with pytest.raises((sqlite3.IntegrityError, StorageError)):
        await store.admit_turn(turn, duplicate, expected_count=0)
    assert (await store.list_messages(session.id, 5)).items == ()
    assert (await store.list_command_invocations(session.id, 5)).items == (prior,)
    assert len(await store.list_session_feed_events(session.id, "viewer", after=0)) == 1

    display = CommandDisplay("/review  content", (CommandArgumentRange(9, 16),), ())
    command = CommandProvenance("invoked", "review", "project", display)
    await store.admit_turn(turn, UserMessage("message", content, command=command), expected_count=0)
    if durable:
        await store.aclose()
        store = SqliteSessionStore(path)
    message = (await store.list_messages(session.id, 5)).items[0]
    assert (message.id, message.content, message.command) == ("message", content, command)
    assert (await store.get(session.id)).messages == (message,)
    event = (await store.list_session_feed_events(session.id, "viewer", after=0))[-1]
    assert (event.type, event.invocation.turn_id, event.invocation.user_message_id) == (
        "command.invoked",
        turn.id,
        message.id,
    )
    await store.finish_turn(turn.id, status="finished")
    await store.delete(session.id)
    with pytest.raises(SessionNotFound):
        await store.list_messages(session.id, 5)
    if durable:
        await store.aclose()
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT display_json FROM command_invocations").fetchall() == []


async def test_upgrade_from_22_preserves_template_provenance_without_display(tmp_path, monkeypatch):
    path = tmp_path / "session.db"
    command = CommandProvenance("invoked", "review", "project")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 23)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 23)
        )
        store = SqliteSessionStore(path)
        session = await store.create(AgentConfig("agent", "Agent"))
        turn = Turn("turn", session.id, "running", input_message_id="message", started_at=STAMP)
        message = UserMessage("message", (TextPart("Expanded content"),), command=command)
        await store.admit_turn(turn, message, expected_count=0)
        await store.aclose()
    with closing(sqlite3.connect(path)) as db:
        db.execute("ALTER TABLE command_invocations DROP COLUMN display_json")
        db.execute("PRAGMA user_version = 22")
        db.commit()

    upgraded = SqliteSessionStore(path)
    assert (await upgraded.list_messages(session.id, 5)).items[0].command == command
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    await upgraded.aclose()
    with closing(sqlite3.connect(f"{path}.bak-22")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (22,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)


@pytest.mark.parametrize("durable", [False, True])
async def test_invocation_replay_and_terminal_transition(tmp_path, durable):
    store = SqliteSessionStore(tmp_path / "session.db") if durable else InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    invocation = CommandInvocation(
        "invocation", session.id, "help", "system", STAMP, status="running"
    )
    result = CommandEvent(invocation.id, session.id, "help", STAMP, CommandResult("ok", "Commands"))
    await store.begin_command_invocation(invocation, "owner")
    anchor = await store.latest_session_feed_event(session.id, "viewer")
    assert not await store.complete_command_invocation(result, "other", finished_at=STAMP)
    assert await store.complete_command_invocation(result, "owner", finished_at=STAMP)
    assert not await store.complete_command_invocation(result, "owner", finished_at=STAMP)
    if durable:
        await store.aclose()
        store = SqliteSessionStore(tmp_path / "session.db")
    replay = await store.list_session_feed_events(session.id, "viewer", after=0)
    assert [(event.type, event.invocation.status) for event in replay] == [
        ("command.invoked", "running"),
        ("command.completed", "done"),
    ]
    assert replay[0].invocation.result is None
    assert replay[1].invocation.result == result.result
    cutoff = datetime.fromisoformat(STAMP)
    assert (
        await store.list_session_feed_events(
            session.id, "viewer", after=anchor, retained_since=cutoff
        )
        == replay[1:]
    )
    assert (
        await store.list_session_feed_events(
            session.id, "viewer", after=anchor, retained_since=cutoff + timedelta(seconds=1)
        )
        is None
    )
    assert (await store.list_command_invocations(session.id, 2)).items == (replay[1].invocation,)
    assert (await store.list_command_events(session.id, 2)).items == (result,)
    await store.delete(session.id)
    assert await store.list_session_feed_events(session.id, "viewer", after=0) == ()
    with pytest.raises(SessionNotFound):
        await store.list_command_invocations(session.id, 2)


async def test_migration_preserves_plan_replay_and_legacy_history(tmp_path, monkeypatch):
    path = tmp_path / "session.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 21)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 21)
        )
        store = SqliteSessionStore(path)
        session = await store.create(AgentConfig("agent", "Agent"))
        await store.append(session.id, [UserMessage("original", (TextPart("Original"),))])
        await store.append_command_event(
            CommandEvent("legacy", session.id, "help", STAMP, CommandResult("ok", "Commands"))
        )
        plan = PendingChangePlan("plan", session.id, "turn", "agent", "reviewer", "{}", STAMP)
        assert await store.create_change_plan(plan)
        anchor = await store.latest_change_plan_event(session.id, "reviewer")

    store = SqliteSessionStore(path)
    invocation = CommandInvocation("new", session.id, "help", "system", STAMP, status="running")
    await store.begin_command_invocation(invocation, "owner")
    with closing(sqlite3.connect(f"{path}.bak-21")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (21,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert (await store.list_messages(session.id, 2)).items[0].id == "original"
    first = await store.list_command_invocations(session.id, 1)
    assert first.items[0].id == "legacy"
    assert (await store.list_command_invocations(session.id, 1, first.cursor)).items == (
        invocation,
    )
    replay = await store.list_session_feed_events(
        session.id, "reviewer", after=anchor, retained_since=datetime(2000, 1, 1, tzinfo=UTC)
    )
    assert replay[0].invocation == invocation
    assert replay[0].sequence > anchor
    assert (
        await store.list_session_feed_events(
            session.id, "other", after=anchor, retained_since=datetime(2000, 1, 1, tzinfo=UTC)
        )
        is None
    )
