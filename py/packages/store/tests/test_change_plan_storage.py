import asyncio
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from aodev_core.change_plans import (
    ChangePlanApproval,
    ChangePlanStatus,
    DirectoryIdentity,
    PendingChangePlan,
    PlanItemState,
    PlanJournalEntry,
    RegisteredWorkspace,
)
from aodev_core.domain import Agent
from aodev_store import sqlite as sqlite_store
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


async def test_change_plan_migration_and_agent_metadata(tmp_path, monkeypatch):
    path = tmp_path / "session.db"
    agent = Agent("agent", "Agent")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 17)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 17)
        )
        store = SqliteSessionStore(path)
        await store.create_agent(agent)
        session = await store.create_for_agent(agent.id)

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await store.get_agent(agent.id) == agent
    await store.update_agent(replace(agent, change_plans_enabled=True))
    await store.create_agent(Agent("limited", "Limited", capability_ceiling=()))
    await store.create_agent(Agent("skills", "Skills", capability_ceiling=("load_skill",)))
    limited_session = await store.create_for_agent("limited")

    reopened = SqliteSessionStore(path)
    assert (await reopened.get(session.id)).agent.change_plans_enabled is True
    assert (await reopened.get(limited_session.id)).agent.capability_ceiling == ()
    assert (await reopened.get_agent("skills")).capability_ceiling == ("load_skill",)
    with sqlite3.connect(tmp_path / "session.db.bak-17") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (17,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT id FROM agents").fetchone() == (agent.id,)


async def test_change_plan_records_are_durable_and_append_only(tmp_path):
    path = tmp_path / "session.db"
    store = SqliteSessionStore(path)
    plan = PendingChangePlan(
        "plan",
        "session",
        "turn",
        "agent",
        "reviewer",
        '{"items":[{"key":"w"}]}',
        "2026-01-01T00:00:00Z",
    )
    approval = ChangePlanApproval(plan.id, plan.reviewer_id, "2026-01-01T00:01:00Z")
    intent = PlanJournalEntry(plan.id, "w", 0, PlanItemState.IN_PROGRESS, '{"stage":"pending"}')
    outcome = PlanJournalEntry(plan.id, "w", 1, PlanItemState.CREATED, '{"id":"w1"}')
    workspace = RegisteredWorkspace(
        "w1",
        "Work",
        "nested/work",
        str(tmp_path),
        DirectoryIdentity(1, 42),
        DirectoryIdentity(1, 2**64 - 1),
    )
    assert await store.create_change_plan(plan)
    assert not await store.create_change_plan(replace(plan, payload_json="{}"))
    assert not await store.append_change_plan_item(intent)
    assert await store.record_change_plan_approval(replace(approval, reviewer_id="foreign")) is None
    assert await store.record_change_plan_approval(approval) == approval
    assert not await store.append_change_plan_item(outcome)
    assert await store.append_change_plan_item(intent)
    assert (
        await asyncio.gather(
            store.append_change_plan_item(outcome), store.append_change_plan_item(outcome)
        )
    ).count(True) == 1
    assert not await store.append_change_plan_item(replace(intent, sequence=2))
    assert await store.create_registered_workspace(workspace)
    assert not await store.create_registered_workspace(replace(workspace, id="w2", name="Other"))

    reopened = SqliteSessionStore(path)
    assert await reopened.list_change_plans(plan.session_id, plan.reviewer_id) == (plan,)
    assert await reopened.list_change_plans(plan.session_id, "foreign") == ()
    assert await reopened.list_change_plans("foreign", plan.reviewer_id) == ()
    assert (
        await reopened.record_change_plan_approval(
            replace(approval, approved_at="2026-01-01T00:02:00Z")
        )
        == approval
    )
    assert await reopened.list_change_plan_items(plan.id) == (intent, outcome)
    assert await reopened.list_registered_workspaces() == (workspace,)


async def test_v18_plan_status_migration_and_audit_after_session_deletion(tmp_path, monkeypatch):
    path = tmp_path / "session.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 18)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 18)
        )
        store = SqliteSessionStore(path)
        await store.create_agent(Agent("agent", "Agent"))
        session = await store.create_for_agent("agent")
    plan = PendingChangePlan(
        "applied",
        session.id,
        "origin-turn",
        "agent",
        "reviewer",
        '{"items":[{"key":"second"},{"key":"first"}]}',
        "2026-01-01T00:00:00Z",
    )
    approved_at = "2026-01-01T00:01:00Z"
    with sqlite3.connect(path) as legacy:
        legacy.executemany(
            "INSERT INTO change_plans VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    key,
                    plan.session_id,
                    plan.turn_id,
                    plan.proposer_id,
                    plan.reviewer_id,
                    plan.payload_json,
                    plan.created_at,
                )
                for key in ("pending", "interrupted", "applied")
            ],
        )
        legacy.executemany(
            "INSERT INTO change_plan_approvals VALUES (?, ?, ?)",
            [(key, plan.reviewer_id, approved_at) for key in ("interrupted", "applied")],
        )
        legacy.executemany(
            "INSERT INTO change_plan_items VALUES (?, ?, ?, ?, ?)",
            [
                ("interrupted", "first", 0, "created", '{"resource_id":"partial"}'),
                ("interrupted", "second", 0, "in_progress", "{}"),
                ("interrupted", "unrelated", 0, "failed", "{}"),
                ("applied", "second", 0, "failed", '{"residual_directory":"nested/work"}'),
                ("applied", "first", 0, "created", '{"resource_id":"resource"}'),
            ],
        )

    store = SqliteSessionStore(path)
    review = await store.get_change_plan("pending", plan.reviewer_id)
    assert review is not None and review.status is ChangePlanStatus.PENDING_REVIEW
    assert review.approval is None
    review = await store.get_change_plan("interrupted", plan.reviewer_id)
    assert review is not None and review.status is ChangePlanStatus.APPLYING
    assert len(await store.list_change_plan_items("interrupted")) == 3
    assert await store.get_change_plan(plan.id, "foreign") is None
    applied = await store.get_change_plan(plan.id, plan.reviewer_id)
    assert applied is not None and applied.status is ChangePlanStatus.APPLIED
    assert applied.plan == plan
    assert applied.approval == ChangePlanApproval(plan.id, plan.reviewer_id, approved_at)
    assert [item.item_key for item in applied.items] == ["second", "first"]
    assert applied.items[0].details_json == '{"residual_directory":"nested/work"}'
    assert await store.list_change_plan_events(plan.session_id, plan.reviewer_id, after=0) == ()

    await store.delete(session.id)
    reopened = SqliteSessionStore(path)
    assert await reopened.get_change_plan(plan.id, plan.reviewer_id) == applied
    page = await reopened.list_change_plans_page(plan.reviewer_id, ChangePlanStatus.APPLIED)
    assert [entry.id for entry in page.items] == [plan.id]
    with sqlite3.connect(tmp_path / "session.db.bak-18") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (18,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)


