"""Version 37 membership and attribution migration over a real version-36 database."""

import sqlite3

import pytest
from aodev_core.agent_roles import AgentRole
from aodev_core.authors import (
    agent_author,
    builtin_tool_author,
    local_human_author,
    runtime_author,
    unknown_author,
)
from aodev_core.change_plans import ChangePlanEvent, ChangePlanStatus
from aodev_core.domain import (
    Agent,
    AssistantMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from aodev_core.errors import StorageError
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

pytestmark = pytest.mark.asyncio

TIMESTAMP = "2026-01-01T00:00:00Z"


async def _seed_v36(path, monkeypatch):
    """Create a version-36 database with roles, mixed history and retained events."""
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", sqlite_store.SESSION_ROLES_SCHEMA_VERSION)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                entry
                for entry in migrations
                if entry[0] <= sqlite_store.SESSION_ROLES_SCHEMA_VERSION
            ),
        )
        store = SqliteSessionStore(path)
        agent = await store.create_agent(Agent("agent-1", "Agent"))
        active = await store.create_role(AgentRole("role-active", "Active"))
        archived = await store.create_role(AgentRole("role-archived", "Archived"))
        await store.archive_role(archived.id)
        session = await store.create_for_agent(agent.id)
        empty = await store.create_for_agent(agent.id)
        await store.append(
            session.id,
            [
                UserMessage("human", (TextPart("hello"),), author=local_human_author()),
                AssistantMessage(
                    "call",
                    (TextPart("checking"),),
                    tool_calls=(ToolCall(id="call-1", name="echo"),),
                    author=agent_author("agent-1"),
                ),
                ToolMessage(
                    "result-unique",
                    "call-1",
                    (TextPart("checked"),),
                    author=builtin_tool_author("echo"),
                ),
                ToolMessage(
                    "orphan",
                    "missing-call",
                    (TextPart("orphan"),),
                    author=builtin_tool_author("echo"),
                ),
                AssistantMessage(
                    "dup-1",
                    (TextPart("first"),),
                    tool_calls=(ToolCall(id="dup", name="echo"),),
                    author=agent_author("agent-1"),
                ),
                AssistantMessage(
                    "dup-2",
                    (TextPart("second"),),
                    tool_calls=(ToolCall(id="dup", name="echo"),),
                    author=agent_author("agent-1"),
                ),
                ToolMessage(
                    "result-ambiguous",
                    "dup",
                    (TextPart("which?"),),
                    author=builtin_tool_author("echo"),
                ),
                UserMessage("unknown", (TextPart("legacy"),), author=unknown_author("user")),
                UserMessage(
                    "notice", (TextPart("automatic"),), author=runtime_author("turn-runner")
                ),
                AssistantMessage(
                    "other-agent", (TextPart("foreign"),), author=agent_author("agent-2")
                ),
            ],
        )
        await store.aclose()

    with sqlite3.connect(path) as db:
        # An unavailable role reference is retained even though it cannot be
        # selected when a chat is created.
        db.executemany(
            "INSERT INTO session_roles (session_id, role_id, position) VALUES (?, ?, ?)",
            [(session.id, active.id, 0), (session.id, archived.id, 1)],
        )
        # Delegated input is user-role history authored by another agent.
        db.execute(
            "UPDATE messages SET delegation_json = ? WHERE session_id = ? AND id = 'unknown'",
            (
                '{"id":"assign-1","parent_session_id":"p","child_session_id":"c",'
                '"executor_id":"agent-2","status":"active","depth":1}',
                session.id,
            ),
        )
        db.execute(
            "INSERT INTO command_invocations "
            "(id, session_id, name, source, created_at, turn_id, user_message_id, status) "
            "VALUES ('inv-1', ?, 'search', 'project', ?, NULL, 'human', 'done')",
            (session.id, TIMESTAMP),
        )
        db.execute(
            "INSERT INTO change_plans "
            "(id, session_id, turn_id, proposer_id, reviewer_id, payload_json, created_at, "
            "status, sort_created_at) "
            "VALUES ('plan-1', ?, 'turn-1', 'agent-1', 'local-human', '{}', ?, "
            "'pending_review', ?)",
            (session.id, TIMESTAMP, TIMESTAMP),
        )
        db.executemany(
            "INSERT INTO change_plan_events "
            "(sequence, plan_id, session_id, reviewer_id, status, recorded_at) "
            "VALUES (?, 'plan-1', ?, 'local-human', ?, ?)",
            [(1, session.id, "pending_review", TIMESTAMP), (2, session.id, "applied", TIMESTAMP)],
        )
    return agent, active, archived, session, empty


