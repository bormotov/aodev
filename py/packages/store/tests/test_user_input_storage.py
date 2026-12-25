"""Persistence and migration for durable user-input continuations."""

import json
import sqlite3

import pytest
from aodev_core.authors import builtin_tool_author, local_human_author
from aodev_core.domain import (
    Agent,
    AssistantMessage,
    GenerationInfo,
    TextPart,
    ToolCall,
    Turn,
    UserMessage,
)
from aodev_core.errors import StorageError
from aodev_core.user_input import (
    UserInputOutcome,
    UserInputPhase,
    build_user_input_request,
    parse_user_input_submission,
)
from aodev_store import sqlite as sqlite_store
from aodev_store.sessions import InMemorySessionStore
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio

QUESTIONS = {
    "questions": [
        {
            "text": "Deploy where?",
            "mode": "single",
            "options": [{"label": "Staging"}, {"label": "Production"}],
        }
    ]
}


class SequentialIds:
    """A deterministic identifier generator."""

    def __init__(self, prefix: str = "id") -> None:
        self._prefix = prefix
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"{self._prefix}-{self._count}"


def _request(request_id: str = "req-1"):
    return build_user_input_request(QUESTIONS, request_id=request_id, ids=SequentialIds("q"))


def _answer(request):
    return parse_user_input_submission(
        request,
        {
            "request_id": request.id,
            "answers": [{"question_id": request.questions[0].id, "text": "staging"}],
        },
    )


async def _seed_turn(store, turn_id: str = "turn-1", *, agent_name: str = "agent"):
    """Create a session whose running turn has committed the ask_user call."""
    agent = await store.create_agent(Agent(agent_name, agent_name))
    session = await store.create_for_agent(agent.id)
    await store.append(
        session.id,
        [UserMessage(id="m-1", content=(TextPart("go"),), author=local_human_author())],
    )
    call = ToolCall(id="call-1", name="ask_user", arguments=QUESTIONS)
    await store.append(
        session.id,
        [
            AssistantMessage(
                id="m-2",
                content=(),
                tool_calls=(call,),
                generation=GenerationInfo(backend_id="stub"),
            )
        ],
    )
    await store.create_turn(
        Turn(
            id=turn_id,
            session_id=session.id,
            status="running",
            backend_id="stub",
            input_message_id="m-1",
            started_at="2026-11-27T10:00:00Z",
        )
    )
    return session, call


async def _seed_v37(path, monkeypatch):
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 37)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(entry for entry in sqlite_store.MIGRATIONS if entry[0] <= 37),
        )
        store = SqliteSessionStore(path)
        session, call = await _seed_turn(store)
        checkpoint = await store.publish_user_input(
            "turn-1",
            session_id=session.id,
            request=_request(),
            call_id=call.id,
            actor=local_human_author(),
            history_position=2,
            continuation={"step": 1},
        )
        await store.aclose()
    with sqlite3.connect(path) as db:
        db.execute(
            """UPDATE sessions SET compaction_summary = 'Earlier context',
               compaction_boundary_id = 'm-1', compaction_created_at = ? WHERE id = ?""",
            (checkpoint.created_at, session.id),
        )
    return session, checkpoint