async def test_change_plan_keyset_scopes_and_orders_by_actual_submission_time(tmp_path):
    store = SqliteSessionStore(tmp_path / "session.db")
    plan = PendingChangePlan(
        "a",
        "session",
        "turn",
        "agent",
        "reviewer",
        '{"items":[{"key":"w"}]}',
        "2026-01-01T00:00:00.000001Z",
    )
    for record in (
        plan,
        replace(plan, id="b", created_at="2026-01-01T01:00:00.000001+01:00", session_id="other"),
        replace(plan, id="c", created_at="2026-01-01T00:00:00Z"),
        replace(plan, id="foreign", reviewer_id="foreign"),
    ):
        assert await store.create_change_plan(record)
    pending = ChangePlanStatus.PENDING_REVIEW
    first = await store.list_change_plans_page(plan.reviewer_id, pending, limit=1)
    assert [item.id for item in first.items] == ["b"]
    assert first.cursor is not None
    assert await store.record_change_plan_approval(
        ChangePlanApproval("b", plan.reviewer_id, plan.created_at)
    )
    second = await store.list_change_plans_page(plan.reviewer_id, pending, cursor=first.cursor)
    assert [item.id for item in second.items] == ["a", "c"]
    assert second.cursor is None
    scoped = await store.list_change_plans_page(plan.reviewer_id, pending, session_id="session")
    assert scoped == second
    with pytest.raises(ValueError, match="invalid change plan cursor"):
        await store.list_change_plans_page(
            plan.reviewer_id, pending, session_id="session", cursor=first.cursor
        )
    with pytest.raises(ValueError, match="invalid change plan cursor"):
        await store.list_change_plans_page("foreign", pending, cursor=first.cursor)


