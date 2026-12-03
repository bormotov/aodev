import asyncio
import sqlite3
from dataclasses import replace

import pytest
from aodev_core.change_plans import (
    ChangePlanApproval,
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
        legacy.setattr(sqlite_store, "MIGRATIONS", sqlite_store.MIGRATIONS[:-1])
        store = SqliteSessionStore(path)
        await store.create_agent(agent)
        session = await store.create_for_agent(agent.id)

    store = SqliteSessionStore(path)
    assert await store.schema_version() == 18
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
