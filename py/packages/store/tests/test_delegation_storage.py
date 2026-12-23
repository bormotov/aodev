"""Schema upgrade and durable invariants for delegated assignments."""

import asyncio
import sqlite3

import pytest
from aodev_core.authors import local_human_author, runtime_author
from aodev_core.delegation import (
    AssignmentDisposition,
    AssignmentStatus,
    DelegationExecutor,
    DelegationSettings,
)
from aodev_core.domain import Agent, AgentConfig, Turn
from aodev_core.errors import SessionBranchError, ToolArgumentError
from aodev_store import sqlite as sqlite_store
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


async def test_upgrade_preserves_existing_branches(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 28)
        old.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 28)
        )
        store = SqliteSessionStore(path)
        root = await store.create(AgentConfig("architect", "Architect"))
        branch = await store.admit_branch(
            root.id,
            local_human_author(),
            {
                "kind": "text",
                "operation_id": "existing-branch",
                "expected_boundary": await store.branch_boundary(root.id),
                "text": "Existing work",
            },
            workspace_id=None,
            backend_ids=frozenset({"stub"}),
        )

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    child = await store.get(branch.session_id)
    assert child.lineage.parent_session_id == root.id
    assert child.assignment is None
    assert child.role_ids == ()
    assert child.messages[0].text == "Existing work"
    with sqlite3.connect(path.with_suffix(".db.bak-28")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (28,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA foreign_key_check").fetchall() == []

    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO delegation_turn_dispatch VALUES ('missing-turn')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO delegation_results (parent_session_id, assignment_id, outcome_json)
                VALUES ('missing-parent', 'result', '{}')
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO delegated_assignments
                (id, child_session_id, parent_session_id, executor_id, depth, depth_ceiling, status)
                VALUES (?, ?, ?, ?, 1, 2, 'completed')
                """,
                ("assignment", child.id, root.id, child.agent_id),
            )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


async def admit(store, parent, call_id, executor_id="worker", task="Specific assignment"):
    session = await store.get(parent.session_id)
    return await store.admit_delegation(
        parent,
        session.agent_id,
        call_id,
        executor_id,
        task,
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )


async def start_architect(store, *, ceiling=2):
    await store.create_agent(
        Agent(
            "architect",
            "Architect",
            delegation=DelegationSettings(
                (DelegationExecutor("worker", "Investigate a topic"),), max_depth=ceiling
            ),
        ),
    )
    session = await store.create_for_agent("architect")
    turn = Turn("architect-turn", session.id, "running", backend_id="stub")
    await store.create_turn(turn)
    return turn


async def test_capacity_is_per_session_and_launch_replays(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(Agent("worker", "Worker"))
    parent = await start_architect(store)
    first = await admit(store, parent, "first")
    second = await admit(store, parent, "second")
    assert first[0].child_session_id != second[0].child_session_id
    assert await admit(store, parent, "first") == first
    with pytest.raises(ToolArgumentError, match="different arguments"):
        await admit(store, parent, "first", task="Other assignment")
    with pytest.raises(ToolArgumentError, match="unavailable"):
        await admit(store, parent, "unlisted", "architect")

    raced = await asyncio.gather(
        admit(store, parent, "third"),
        admit(store, parent, "fourth"),
        return_exceptions=True,
    )
    errors = [item for item in raced if isinstance(item, ToolArgumentError)]
    assert len(errors) == 1 and "3 active assignments, limit 3" in str(errors[0])
    separate = await store.create_for_agent("architect")
    separate_turn = Turn("separate-turn", separate.id, "running", backend_id="stub")
    await store.create_turn(separate_turn)
    assert (await admit(store, separate_turn, "first"))[0].depth == 1


@pytest.mark.parametrize(("parent_limit", "worker_limit"), [(2, 2), (2, 8), (8, 2)])
async def test_self_delegation_respects_inherited_and_local_limits(
    tmp_path, parent_limit, worker_limit
):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(
        Agent(
            "worker",
            "Worker",
            delegation=DelegationSettings(
                (DelegationExecutor("worker", "Independent review"),), max_depth=worker_limit
            ),
        )
    )
    parent = await start_architect(store, ceiling=parent_limit)
    _, worker = await admit(store, parent, "first")
    assert (await store.get(worker.session_id)).role_ids == ()
    grandchild, turn = await admit(store, worker, "second")
    assert grandchild.depth == 2
    with pytest.raises(ToolArgumentError, match="depth 3 exceeds the limit of 2"):
        await admit(store, turn, "third")


async def test_stop_between_turns_preserves_descendants_and_releases_capacity(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(
        Agent(
            "worker",
            "Worker",
            delegation=DelegationSettings((DelegationExecutor("worker", "Independent review"),)),
        )
    )
    parent = await start_architect(store)
    first, worker = await admit(store, parent, "first")
    await admit(store, parent, "second")
    await admit(store, parent, "third")
    grandchild, grandchild_turn = await admit(store, worker, "nested")
    assert await store.finish_turn(
        worker.id, status="finished", assignment_disposition=AssignmentDisposition(None)
    )
    with pytest.raises(ToolArgumentError, match="limit 3"):
        await admit(store, parent, "fourth")
    outcome, stopped_turn = await store.stop_delegation(first.child_session_id)
    assert outcome.status is AssignmentStatus.cancelled and stopped_turn is None
    assert (
        await store.get(grandchild.child_session_id)
    ).assignment.status is AssignmentStatus.active
    assert (await store.get_turn(grandchild_turn.id)).status == "running"
    assert await store.stop_delegation(first.child_session_id) == (outcome, None)
    assert (await admit(store, parent, "fourth"))[0].status is AssignmentStatus.active


async def test_stop_and_finish_commit_one_disposition(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(Agent("worker", "Worker"))
    parent = await start_architect(store)
    assignment, worker = await admit(store, parent, "call")
    finished, (outcome, _) = await asyncio.gather(
        store.finish_turn(
            worker.id,
            status="finished",
            assignment_disposition=AssignmentDisposition(
                AssignmentStatus.completed, result="Found the answer."
            ),
        ),
        store.stop_delegation(assignment.child_session_id),
    )
    assert outcome.status is (
        AssignmentStatus.completed if finished else AssignmentStatus.cancelled
    )
    assert (await store.get(assignment.child_session_id)).assignment == outcome


async def test_each_terminal_state_has_one_envelope_across_reopen(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    await store.create_agent(Agent("worker", "Worker"))
    parent = await start_architect(store)
    first, completed = await admit(store, parent, "first")
    second, failed = await admit(store, parent, "second")
    third, _ = await admit(store, parent, "third")
    success = AssignmentDisposition(AssignmentStatus.completed, result="Result")
    assert await store.finish_turn(completed.id, status="finished", assignment_disposition=success)
    assert await store.finish_turn(failed.id, status="failed", reason="backend_error")
    await store.stop_delegation(third.child_session_id)

    reopened = SqliteSessionStore(path)
    assert not await reopened.finish_turn(
        completed.id, status="finished", assignment_disposition=success
    )
    for assignment in (first, second, third):
        await reopened.stop_delegation(assignment.child_session_id)
    async with reopened._connect() as conn:
        outcome = await reopened._next_delegation_result(conn, parent.session_id)
        assert outcome.assignment.id == first.id
        assert outcome.assignment.result == "Result"
        rows = await (
            await conn.execute(
                "SELECT assignment_id, json_extract(outcome_json, '$.status') "
                "FROM delegation_results ORDER BY sequence"
            )
        ).fetchall()
    assert [tuple(row) for row in rows] == [
        (first.id, "completed"),
        (second.id, "failed"),
        (third.id, "cancelled"),
    ]


async def test_results_reserve_distinct_parent_turns_in_commit_order(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(Agent("worker", "Worker"))
    parent = await start_architect(store)
    assignments = [await admit(store, parent, f"call-{index}") for index in range(3)]
    for assignment, _ in reversed(assignments):
        await store.stop_delegation(assignment.child_session_id)
    backends = frozenset({"stub"})
    assert await store.pending_delegation_parents() == (parent.session_id,)
    assert await store.admit_delegation_result(parent.session_id, backend_ids=backends) is None
    await store.finish_turn(parent.id, status="finished")
    branch = await store.admit_branch(
        parent.session_id,
        local_human_author(),
        {
            "kind": "text",
            "operation_id": "while-pending",
            "expected_boundary": await store.branch_boundary(parent.session_id),
            "text": "Branch",
        },
        workspace_id=None,
        backend_ids=backends,
    )
    assert await store.admit_delegation_result(branch.session_id, backend_ids=backends) is None
    turns = []
    for assignment, _ in reversed(assignments):
        turn = await store.admit_delegation_result(parent.session_id, backend_ids=backends)
        assert turn is not None
        turns.append(turn.id)
        assert await store.admit_delegation_result(parent.session_id, backend_ids=backends) is None
        message = (await store.get(parent.session_id)).messages[-1]
        assert message.id == turn.input_message_id
        assert message.delegation.id == assignment.id
        await store.finish_turn(turn.id, status="finished")
    assert len(set(turns)) == 3
    assert not await store.pending_delegation_parents()
    assert [m.text for m in (await store.get(branch.session_id)).messages] == ["Branch"]


async def test_late_child_result_is_transcript_only_in_terminal_parent(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(
        Agent(
            "worker",
            "Worker",
            delegation=DelegationSettings((DelegationExecutor("worker", "Independent review"),)),
        )
    )
    parent = await start_architect(store)
    assignment, worker = await admit(store, parent, "child")
    child, child_turn = await admit(store, worker, "grandchild")
    await store.stop_delegation(assignment.child_session_id)
    await store.finish_turn(
        child_turn.id,
        status="finished",
        assignment_disposition=AssignmentDisposition(
            AssignmentStatus.completed, result="Late result"
        ),
    )
    assert await store.admit_delegation_result(worker.session_id, backend_ids=frozenset()) is None
    assert await store.active_turn_for_session(worker.session_id) is None
    messages = (await store.get(worker.session_id)).messages
    assert messages[-1].delegation.id == child.id
    assert messages[-1].delegation.result == "Late result"
    assert await store.admit_delegation_result(worker.session_id, backend_ids=frozenset()) is None
    assert (await store.get(worker.session_id)).messages == messages


async def test_recovery_preserves_reserved_turns_and_terminalizes_claimed_worker(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    await store.create_agent(Agent("worker", "Worker"))
    parent = await start_architect(store)
    _, pending = await admit(store, parent, "pending")
    claimed, executing = await admit(store, parent, "claimed")
    assert await store.claim_delegation_dispatch(executing.id)
    orphan = {
        "reason": "server_restarted",
        "detail": "prior process exited",
        "finished_at": "2026-12-13T00:00:00+00:00",
        "source": runtime_author("turn-runner"),
    }
    restarted = SqliteSessionStore(path)
    assert await restarted.mark_orphans(**orphan) == 2
    assert await restarted.delegation_dispatches() == (pending,)
    assert (
        await restarted.get(claimed.child_session_id)
    ).assignment.status is AssignmentStatus.failed
    assert await restarted.mark_orphans(**orphan) == 0

    backends = frozenset({"stub"})
    delivery = await restarted.admit_delegation_result(parent.session_id, backend_ids=backends)
    assert delivery is not None
    reopened = SqliteSessionStore(path)
    assert await reopened.mark_orphans(**orphan) == 0
    assert {t.id for t in await reopened.delegation_dispatches()} == {pending.id, delivery.id}
    assert await reopened.admit_delegation_result(parent.session_id, backend_ids=backends) is None
    messages = (await reopened.get(parent.session_id)).messages
    assert [m.id for m in messages] == [delivery.input_message_id]
    assert messages[0].delegation.id == claimed.id


async def test_result_admission_rollback_retains_queue_and_terminal_commit_is_atomic(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    await store.create_agent(Agent("worker", "Worker"))
    parent = await start_architect(store)
    assignment, worker = await admit(store, parent, "child")
    await store.finish_turn(parent.id, status="finished")
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TRIGGER crash_result BEFORE INSERT ON delegation_results "
            "BEGIN SELECT RAISE(ABORT, 'interrupted terminal commit'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="interrupted terminal commit"):
        await store.finish_turn(worker.id, status="failed")
    assert (
        await store.get(assignment.child_session_id)
    ).assignment.status is AssignmentStatus.active
    assert (await store.get_turn(worker.id)).status == "running"
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER crash_result")
    assert await store.finish_turn(worker.id, status="failed")
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TRIGGER crash_dispatch BEFORE INSERT ON delegation_turn_dispatch "
            "BEGIN SELECT RAISE(ABORT, 'interrupted reservation'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="interrupted reservation"):
        await store.admit_delegation_result(parent.session_id, backend_ids=frozenset({"stub"}))
    assert (await store.get(parent.session_id)).messages == ()
    assert await store.pending_delegation_parents() == (parent.session_id,)
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER crash_dispatch")
    delivery = await store.admit_delegation_result(
        parent.session_id, backend_ids=frozenset({"stub"})
    )
    assert delivery is not None
    assert len((await store.get(parent.session_id)).messages) == 1


async def test_active_assignments_recheck_recursive_deletion_and_keep_history(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(
        Agent(
            "worker",
            "Worker",
            delegation=DelegationSettings((DelegationExecutor("worker", "Independent review"),)),
        )
    )
    original = await start_architect(store)
    await store.finish_turn(original.id, status="finished")
    _, confirmation = await store.preview_deletion(original.session_id, None)
    parent = Turn("launch-after-preview", original.session_id, "running", backend_id="stub")
    await store.create_turn(parent)
    first, worker = await admit(store, parent, "worker")
    deep, _ = await admit(store, worker, "grandchild")
    await store.finish_turn(
        worker.id, status="finished", assignment_disposition=AssignmentDisposition(None)
    )
    await store.finish_turn(parent.id, status="finished")
    with pytest.raises(SessionBranchError, match="session_active_assignments") as raced:
        await store.delete(parent.session_id, confirmation=confirmation)
    assert raced.value.blocking_session_ids == (deep.child_session_id, first.child_session_id)
    assert await store.count_sessions() == 3

    await store.stop_delegation(deep.child_session_id)
    with pytest.raises(SessionBranchError, match="session_active_assignments") as preview:
        await store.preview_deletion(parent.session_id, None)
    assert preview.value.blocking_session_ids == (first.child_session_id,)
    with pytest.raises(SessionBranchError, match="session_active_assignments"):
        await store.delete(first.child_session_id)
    await store.stop_delegation(first.child_session_id)
    count, eligible = await store.preview_deletion(parent.session_id, None)
    assert count == 3
    await store.delete(parent.session_id, confirmation=eligible)
    assert await store.count_sessions() == 0


async def test_self_delegation_records_keep_no_local_participant(tmp_path):
    from aodev_core.authors import agent_author

    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(
        Agent(
            "worker",
            "Worker",
            delegation=DelegationSettings(
                (DelegationExecutor("worker", "Self review"),), max_depth=2
            ),
        )
    )
    parent_session = await store.create_for_agent("worker")
    parent_turn = Turn("parent-turn", parent_session.id, "running", backend_id="stub")
    await store.create_turn(parent_turn)
    assignment, worker_turn = await admit(store, parent_turn, "self-call", executor_id="worker")
    worker = await store.get(worker_turn.session_id)
    assert worker.agent_participant.agent_id == "worker"
    launch = next(
        message for message in worker.messages if message.id == worker_turn.input_message_id
    )
    assert launch.author == agent_author("worker")
    assert launch.participant_id is None
    assert launch.delegation is not None and launch.delegation.id == assignment.id

    assert await store.finish_turn(parent_turn.id, status="finished")
    await store.finish_turn(
        worker_turn.id,
        status="finished",
        assignment_disposition=AssignmentDisposition(
            AssignmentStatus.completed, result="Self review done"
        ),
    )
    delivery = await store.admit_delegation_result(
        parent_session.id, backend_ids=frozenset({"stub"})
    )
    assert delivery is not None
    delivered = (await store.get(parent_session.id)).messages[-1]
    assert delivered.author == agent_author("worker")
    assert delivered.participant_id is None
    assert delivered.delegation is not None
    assert delivered.delegation.result == "Self review done"