async def test_all_change_plan_states_page_existing_records_after_reopen(tmp_path, decision_plan):
    path = tmp_path / "session.db"
    store = SqliteSessionStore(path)
    plan = decision_plan
    states = ["pending_review", "applying", "applied", "declined"]
    for state in (*states, "foreign"):
        record = replace(
            plan, id=state, reviewer_id="foreign" if state == "foreign" else plan.reviewer_id
        )
        assert await store.create_change_plan(record)
    for state in ("applying", "applied"):
        assert await store.record_change_plan_approval(
            ChangePlanApproval(state, plan.reviewer_id, plan.created_at)
        )
    assert await store.append_change_plan_item(
        PlanJournalEntry("applied", "item", 0, PlanItemState.CREATED, '{"resource_id":"new"}')
    )
    assert await store.finalize_change_plan("applied", plan.reviewer_id)
    assert await store.decline_change_plan("declined", plan.reviewer_id)

    reopened = SqliteSessionStore(path)
    filters = {"session_id": plan.session_id, "limit": 2}
    first = await reopened.list_change_plans_page(plan.reviewer_id, None, **filters)
    assert first.cursor is not None
    second = await reopened.list_change_plans_page(
        plan.reviewer_id, None, cursor=first.cursor, **filters
    )
    combined = [(item.id, item.status) for item in (*first.items, *second.items)]
    assert combined == [(state, ChangePlanStatus(state)) for state in sorted(states, reverse=True)]
    assert second.cursor is None
    with pytest.raises(ValueError, match="all change plan statuses require a session"):
        await reopened.list_change_plans_page(plan.reviewer_id, None)


@pytest.fixture
def decision_plan() -> PendingChangePlan:
    return PendingChangePlan(
        "plan",
        "session",
        "turn",
        "agent",
        "reviewer",
        '{"items":[{"key":"item"}]}',
        "2026-01-01T00:00:00Z",
    )


async def test_approval_and_decline_race_across_store_instances(tmp_path, decision_plan):
    path = tmp_path / "session.db"
    owner, competitor = SqliteSessionStore(path), SqliteSessionStore(path)
    plan = decision_plan
    assert await owner.create_change_plan(plan)
    approval = ChangePlanApproval(plan.id, plan.reviewer_id, plan.created_at)
    recorded, declined = await asyncio.gather(
        owner.record_change_plan_approval(approval, allow_applied=False),
        competitor.decline_change_plan(plan.id, plan.reviewer_id),
    )
    assert (recorded is not None) != declined
    detail = await competitor.get_change_plan(plan.id, plan.reviewer_id)
    assert detail is not None
    events = await owner.list_change_plan_events(plan.session_id, plan.reviewer_id, after=0)
    assert events is not None
    assert not await owner.decline_change_plan(plan.id, plan.reviewer_id)
    if declined:
        assert detail.status is ChangePlanStatus.DECLINED
        assert detail.approval is None
        assert await competitor.record_change_plan_approval(approval) is None
        assert [event.status for event in events] == [
            ChangePlanStatus.PENDING_REVIEW,
            ChangePlanStatus.DECLINED,
        ]
    else:
        assert detail.status is ChangePlanStatus.APPLYING
        assert detail.approval == approval
        assert (
            await competitor.record_change_plan_approval(
                replace(approval, approved_at="2026-01-01T00:01:00Z"),
                allow_applied=False,
            )
            == approval
        )
        assert [event.status for event in events] == [ChangePlanStatus.PENDING_REVIEW]


