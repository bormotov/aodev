"""SQLite-specific tests for ``SqliteSessionStore``."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest
from aodev_core.command_history import CommandEvent, CommandResult
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    GenerationInfo,
    Interruption,
    Session,
    TextPart,
    ToolCall,
    Turn,
    Usage,
    UserMessage,
)
from aodev_core.errors import (
    AgentArchived,
    AgentConflict,
    AgentNotFound,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

AGENT = AgentConfig(id="agent-1", name="aodev")


@pytest.fixture
def db_path(tmp_path) -> str:
    return os.path.join(str(tmp_path), "sessions.db")


async def test_labeled_tool_calls_round_trip_and_unlabeled_ones_omit_the_key(
    db_path: str,
) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT)
    labeled = ToolCall(id="call-1", name="echo", arguments={"text": "hi"}, label="Echo target")
    unlabeled = ToolCall(id="call-2", name="echo", arguments={"text": "bye"})
    await store.append(
        session.id,
        [AssistantMessage(id="m1", content=(), tool_calls=(labeled, unlabeled))],
        expected_count=0,
    )

    stored = await store.get(session.id)
    assert stored.messages[0].tool_calls == (labeled, unlabeled)
    with closing(sqlite3.connect(db_path)) as db:
        raw = db.execute("SELECT tool_calls FROM messages WHERE id = 'm1'").fetchone()[0]
    data = json.loads(raw)
    assert data[0]["label"] == "Echo target"
    assert "label" not in data[1]


async def test_legacy_tool_call_json_without_label_reads_as_unlabeled(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT)
    call = ToolCall(id="call-1", name="echo", arguments={"text": "hi"})
    await store.append(
        session.id,
        [AssistantMessage(id="m1", content=(), tool_calls=(call,))],
        expected_count=0,
    )
    legacy = json.dumps([{"id": "call-1", "name": "echo", "arguments": {"text": "hi"}}])
    with closing(sqlite3.connect(db_path)) as db:
        db.execute("UPDATE messages SET tool_calls = ? WHERE id = 'm1'", (legacy,))
        db.commit()

    stored = await store.get(session.id)
    assert stored.messages[0].tool_calls[0].label is None
    assert stored.messages[0].tool_calls[0].arguments == {"text": "hi"}


async def test_data_survives_close_and_reopen(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id, [UserMessage(id="m1", content=(TextPart("hello"),))], expected_count=0
    )
    await store.aclose()

    reopened = SqliteSessionStore(db_path)
    got = await reopened.get(session.id)
    assert [m.text for m in got.messages] == ["hello"]
    assert got.title == "T"
    await reopened.aclose()


async def test_utf8_json_persists_readable_text(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AgentConfig("agent-1", "Агент 🌟"), title="Заметка 🌟")
    call = ToolCall("call-1", "echo", {"text": "Привет 🌟"})
    await store.append(
        session.id,
        [AssistantMessage(id="m1", content=(), tool_calls=(call,))],
        expected_count=0,
    )
    event = CommandEvent(
        "event-1",
        session.id,
        "search",
        "2026-01-01T00:00:00Z",
        CommandResult("ok", "Сводка 🚀", {"note": "Привет 🌟"}),
    )
    await store.append_command_event(event)
    await store.aclose()

    with closing(sqlite3.connect(db_path)) as db:
        tool_calls = db.execute("SELECT tool_calls FROM messages WHERE id = 'm1'").fetchone()[0]
        result_json = db.execute(
            "SELECT result_json FROM command_events WHERE id = 'event-1'"
        ).fetchone()[0]
    assert "Привет 🌟" in tool_calls and "\\u041f" not in tool_calls
    assert "Сводка 🚀" in result_json and "Привет 🌟" in result_json
    assert "\\u0421" not in result_json

    reopened = SqliteSessionStore(db_path)
    stored = await reopened.get(session.id)
    assert stored.title == "Заметка 🌟"
    assert stored.messages[0].tool_calls == (call,)
    assert [item.result for item in (await reopened.list_command_events(session.id, 10)).items] == [
        event.result
    ]
    await reopened.aclose()


async def test_completion_diagnostics_survive_upgrade_and_reopen(
    db_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 23)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 23)
        )
        store = SqliteSessionStore(db_path)
        session = await store.create(AGENT)
        await store.aclose()

    store = SqliteSessionStore(db_path)
    await store.record_completion_diagnostic(
        session.id, "turn", 1, empty_text=2**70, empty_reasoning=4, usage=Usage(12, 0)
    )
    await store.aclose()
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT * FROM completion_diagnostics").fetchall() == [
            (session.id, "turn", 1, 2**63 - 1, 4, 12, 0)
        ]
    with closing(sqlite3.connect(f"{db_path}.bak-23")) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (23,)
    reopened = SqliteSessionStore(db_path)
    assert (await reopened.get(session.id)).messages == ()
    await reopened.delete(session.id)
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT * FROM completion_diagnostics").fetchall() == []


async def test_ordinary_generation_json_keeps_the_legacy_shape(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id,
        [
            AssistantMessage(
                id="m1",
                content=(TextPart("plain"),),
                generation=GenerationInfo(backend_id="stub"),
            )
        ],
        expected_count=0,
    )
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        [(raw,)] = conn.execute(
            "SELECT generation_json FROM messages WHERE role = 'assistant'"
        ).fetchall()
    finally:
        conn.close()
    data = json.loads(raw)
    assert "interruption" not in data
    # The pre-change decoder accepts the row exactly as written.
    assert GenerationInfo(**data) == GenerationInfo(backend_id="stub")


async def test_interrupted_generation_survives_close_and_reopen(db_path: str) -> None:
    interruption = Interruption(
        kind="repetition_detected", part="text", sample="abcd", turn_id="turn-9"
    )
    content = (TextPart("abcd" * 32),)
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id,
        [
            AssistantMessage(
                id="m1",
                content=content,
                generation=GenerationInfo(
                    backend_id="stub",
                    finish_reason="interrupted",
                    interruption=interruption,
                ),
            )
        ],
        expected_count=0,
    )
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        [(raw,)] = conn.execute(
            "SELECT generation_json FROM messages WHERE role = 'assistant'"
        ).fetchall()
    finally:
        conn.close()
    assert json.loads(raw)["interruption"] == {
        "kind": "repetition_detected",
        "part": "text",
        "sample": "abcd",
        "turn_id": "turn-9",
    }

    reopened = SqliteSessionStore(db_path)
    assistant = (await reopened.get(session.id)).messages[0]
    assert assistant.content == content
    assert assistant.generation == GenerationInfo(
        backend_id="stub",
        finish_reason="interrupted",
        interruption=interruption,
    )
    await reopened.aclose()


async def test_finalize_interruption_rolls_back_when_the_turn_update_fails(
    db_path: str,
) -> None:
    """A failure after the message insert leaves neither write committed."""
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id, [UserMessage(id="m1", content=(TextPart("go"),))], expected_count=0
    )
    await store.create_turn(
        Turn(
            id="turn-1", session_id=session.id, status="running", started_at="2026-11-11T15:30:00Z"
        )
    )
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TRIGGER fail_interruption_turn BEFORE UPDATE ON turns "
            "WHEN NEW.status = 'failed' AND NEW.reason = 'repetition_detected' "
            "BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
        )
        conn.commit()
    finally:
        conn.close()

    store = SqliteSessionStore(db_path)
    with pytest.raises(sqlite3.IntegrityError):
        await store.finalize_interruption(
            "turn-1",
            session_id=session.id,
            message=AssistantMessage(
                id="m2",
                content=(TextPart("partial"),),
                generation=GenerationInfo(
                    backend_id="stub",
                    finish_reason="interrupted",
                    interruption=Interruption(
                        kind="repetition_detected", part="text", sample="abcd"
                    ),
                ),
            ),
            expected_count=1,
            detail="repetition detected",
            source=Author(kind="agent", id="agent-1"),
        )

    stored = await store.get(session.id)
    assert [item.id for item in stored.messages] == ["m1"]
    turn = await store.get_turn("turn-1")
    assert turn is not None and turn.status == "running"
    await store.aclose()


async def test_rollback_strips_the_interruption_key_from_a_copy(db_path: str, tmp_path) -> None:
    """The documented rollback edits a copy: strip only the new key."""
    content = (TextPart("abcd" * 32),)
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id,
        [
            AssistantMessage(
                id="m1",
                content=content,
                generation=GenerationInfo(
                    backend_id="stub",
                    finish_reason="interrupted",
                    interruption=Interruption(
                        kind="repetition_detected", part="text", sample="abcd"
                    ),
                ),
            )
        ],
        expected_count=0,
    )
    await store.aclose()

    copy_path = os.path.join(str(tmp_path), "rolled-back.db")
    shutil.copy(db_path, copy_path)

    conn = sqlite3.connect(copy_path)
    try:
        rows = conn.execute(
            "SELECT rowid, generation_json FROM messages WHERE generation_json IS NOT NULL "
            "AND json_extract(generation_json, '$.interruption') IS NOT NULL"
        ).fetchall()
        assert rows
        for rowid, raw in rows:
            data = json.loads(raw)
            data.pop("interruption", None)
            conn.execute(
                "UPDATE messages SET generation_json = ? WHERE rowid = ?",
                (json.dumps(data, ensure_ascii=False), rowid),
            )
        conn.commit()
        [(stripped,)] = conn.execute(
            "SELECT generation_json FROM messages WHERE role = 'assistant'"
        ).fetchall()
    finally:
        conn.close()

    # The stripped row is what the previous build's decoder consumes.
    assert GenerationInfo(**json.loads(stripped)) == GenerationInfo(
        backend_id="stub", finish_reason="interrupted"
    )

    restored = SqliteSessionStore(copy_path)
    assistant = (await restored.get(session.id)).messages[0]
    assert assistant.content == content
    assert assistant.generation is not None
    assert assistant.generation.finish_reason == "interrupted"
    assert assistant.generation.interruption is None
    await restored.aclose()


async def test_fresh_database_gets_current_version(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    await store.create(AGENT)
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    assert version == sqlite_store.SCHEMA_VERSION


async def test_newer_schema_is_refused(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    await store.create(AGENT)
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    finally:
        conn.close()

    refused = SqliteSessionStore(db_path)
    with pytest.raises(StorageError):
        await refused.get("anything")


async def test_concurrent_appends_conflict_instead_of_interleaving(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT)

    first_done = asyncio.Event()
    second_result: list[BaseException | None] = []

    async def first_writer() -> None:
        await store.append(
            session.id,
            [UserMessage(id="m-1", content=(TextPart("first"),))],
            expected_count=0,
        )
        first_done.set()

    async def second_writer() -> None:
        await first_done.wait()
        try:
            await store.append(
                session.id,
                [UserMessage(id="m-2", content=(TextPart("second"),))],
                expected_count=0,
            )
        except BaseException as exc:
            second_result.append(exc)

    await asyncio.gather(first_writer(), second_writer())

    assert len(second_result) == 1
    assert isinstance(second_result[0], SessionConflict)

    stored = await store.get(session.id)
    # Exactly one of the two concurrent appends succeeded; messages are not interleaved.
    assert len(stored.messages) == 1


@pytest.mark.parametrize("mutation", ["delete", "archive"])
async def test_session_creation_is_atomic_with_agent_lifecycle(db_path: str, mutation: str) -> None:
    creator = SqliteSessionStore(db_path)
    editor = SqliteSessionStore(db_path)
    agent = await creator.create_agent(Agent(id="agent", name="Original", model="model"))

    change = (
        editor.delete_agent(agent.id) if mutation == "delete" else editor.archive_agent(agent.id)
    )
    session, outcome = await asyncio.gather(
        creator.create_for_agent(agent.id), change, return_exceptions=True
    )
    sessions = (await creator.list(limit=10)).items

    if isinstance(session, Session):
        assert len(sessions) == 1 and sessions[0].id == session.id
        assert (await editor.get(session.id)).agent == agent.snapshot()
        assert session.agent_id == agent.id
        persisted = await editor.get_agent(agent.id)
        if mutation == "delete":
            assert isinstance(outcome, AgentConflict)
            assert persisted == agent
        else:
            assert outcome == persisted == replace(agent, archived=True)
    else:
        assert sessions == ()
        if mutation == "delete":
            assert isinstance(session, AgentNotFound)
            assert outcome is None
            with pytest.raises(AgentNotFound):
                await editor.get_agent(agent.id)
        else:
            assert isinstance(session, AgentArchived)
            assert outcome == await editor.get_agent(agent.id) == replace(agent, archived=True)


async def test_session_creation_resolves_a_complete_agent_during_an_edit(db_path: str) -> None:
    creator = SqliteSessionStore(db_path)
    editor = SqliteSessionStore(db_path)
    original = await creator.create_agent(
        Agent(
            id="agent",
            name="First",
            backend_id="first",
            system_prompt="Original instructions",
            max_steps=3,
        )
    )
    updated = replace(
        original,
        name="Second",
        backend_id="second",
        system_prompt="New instructions",
        max_steps=8,
    )
    bindings = {"first": "model-one", "second": "model-two"}
    session, saved = await asyncio.gather(
        creator.create_for_agent(original.id, backend_models=bindings),
        editor.update_agent(updated),
    )

    assert session.agent_id == original.id
    assert session.agent in (
        original.snapshot(),
        updated.snapshot(),
    )
    assert (await editor.get(session.id)).agent == updated.snapshot()
    assert await creator.get_agent(original.id) == saved == updated


async def test_session_selection_is_atomic_with_an_agent_scope_edit(db_path: str) -> None:
    creator = SqliteSessionStore(db_path)
    editor = SqliteSessionStore(db_path)
    original = await creator.create_agent(Agent(id="agent", name="Original"))
    scoped = replace(original, workspace_id="owner")

    result, saved = await asyncio.gather(
        creator.create_for_agent(original.id, workspace_id="other"),
        editor.patch_agent(original.id, lambda _: scoped),
        return_exceptions=True,
    )

    assert saved == scoped
    sessions = (await creator.list(limit=10, agent_id=original.id)).items
    if isinstance(result, Session):
        assert result.agent == original.snapshot()
        assert [session.id for session in sessions] == [result.id]
        assert (await creator.get(result.id)).agent == scoped.snapshot()
    else:
        assert isinstance(result, AgentNotFound)
        assert sessions == ()
    with pytest.raises(AgentNotFound):
        await creator.create_for_agent(original.id, workspace_id="other")
    assert (await creator.list(limit=10, agent_id=original.id)).items == sessions


async def test_concurrent_inline_creates_share_one_successor(db_path: str) -> None:
    first = SqliteSessionStore(db_path)
    second = SqliteSessionStore(db_path)
    original = await first.create(AGENT)
    await first.archive_agent(AGENT.id)
    other_config = replace(AGENT, system_prompt="Different", backend_id="other")
    one, two = await asyncio.gather(first.create(AGENT), second.create(other_config))

    successor_id = one.agent_id
    assert successor_id not in (None, AGENT.id)
    assert two.agent_id == successor_id
    assert one.agent == replace(AGENT, id=successor_id)
    assert two.agent == replace(other_config, id=successor_id)
    reopened = SqliteSessionStore(db_path)
    assert not (await reopened.get_agent(successor_id)).archived
    assert (await reopened.get_agent(AGENT.id)).archived
    assert (await reopened.get(original.id)).agent_id == AGENT.id
    current = (await reopened.get(two.id)).agent
    assert (await reopened.get(one.id)).agent == current
    assert (await reopened.get(two.id)).agent == current
    assert (await reopened.create(AGENT)).agent_id == successor_id
    assert (await reopened.get(one.id)).agent == replace(AGENT, id=successor_id)
    assert (await reopened.get(two.id)).agent == replace(AGENT, id=successor_id)


async def test_file_mode_is_0600(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    await store.create(AGENT)
    await store.aclose()

    mode = os.stat(db_path).st_mode & 0o777
    assert mode == 0o600
    dir_mode = os.stat(os.path.dirname(db_path)).st_mode & 0o777
    assert dir_mode == 0o700


async def test_unknown_session_raises(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    with pytest.raises(SessionNotFound):
        await store.get("missing")


async def test_authors_survive_close_and_reopen(db_path: str) -> None:
    author = Author(kind="human", id="local-human")
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id,
        [UserMessage(id="m1", content=(TextPart("hello"),), author=author)],
        expected_count=0,
    )
    await store.aclose()

    reopened = SqliteSessionStore(db_path)
    got = await reopened.get(session.id)
    assert got.messages[0].author == author
    await reopened.aclose()
