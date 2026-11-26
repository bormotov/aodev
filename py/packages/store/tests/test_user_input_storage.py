"""Persistence and migration for durable user-input continuations."""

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
from aodev_core.user_input import (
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


async def _seed_turn(store):
    """Create a session whose running turn has committed the ask_user call."""
    agent = await store.create_agent(Agent("agent", "Agent"))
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
            id="turn-1",
            session_id=session.id,
            status="running",
            backend_id="stub",
            input_message_id="m-1",
            started_at="2026-11-27T10:00:00Z",
        )
    )
    return session, call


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
    assert await store.schema_version() == 16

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