async def test_finalize_requires_every_item_and_emits_once(tmp_path, decision_plan):
    store = SqliteSessionStore(tmp_path / "session.db")
    plan = decision_plan
    assert await store.create_change_plan(plan)
    assert not await store.decline_change_plan(plan.id, "foreign")
    assert not await store.finalize_change_plan(plan.id, plan.reviewer_id)
    approval = ChangePlanApproval(plan.id, plan.reviewer_id, plan.created_at)
    assert await store.record_change_plan_approval(approval) == approval
    pending = PlanJournalEntry(plan.id, "item", 0, PlanItemState.IN_PROGRESS, "{}")
    assert await store.append_change_plan_item(pending)
    assert not await store.finalize_change_plan(plan.id, plan.reviewer_id)
    outcome = replace(pending, sequence=1, state=PlanItemState.FAILED)
    assert await store.append_change_plan_item(outcome)
    assert not await store.finalize_change_plan(plan.id, "foreign")

    assert await asyncio.gather(
        store.finalize_change_plan(plan.id, plan.reviewer_id),
        store.finalize_change_plan(plan.id, plan.reviewer_id),
    ) == [True, True]
    assert await store.record_change_plan_approval(approval, allow_applied=False) is None
    assert await store.record_change_plan_approval(approval) == approval
    assert not await store.decline_change_plan(plan.id, plan.reviewer_id)
    assert not await store.append_change_plan_item(replace(outcome, item_key="other", sequence=0))
    detail = await store.get_change_plan(plan.id, plan.reviewer_id)
    assert detail is not None and detail.status is ChangePlanStatus.APPLIED
    assert detail.items == (outcome,)
    events = await store.list_change_plan_events(plan.session_id, plan.reviewer_id, after=0)
    assert events is not None
    assert [event.status for event in events] == [
        ChangePlanStatus.PENDING_REVIEW,
        ChangePlanStatus.APPLIED,
    ]


