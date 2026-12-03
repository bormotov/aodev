"""HTTP integration for change plan review and decisions."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from aodev_core.authors import local_human_author
from aodev_core.change_plans import (
    ChangePlanApproval,
    PendingChangePlan,
    PlanItemState,
    PlanJournalEntry,
)
from aodev_core.domain import Agent, Skill
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.api import app as app_module
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_store import InMemorySessionStore, SqliteSessionStore
from test_change_plan_integration import _Backend, _settings, _SubmitBackend

REVIEWER = "local-human"
PLAN = {"items": [{"key": "guide", "kind": "skill", "name": "Guide", "body": "<p>Read it.</p>"}]}


def make_app(store, *, enabled=True, settings=None, backend=None, clock=None, **kwargs):
    return app_module.create_app(
        settings=settings or _settings(),
        backends={"stub": backend or _Backend()},
        store=store,
        turn_store=store,
        change_plan_settings=ChangePlanSettings(global_proposer_ids=frozenset({"agent"})),
        change_plans_enabled=enabled,
        clock=clock or SystemClock(),
        ids=Uuid4IdGenerator(),
        **kwargs,
    )


def http_client(app, *, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else None
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=headers
    )


async def seed_plan(store, session_id, *, key="plan", reviewer=REVIEWER, payload=PLAN):
    plan = PendingChangePlan(
        key, session_id, "turn", "agent", reviewer, json.dumps(payload), "2026-01-01T00:00:00Z"
    )
    assert await store.create_change_plan(plan)
    return plan


@pytest.fixture
async def plan_store(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(Agent("agent", "Agent", change_plans_enabled=True))
    return store


async def test_list_and_detail_scope_cursors_and_safe_audit(plan_store, monkeypatch):
    first = await plan_store.create_for_agent("agent")
    second = await plan_store.create_for_agent("agent")
    visible = await seed_plan(plan_store, first.id, key="a" * 128)
    await seed_plan(plan_store, second.id, key="z" * 128)
    hidden = await seed_plan(plan_store, first.id, key="foreign", reviewer="other-viewer")
    async with http_client(make_app(plan_store)) as client:
        assert "change-plans" in (await client.get("/v1/info")).json()["capabilities"]
        page = (await client.get("/v1/change-plans", params={"limit": 1})).json()
        assert len(page["items"]) == 1 and "summary" not in page["items"][0]
        cursor = page["next_cursor"]
        assert cursor and len(cursor) <= 128
        next_page = await client.get("/v1/change-plans", params={"cursor": cursor})
        assert [item["id"] for item in next_page.json()["items"]] == [visible.id]
        scoped = f"/v1/sessions/{first.id}/change-plans"
        assert [item["id"] for item in (await client.get(scoped)).json()["items"]] == [visible.id]
        assert (await client.get(scoped, params={"cursor": cursor})).status_code == 400
        assert (
            await client.get("/v1/change-plans", params={"cursor": cursor, "status": "applied"})
        ).status_code == 400
        assert (await client.get("/v1/sessions/missing/change-plans")).status_code == 404
        assert (await client.get(f"/v1/change-plans/{hidden.id}")).json()["code"] == (
            "change_plan_not_found"
        )
        detail_path = f"/v1/change-plans/{visible.id}"
        assert r"\u003cp\u003e" in (await client.get(detail_path)).json()["summary"]
        with monkeypatch.context() as patch:
            patch.setattr(
                app_module,
                "_viewer_author",
                lambda: replace(local_human_author(), id="other-viewer"),
            )
            assert (
                await client.get("/v1/change-plans", params={"cursor": cursor})
            ).status_code == 400
            assert (await client.get(detail_path)).status_code == 404
            assert (await client.get(f"/v1/change-plans/{hidden.id}")).status_code == 200

        assert await plan_store.record_change_plan_approval(
            ChangePlanApproval(visible.id, REVIEWER, "2026-01-01T01:00:00+01:00")
        )
        assert await plan_store.append_change_plan_item(
            PlanJournalEntry(
                visible.id,
                "guide",
                0,
                PlanItemState.FAILED,
                '{"reason":"provider said /private/path","secret":"private",'
                '"residual_directory":"/private/path"}',
            )
        )
        assert await plan_store.finalize_change_plan(visible.id, REVIEWER)
        await plan_store.delete(first.id)
        audit = (await client.get(detail_path)).json()
        assert audit["approver_id"] == REVIEWER
        assert audit["approved_at"] == "2026-01-01T00:00:00Z"
        assert audit["items"] == [
            {"key": "guide", "kind": "skill", "state": "failed", "reason": "operation_failed"}
        ]
        applied = await client.get("/v1/change-plans", params={"status": "applied"})
        assert [item["id"] for item in applied.json()["items"]] == [visible.id]


async def test_unsupported_profiles_omit_plan_routes(plan_store):
    for app in (make_app(plan_store, enabled=False), make_app(InMemorySessionStore())):
        async with http_client(app) as client:
            assert "change-plans" not in (await client.get("/v1/info")).json()["capabilities"]
            assert (await client.get("/v1/change-plans")).status_code == 404


async def test_apply_reports_conflict_skip_and_live_reference_failures(plan_store):
    session = await plan_store.create_for_agent("agent")
    existing = await plan_store.create_skill(Skill("old", "Old", "", "Read"))
    proposer = await plan_store.get_agent("agent")
    await plan_store.update_agent(replace(proposer, skill_ids=(existing.id,)))
    base_agent = {"kind": "agent", "backend_id": "stub", "workspace": None}
    plan = await seed_plan(
        plan_store,
        session.id,
        payload={
            "items": [
                PLAN["items"][0],
                {
                    **base_agent,
                    "key": "dependent",
                    "name": "Dependent",
                    "skills": [{"kind": "item", "key": "guide"}],
                },
                {
                    **base_agent,
                    "key": "stale",
                    "name": "Stale",
                    "skills": [{"kind": "existing", "id": existing.id}],
                },
                {
                    **base_agent,
                    "key": "backend",
                    "name": "Missing backend",
                    "backend_id": "missing",
                },
                {"kind": "skill", "key": "other", "name": "Independent", "body": "Read this."},
            ]
        },
    )
    await plan_store.update_agent(proposer)
    await plan_store.delete_skill(existing.id)
    await plan_store.create_skill(Skill("collision", "Guide", "", "Keep this"))
    async with http_client(make_app(plan_store)) as client:
        path = f"/v1/change-plans/{plan.id}"
        for action in ("apply", "decline"):
            invalid = await client.post(f"{path}/{action}", content=b"null")
            assert invalid.status_code == 400
            assert (await client.get(path)).json()["status"] == "pending_review"
        response = await client.post(f"{path}/apply")
        assert response.status_code == 200, response.text
        detail = response.json()
        assert detail["status"] == "applied"
        assert [(item["key"], item["state"]) for item in detail["items"]] == [
            ("guide", "conflict"),
            ("dependent", "skipped_dependency"),
            ("stale", "failed"),
            ("backend", "failed"),
            ("other", "created"),
        ]
        assert detail["items"][1]["missing_dependencies"] == ["guide"]
        assert detail["items"][3]["reason"] == "backend_unavailable"
        assert (await client.get(path)).json() == detail
        for action in ("apply", "decline"):
            assert (await client.post(f"{path}/{action}")).json()[
                "code"
            ] == "change_plan_not_pending"
    assert (await plan_store.get_skill("collision")).body == "Keep this"


@pytest.mark.parametrize("revoke", ["archive", "opt-out", "deleted-session"])
async def test_apply_resolves_current_proposer_authority(plan_store, revoke):
    session = await plan_store.create_for_agent("agent")
    plan = await seed_plan(plan_store, session.id)
    if revoke == "archive":
        await plan_store.archive_agent("agent")
    elif revoke == "opt-out":
        await plan_store.update_agent(Agent("agent", "Agent", change_plans_enabled=False))
    else:
        await plan_store.delete(session.id)
    async with http_client(make_app(plan_store)) as client:
        response = await client.post(f"/v1/change-plans/{plan.id}/apply")
        assert response.status_code == 200, response.text
        assert response.json()["items"] == [
            {"key": "guide", "kind": "skill", "state": "failed", "reason": "authority_revoked"}
        ]
    assert await plan_store.list_skills() == ()


async def test_http_apply_resumes_the_original_approval(plan_store):
    session = await plan_store.create_for_agent("agent")
    second = {"kind": "skill", "key": "second", "name": "Second", "body": "Another Skill"}
    plan = await seed_plan(plan_store, session.id, payload={"items": [*PLAN["items"], second]})
    await plan_store.create_skill(Skill("created-once", "Guide", "", "Created before interruption"))
    assert await plan_store.record_change_plan_approval(
        ChangePlanApproval(plan.id, REVIEWER, "2026-01-01T00:04:00Z")
    )
    assert await plan_store.append_change_plan_item(
        PlanJournalEntry(
            plan.id, "guide", 0, PlanItemState.CREATED, '{"resource_id":"created-once"}'
        )
    )
    async with http_client(make_app(plan_store)) as client:
        path = f"/v1/change-plans/{plan.id}"
        assert (await client.post(f"{path}/decline")).status_code == 409
        response = await client.post(f"{path}/apply")
        assert response.status_code == 200, response.text
        assert response.json()["approved_at"] == "2026-01-01T00:04:00Z"
        assert response.json()["items"][0]["resource_id"] == "created-once"
        assert response.json()["items"][1]["state"] == "created"
    assert len(await plan_store.list_skills()) == 2


async def test_decisions_are_reviewer_scoped_and_mutually_exclusive(plan_store):
    session = await plan_store.create_for_agent("agent")
    await seed_plan(plan_store, session.id, reviewer="another-viewer")
    reviewed = await seed_plan(plan_store, session.id, key="reviewed")
    async with http_client(make_app(plan_store)) as client:
        for action in ("apply", "decline"):
            assert (await client.post(f"/v1/change-plans/plan/{action}")).json()[
                "code"
            ] == "change_plan_not_found"
        outcome = await asyncio.gather(
            *(
                client.post(f"/v1/change-plans/{reviewed.id}/{action}")
                for action in ("apply", "decline")
            )
        )
        assert sorted(response.status_code for response in outcome) == [200, 409]


@asynccontextmanager
async def open_sse(app, path, *, token, last_event_id=None):
    """Drive HTTP ASGI incrementally so an open stream can coexist with requests."""
    inbound = asyncio.Queue()
    outgoing = asyncio.Queue()
    inbound.put_nowait({"type": "http.request", "body": b"", "more_body": False})
    headers = [(b"host", b"localhost"), (b"authorization", f"Bearer {token}".encode())]
    if last_event_id is not None:
        headers.append((b"last-event-id", last_event_id.encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("localhost", 80),
    }
    task = asyncio.create_task(app(scope, inbound.get, outgoing.put))
    try:
        start = await asyncio.wait_for(outgoing.get(), timeout=5)
        assert start["status"] == 200, start
        assert b"text/event-stream" in dict(start["headers"])[b"content-type"]
        heartbeat = await asyncio.wait_for(outgoing.get(), timeout=5)
        assert heartbeat["body"] == b": heartbeat\n\n"
        yield outgoing
    finally:
        inbound.put_nowait({"type": "http.disconnect"})
        await asyncio.wait_for(task, timeout=5)


async def read_sse_event(outgoing):
    async with asyncio.timeout(5):
        while True:
            message = await outgoing.get()
            assert message["more_body"]
            body = message["body"].decode()
            if not body.startswith(":"):
                break
    fields = dict(line.split(": ", 1) for line in body.splitlines() if line)
    event = json.loads(fields["data"])
    assert fields["event"] == event["type"]
    return fields["id"], event


async def test_session_stream_survives_turn_completion_and_replays(plan_store):
    token = "test-token"
    settings = replace(_settings(), auth_enabled=True, token=token)
    app = make_app(plan_store, settings=settings, backend=_SubmitBackend(PLAN))
    session = await plan_store.create_for_agent("agent")
    other_session = await plan_store.create_for_agent("agent")
    path = f"/v1/sessions/{session.id}/events"
    pending_path = f"/v1/sessions/{session.id}/change-plans"
    async with app.router.lifespan_context(app), http_client(app, token=token) as client:
        async with http_client(app) as anonymous:
            assert (await anonymous.get(path)).status_code == 401
        assert (await client.get("/v1/sessions/missing/events")).status_code == 404
        async with open_sse(app, path, token=token) as live:
            await seed_plan(plan_store, session.id, key="foreign", reviewer="other-viewer")
            await seed_plan(plan_store, other_session.id, key="other-session")
            turn_response = await client.post(
                f"/v1/sessions/{session.id}/turns", json={"text": "Plan"}
            )
            assert turn_response.status_code == 202, turn_response.text
            turn_id = turn_response.json()["id"]
            turn_events = await client.get(f"/v1/sessions/{session.id}/turns/{turn_id}/events")
            assert "event: turn.finished" in turn_events.text
            submitted_id, submitted = await read_sse_event(live)
            assert submitted == {
                "type": "change_plan.submitted",
                "plan_id": submitted["plan_id"],
                "session_id": session.id,
                "turn_id": turn_id,
                "status": "pending_review",
            }
            plan_path = f"/v1/change-plans/{submitted['plan_id']}"
            pending = (await client.get(pending_path)).json()["items"]
            assert [plan["id"] for plan in pending] == [submitted["plan_id"]]
            assert (await client.post(f"{plan_path}/apply")).status_code == 200
            applied = await read_sse_event(live)
            assert applied[1] == {**submitted, "type": "change_plan.applied", "status": "applied"}

        second = await seed_plan(plan_store, session.id, key="second")
        async with open_sse(app, path, token=token, last_event_id=submitted_id) as resumed:
            # The first page is replayed and a new decision follows from the same position.
            assert await read_sse_event(resumed) == applied
            second_id, second_submitted = await read_sse_event(resumed)
            assert second_submitted["plan_id"] == second.id
            assert (await client.post(f"/v1/change-plans/{second.id}/decline")).status_code == 200
            declined_id, declined = await read_sse_event(resumed)
            assert declined == {
                **second_submitted,
                "type": "change_plan.declined",
                "status": "declined",
            }
            assert len({submitted_id, applied[0], second_id, declined_id}) == 4
        assert (await client.get(pending_path)).json()["items"] == []
        assert (await client.get(plan_path)).json()["status"] == "applied"
        foreign_path = f"/v1/sessions/{other_session.id}/events"
        assert (
            await client.get(foreign_path, headers={"Last-Event-ID": submitted_id})
        ).status_code == 410


async def test_expired_session_event_id_uses_pending_list_and_detail(tmp_path):
    class Clock:
        value = datetime(2026, 1, 1, tzinfo=UTC)

        def now(self):
            return self.value

    clock = Clock()
    store = SqliteSessionStore(tmp_path / "sessions.db", clock=clock)
    await store.create_agent(Agent("agent", "Agent"))
    session = await store.create_for_agent("agent")
    token = "test-token"
    settings = replace(_settings(), auth_enabled=True, token=token, event_retention_seconds=5)
    app = make_app(store, settings=settings, clock=clock)
    path = f"/v1/sessions/{session.id}/events"
    async with open_sse(app, path, token=token) as stream:
        plan = await seed_plan(store, session.id)
        cursor, _ = await read_sse_event(stream)
    clock.value += timedelta(seconds=6)
    reopened = SqliteSessionStore(tmp_path / "sessions.db", clock=clock)
    app = make_app(reopened, settings=settings, clock=clock)
    async with http_client(app, token=token) as client:
        expired = await client.get(path, headers={"Last-Event-ID": cursor})
        assert expired.status_code == 410
        assert expired.json()["code"] == "events_expired"
        assert (await client.get(path, headers={"Last-Event-ID": "!"})).status_code == 400
        async with open_sse(app, path, token=token):
            pending = await client.get(f"/v1/sessions/{session.id}/change-plans")
            assert [item["id"] for item in pending.json()["items"]] == [plan.id]
            detail = await client.get(f"/v1/change-plans/{plan.id}")
            assert detail.json()["status"] == "pending_review"