async def test_v36_upgrade_moves_membership_and_backfills_only_clear_evidence(
    tmp_path, monkeypatch
):
    path = tmp_path / "sessions.db"
    agent, active, archived, session, empty = await _seed_v36(path, monkeypatch)

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    restored = await store.get(session.id)
    members = {participant.kind: participant for participant in restored.participants}
    assert set(members) == {"user", "agent"}
    assert len({participant.id for participant in restored.participants}) == 2
    assert members["user"].agent_id is None
    assert members["agent"].agent_id == agent.id
    # Ordered references, including the unavailable archived role, moved intact.
    assert members["agent"].role_ids == (active.id, archived.id)
    assert restored.role_ids == (active.id, archived.id)

    empty_session = await store.get(empty.id)
    assert {participant.kind for participant in empty_session.participants} == {
        "user",
        "agent",
    }
    assert empty_session.role_ids == ()

    messages = {message.id: message for message in restored.messages}
    user_id, agent_id = members["user"].id, members["agent"].id
    assert messages["human"].participant_id == user_id
    assert messages["call"].participant_id == agent_id
    assert messages["call"].tool_calls[0].participant_id == agent_id
    assert messages["result-unique"].participant_id == agent_id
    for unassigned in (
        "orphan",
        "result-ambiguous",
        "unknown",
        "notice",
        "other-agent",
    ):
        assert messages[unassigned].participant_id is None
    # Ambiguous duplicate call IDs leave the assistant messages themselves
    # attributed, but never the ambiguous result.
    assert messages["dup-1"].participant_id == messages["dup-2"].participant_id == agent_id

    # Existing metadata, authors, content, ordering and call linkage survive.
    assert messages["human"].author == local_human_author()
    assert messages["result-unique"].author == builtin_tool_author("echo")
    assert messages["result-unique"].tool_call_id == "call-1"
    assert messages["human"].text == "hello"
    assert [message.id for message in restored.messages] == [
        "human",
        "call",
        "result-unique",
        "orphan",
        "dup-1",
        "dup-2",
        "result-ambiguous",
        "unknown",
        "notice",
        "other-agent",
    ]
    assert messages["unknown"].delegation is not None

    invocation = (await store.list_command_invocations(session.id, 10)).items[0]
    assert invocation.participant_id == user_id
    events = await store.list_session_feed_events(session.id, "local-human", after=0)
    plans = {event.status: event for event in events if isinstance(event, ChangePlanEvent)}
    assert plans[ChangePlanStatus.PENDING_REVIEW].participant_id == agent_id
    assert plans[ChangePlanStatus.APPLIED].participant_id == user_id

    # Reopening at the current version repeats no migration and reuses the
    # existing verified backup.
    backup = path.with_suffix(".db.bak-36")
    assert backup.exists()
    stamp = backup.stat().st_mtime_ns
    await store.aclose()
    reopened = SqliteSessionStore(path)
    assert (await reopened.get(session.id)).participants == restored.participants
    assert backup.stat().st_mtime_ns == stamp
    await reopened.aclose()


async def test_v36_upgrade_rolls_back_when_backup_verification_fails(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    await _seed_v36(path, monkeypatch)

    async def fail(conn, version):
        raise StorageError("pre-migration backup verification failed")

    monkeypatch.setattr(SqliteSessionStore, "_verify_migration_backup", staticmethod(fail))
    with pytest.raises(StorageError):
        await SqliteSessionStore(path).schema_version()
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (36,)
        assert (
            db.execute("SELECT 1 FROM sqlite_master WHERE name = 'session_participants'").fetchone()
            is None
        )
        assert db.execute("SELECT COUNT(*) FROM session_roles").fetchone() == (2,)
    assert not path.with_suffix(".db.bak-36").exists()


async def test_new_invocations_and_plan_events_record_membership(tmp_path):
    from aodev_core.change_plans import PendingChangePlan
    from aodev_core.command_history import CommandInvocation

    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent = await store.create_agent(Agent("agent-1", "Agent"))
    session = await store.create_for_agent(agent.id)
    members = {participant.kind: participant for participant in session.participants}

    plan = PendingChangePlan(
        "plan",
        session.id,
        "turn",
        agent.id,
        "reviewer",
        '{"items":[{"key":"w"}]}',
        TIMESTAMP,
    )
    assert await store.create_change_plan(plan)
    events = await store.list_session_feed_events(session.id, "reviewer", after=0)
    submitted = next(event for event in events if isinstance(event, ChangePlanEvent))
    assert submitted.status is ChangePlanStatus.PENDING_REVIEW
    assert submitted.participant_id == members["agent"].id

    assert await store.decline_change_plan("plan", "reviewer")
    events = await store.list_session_feed_events(session.id, "reviewer", after=0)
    declined = next(
        event
        for event in events
        if isinstance(event, ChangePlanEvent) and event.status is ChangePlanStatus.DECLINED
    )
    assert declined.participant_id == members["user"].id

    await store.append(
        session.id,
        [
            UserMessage(
                "human",
                (TextPart("find it"),),
                author=local_human_author(),
                participant_id=members["user"].id,
            )
        ],
    )
    invocation = CommandInvocation(
        "inv", session.id, "search", "project", TIMESTAMP, user_message_id="human"
    )
    await store.begin_command_invocation(invocation, "owner")
    stored = (await store.list_command_invocations(session.id, 10)).items[0]
    assert stored.participant_id == members["user"].id
    await store.aclose()