@pytest.mark.parametrize("transition", ["submit", "decline", "finalize"])
async def test_event_write_failure_rolls_back_plan_transition(tmp_path, decision_plan, transition):
    plan = decision_plan
    path = tmp_path / "session.db"
    store = SqliteSessionStore(path)
    await store.schema_version()
    if transition != "submit":
        assert await store.create_change_plan(plan)
    if transition == "finalize":
        assert await store.record_change_plan_approval(
            ChangePlanApproval(plan.id, plan.reviewer_id, plan.created_at)
        )
        assert await store.append_change_plan_item(
            PlanJournalEntry(plan.id, "item", 0, PlanItemState.CREATED, '{"resource_id":"x"}')
        )
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TRIGGER fail_event BEFORE INSERT ON change_plan_events
            BEGIN SELECT RAISE(ABORT, 'event failure'); END
            """
        )

    before = await store.get_change_plan(plan.id, plan.reviewer_id)
    events_before = await store.list_change_plan_events(plan.session_id, plan.reviewer_id, after=0)
    with pytest.raises(sqlite3.IntegrityError, match="event failure"):
        if transition == "submit":
            await store.create_change_plan(plan)
        elif transition == "decline":
            await store.decline_change_plan(plan.id, plan.reviewer_id)
        else:
            await store.finalize_change_plan(plan.id, plan.reviewer_id)
    assert await store.get_change_plan(plan.id, plan.reviewer_id) == before
    assert await store.list_change_plan_events(plan.session_id, plan.reviewer_id, after=0) == (
        events_before
    )
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TRIGGER fail_event")
    if transition == "submit":
        assert await store.create_change_plan(plan)
    elif transition == "decline":
        assert await store.decline_change_plan(plan.id, plan.reviewer_id)
    else:
        assert await store.finalize_change_plan(plan.id, plan.reviewer_id)


async def test_retained_event_replay_uses_scope_and_keeps_live_position(tmp_path, decision_plan):
    class Clock:
        timestamp = datetime(2026, 1, 1, tzinfo=UTC)

        def now(self) -> datetime:
            return self.timestamp

    clock = Clock()
    path = tmp_path / "session.db"
    store = SqliteSessionStore(path, clock=clock)
    plan = decision_plan
    assert await store.latest_change_plan_event(plan.session_id, plan.reviewer_id) == 0
    assert await store.create_change_plan(plan)
    assert not await store.create_change_plan(plan)
    anchor = await store.latest_change_plan_event(plan.session_id, plan.reviewer_id)
    assert anchor > 0
    retained = clock.timestamp
    clock.timestamp += timedelta(seconds=5)
    assert await store.create_change_plan(replace(plan, id="foreign", reviewer_id="foreign"))
    assert await store.create_change_plan(replace(plan, id="other", session_id="other"))
    assert await store.decline_change_plan(plan.id, plan.reviewer_id)
    assert not await store.decline_change_plan(plan.id, plan.reviewer_id)
    assert (
        await store.record_change_plan_approval(
            ChangePlanApproval(plan.id, plan.reviewer_id, plan.created_at), allow_applied=False
        )
        is None
    )
    assert await store.create_change_plan(replace(plan, id="next", turn_id="next-turn"))

    reopened = SqliteSessionStore(path, clock=clock)
    events = await reopened.list_change_plan_events(
        plan.session_id,
        plan.reviewer_id,
        after=anchor,
        retained_since=retained,
        limit=1,
    )
    assert events is not None and len(events) == 1
    event = events[0]
    assert event.status is ChangePlanStatus.DECLINED
    assert (event.plan_id, event.session_id, event.turn_id) == (
        plan.id,
        plan.session_id,
        plan.turn_id,
    )
    tail = await reopened.list_change_plan_events(
        plan.session_id,
        plan.reviewer_id,
        after=event.sequence,
    )
    assert tail is not None and [entry.plan_id for entry in tail] == ["next"]
    assert await reopened.latest_change_plan_event(plan.session_id, plan.reviewer_id) == (
        tail[0].sequence
    )
    for session_id, reviewer_id, cutoff in (
        (plan.session_id, "foreign", retained),
        ("other", plan.reviewer_id, retained),
        (plan.session_id, plan.reviewer_id, clock.timestamp),
    ):
        assert (
            await reopened.list_change_plan_events(
                session_id,
                reviewer_id,
                after=anchor,
                retained_since=cutoff,
            )
            is None
        )


async def test_configuration_outcome_migration_preserves_history_and_backup(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    plan = PendingChangePlan(
        "plan",
        "session",
        "turn",
        "agent",
        "human",
        '{"items":[{"key":"one"},{"key":"two"}]}',
        "2026-01-01T00:00:00Z",
        review_json="[]",
        revisions_json="{}",
    )
    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 32)
        old.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 32)
        )
        store = SqliteSessionStore(path)
        assert await store.create_change_plan(plan)
        assert await store.record_change_plan_approval(
            ChangePlanApproval("plan", "human", "2026-01-01T00:01:00Z"), configuration=True
        )
        assert await store.append_change_plan_item(
            PlanJournalEntry("plan", "one", 0, PlanItemState.CREATED, '{"resource_id":"one"}')
        )
    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert await upgraded.append_change_plan_item(
        PlanJournalEntry("plan", "two", 0, PlanItemState.UPDATED, '{"resource_id":"two"}')
    )
    assert await upgraded.finalize_change_plan("plan", "human")
    reopened = SqliteSessionStore(path)
    detail = await reopened.get_change_plan("plan", "human", configuration=True)
    assert [entry.state for entry in detail.items] == [PlanItemState.CREATED, PlanItemState.UPDATED]
    with sqlite3.connect(tmp_path / "sessions.db.bak-32") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (32,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT state FROM change_plan_items").fetchall() == [("created",)]