async def test_v38_migrates_compaction_and_preserves_suspended_turn(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    session, checkpoint = await _seed_v37(path, monkeypatch)
    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await store.get_user_input("turn-1") == checkpoint
    turn = await store.active_turn_for_session(session.id)
    assert turn is not None and turn.id == "turn-1" and turn.execution is None
    assert session.agent_participant is not None
    await store.aclose()

    backup = path.with_suffix(".db.bak-37")
    with sqlite3.connect(backup) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (37,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT compaction_boundary_id FROM sessions").fetchone() == ("m-1",)
        assert db.execute("SELECT phase FROM user_input_checkpoints").fetchone() == ("pending",)
    stamp = backup.stat().st_mtime_ns

    with sqlite3.connect(path) as db:
        state = db.execute(
            "SELECT participant_id, compaction_summary, compaction_boundary_id,"
            " compaction_created_at, prompt_tokens, completion_tokens, context_size_bytes"
            " FROM participant_state"
        ).fetchall()
        assert state == [
            (
                session.agent_participant.id,
                "Earlier context",
                "m-1",
                checkpoint.created_at,
                None,
                None,
                None,
            )
        ]
        assert db.execute("SELECT id, turn_id FROM messages ORDER BY seq").fetchall() == [
            ("m-1", None),
            ("m-2", None),
        ]
        db.execute("UPDATE messages SET turn_id = 'turn-1' WHERE id = 'm-2'")

    reopened = SqliteSessionStore(path)
    assert await reopened.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await reopened.get_user_input("turn-1") == checkpoint
    assert [message.turn_id for message in (await reopened.get(session.id)).messages] == [
        None,
        "turn-1",
    ]
    await reopened.aclose()
    assert backup.stat().st_mtime_ns == stamp
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id, turn_id FROM messages ORDER BY seq").fetchall() == [
            ("m-1", None),
            ("m-2", "turn-1"),
        ]


async def test_v38_aborts_on_missing_checkpoint_owner(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    session, _ = await _seed_v37(path, monkeypatch)
    with sqlite3.connect(path) as db:
        db.execute(
            "DELETE FROM session_participants WHERE session_id = ? AND kind = 'agent'",
            (session.id,),
        )
    with pytest.raises(StorageError):
        await SqliteSessionStore(path).schema_version()
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (37,)
        assert db.execute("SELECT compaction_boundary_id FROM sessions").fetchone() == ("m-1",)
        assert (
            db.execute("SELECT name FROM sqlite_master WHERE name = 'participant_state'").fetchone()
            is None
        )
    assert path.with_suffix(".db.bak-37").is_file()


async def test_user_input_migration_preserves_transcript_and_turns(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 15)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] < 16),
        )
        store = SqliteSessionStore(path)
        session, _ = await _seed_turn(store)
        await store.aclose()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION

    stored = await store.get(session.id)
    assert [(message.id, message.role) for message in stored.messages] == [
        ("m-1", "user"),
        ("m-2", "assistant"),
    ]
    assert stored.messages[1].tool_calls[0].id == "call-1"
    turn = await store.get_turn("turn-1")
    assert turn.status == "running"
    assert turn.session_id == session.id
    await store.aclose()

    with sqlite3.connect(tmp_path / "sessions.db.bak-15") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (15,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT COUNT(*) FROM messages").fetchone() == (2,)
        assert backup.execute("SELECT status FROM turns").fetchone() == ("running",)


async def test_pending_and_ready_continuations_survive_reopen(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session, call = await _seed_turn(store)
    request = _request()

    checkpoint = await store.publish_user_input(
        "turn-1",
        session_id=session.id,
        request=request,
        call_id=call.id,
        actor=local_human_author(),
        history_position=2,
    )
    assert checkpoint.phase is UserInputPhase.pending
    await store.aclose()

    reopened = SqliteSessionStore(path)
    pending = await reopened.get_user_input("turn-1")
    assert pending is not None
    assert pending.phase is UserInputPhase.pending
    assert pending.request == request
    assert pending.call_id == "call-1"
    assert pending.actor == local_human_author()
    assert pending.history_position == 2

    answer = _answer(request)
    result = await reopened.commit_user_input_answer(
        "turn-1",
        request_id=request.id,
        answer=answer,
        actor=local_human_author(),
        producer=builtin_tool_author("ask_user"),
    )
    assert result is not None
    await reopened.aclose()

    ready_store = SqliteSessionStore(path)
    ready = await ready_store.get_user_input("turn-1")
    assert ready is not None
    assert ready.phase is UserInputPhase.ready
    assert ready.answer == answer

    claimed = await ready_store.claim_user_input("turn-1")
    assert claimed is not None
    assert claimed.answer == answer
    assert await ready_store.get_user_input("turn-1") is None
    await ready_store.aclose()

    consumed = SqliteSessionStore(path)
    assert await consumed.get_user_input("turn-1") is None
    assert await consumed.list_user_input() == ()
    await consumed.aclose()


@pytest.mark.parametrize("persistent", [False, True])
async def test_continuation_stores_the_resume_payload(tmp_path, persistent):
    store = SqliteSessionStore(tmp_path / "sessions.db") if persistent else InMemorySessionStore()
    session, call = await _seed_turn(store)
    request = _request()

    checkpoint = await store.publish_user_input(
        "turn-1",
        session_id=session.id,
        request=request,
        call_id=call.id,
        actor=local_human_author(),
        history_position=2,
        continuation={"version": 1, "step": 3},
    )

    assert checkpoint.continuation == {"version": 1, "step": 3}
    assert (await store.get_user_input("turn-1")).continuation == {"version": 1, "step": 3}
    assert [item.turn_id for item in await store.list_user_input()] == ["turn-1"]
    if persistent:
        await store.aclose()
        store = SqliteSessionStore(tmp_path / "sessions.db")
        assert (await store.get_user_input("turn-1")).continuation == {"version": 1, "step": 3}
        await store.aclose()


async def test_resolution_records_migrate_and_survive_restart(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    pending_request = _request("req-1")
    ready_request = _request("req-2")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 16)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] < 17),
        )
        store = SqliteSessionStore(path)
        pending_session, pending_call = await _seed_turn(
            store, turn_id="turn-1", agent_name="pending-agent"
        )
        await store.publish_user_input(
            "turn-1",
            session_id=pending_session.id,
            request=pending_request,
            call_id=pending_call.id,
            actor=local_human_author(),
            history_position=2,
        )
        ready_session, ready_call = await _seed_turn(
            store, turn_id="turn-2", agent_name="ready-agent"
        )
        await store.publish_user_input(
            "turn-2",
            session_id=ready_session.id,
            request=ready_request,
            call_id=ready_call.id,
            actor=local_human_author(),
            history_position=2,
        )
        # Complete the ready state exactly as the v16 layout stored it.
        await store.aclose()
        conn = sqlite3.connect(path)
        conn.execute(
            "UPDATE user_input_checkpoints SET phase = 'ready', answer_json = ? "
            "WHERE turn_id = 'turn-2'",
            (
                json.dumps(
                    {
                        "request_id": ready_request.id,
                        "answers": [
                            {"question_id": ready_request.questions[0].id, "text": "staging"}
                        ],
                    }
                ),
            ),
        )
        conn.commit()
        conn.close()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION

    # Existing pending and ready checkpoints migrate intact.
    pending = await store.get_user_input("turn-1")
    assert pending.phase is UserInputPhase.pending
    assert pending.request == pending_request
    assert pending.outcome is None
    ready = await store.get_user_input("turn-2")
    assert ready.phase is UserInputPhase.ready
    assert ready.request == ready_request
    assert ready.outcome is UserInputOutcome.answered

    # The ready checkpoint seeds resolution identity from its stored outcome.
    seeded = await store.get_user_input_resolution(ready_session.id, ready_request.id)
    assert seeded is not None
    assert seeded.turn_id == "turn-2"
    assert seeded.outcome is UserInputOutcome.answered
    assert seeded.actor == local_human_author()
    # An unknown request stays distinguishable from a resolved one.
    assert await store.get_user_input_resolution(ready_session.id, "req-unknown") is None
    await store.aclose()

    # Resolved requests remain identifiable after restart, including a
    # resolution written after the upgrade.
    reopened = SqliteSessionStore(path)
    reopened_record = await reopened.get_user_input_resolution(ready_session.id, ready_request.id)
    assert reopened_record is not None
    assert reopened_record.outcome is UserInputOutcome.answered
    assert (
        await reopened.dismiss_user_input(
            "turn-1",
            request_id=pending_request.id,
            actor=local_human_author(),
            producer=builtin_tool_author("ask_user"),
        )
        is not None
    )
    await reopened.aclose()

    restarted = SqliteSessionStore(path)
    record = await restarted.get_user_input_resolution(pending_session.id, pending_request.id)
    assert record is not None
    assert record.outcome is UserInputOutcome.dismissed
    assert record.turn_id == "turn-1"
    await restarted.aclose()

    # The verified pre-upgrade backup carries both checkpoints and has no
    # resolution records yet.
    with sqlite3.connect(tmp_path / "sessions.db.bak-16") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (16,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT COUNT(*) FROM user_input_checkpoints").fetchone() == (2,)
        assert (
            backup.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name = 'user_input_resolutions'"
            ).fetchone()
            is None
        )
