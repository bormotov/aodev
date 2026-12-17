"""Black-box conformance for the optional change-plans capability."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from time import monotonic
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_agents import MERGE_PATCH, create_session
from test_skills import create_skill
from test_user_input import TERMINAL_EVENTS, assert_json, assert_problem, validator

PLAN_EVENTS = {"change_plan.submitted", "change_plan.applied", "change_plan.declined"}


@pytest.fixture
def plans_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "change-plans" not in info["capabilities"]:
            pytest.skip("implementation does not advertise change-plans")
        yield client


@pytest.fixture
def proposer(plans_api: httpx.Client) -> dict:
    agent_id = os.environ.get("CONFORMANCE_CHANGE_PLAN_AGENT_ID")
    if not agent_id:
        pytest.skip("set CONFORMANCE_CHANGE_PLAN_AGENT_ID for the deterministic proposer fixture")
    return assert_json(plans_api.get(f"/agents/{agent_id}"), 200, "agent")


@pytest.fixture
def review_api(plans_api: httpx.Client) -> httpx.Client:
    info = assert_json(plans_api.get("/info"), 200, "info")
    if "change-plan-review" not in info["capabilities"]:
        pytest.skip("implementation does not advertise change-plan-review")
    return plans_api


def session_plans(session_id: str) -> str:
    return f"/sessions/{session_id}/change-plans"


def plan_path(plan: dict) -> str:
    return f"/change-plans/{plan['id']}"


def list_plans(client: httpx.Client, path: str, **filters: str | int) -> list[dict]:
    items = []
    cursors = set()
    params = dict(filters)
    while True:
        page = assert_json(client.get(path, params=params), 200, "change_plan_page")
        items.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return items
        assert cursor not in cursors and page["items"]
        cursors.add(cursor)
        params["cursor"] = cursor


def frames(response: httpx.Response) -> Iterator[tuple[str, str, dict]]:
    fields: dict[str, str] = {}
    data = []
    deadline = monotonic() + 25
    for line in response.iter_lines():
        assert monotonic() < deadline, "timed out waiting for an SSE event"
        if not line:
            if data:
                yield fields["event"], fields["id"], json.loads("\n".join(data))
                deadline = monotonic() + 25
            fields.clear()
            data.clear()
            continue
        name, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if name == "data":
            data.append(value)
        elif name in {"event", "id"}:
            fields[name] = value


@contextmanager
def open_events(
    client: httpx.Client, path: str, *, last_event_id: str | None = None
) -> Iterator[Iterator[tuple[str, str, dict]]]:
    headers = {"Accept": "text/event-stream"}
    if last_event_id is not None:
        headers["Last-Event-ID"] = last_event_id
    with client.stream(
        "GET", path, headers=headers, timeout=httpx.Timeout(10, read=20)
    ) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].split(";")[0] == "text/event-stream"
        yield frames(response)


def run_proposal(client: httpx.Client, session_id: str, items: list[dict]) -> dict:
    path = f"/sessions/{session_id}/turns"
    prompt = "/change-plan-fixture " + json.dumps({"items": items})
    turn = assert_json(client.post(path, json={"text": prompt}), 202, "turn")
    with open_events(client, f"{path}/{turn['id']}/events") as records:
        for event, _, data in records:
            if event in TERMINAL_EVENTS:
                validator("event").validate(data)
                assert data["type"] == event
                assert event == "turn.finished", data
                return turn
    pytest.fail("turn stream closed before the terminal event")


def skill_item(key: str, name: str) -> dict:
    return {"key": key, "kind": "skill", "name": name, "body": "Follow the project guide."}


def submit(client: httpx.Client, session_id: str, items: list[dict]) -> dict:
    turn = run_proposal(client, session_id, items)
    matching = [
        plan
        for plan in list_plans(client, session_plans(session_id))
        if plan["turn_id"] == turn["id"]
    ]
    assert len(matching) == 1
    return matching[0]


def assert_session_event(
    records: Iterator[tuple[str, str, dict]], event_type: str, plan: dict, status: str
) -> tuple[str, str, dict]:
    frame = next(record for record in records if record[0] in PLAN_EVENTS)
    event, event_id, data = frame
    validator("session_event").validate(data)
    assert event == data["type"] == event_type
    assert event_id
    assert (data["plan_id"], data["session_id"], data["turn_id"], data["status"]) == (
        plan["id"],
        plan["session_id"],
        plan["turn_id"],
        status,
    )
    return frame


def test_plan_request_errors(plans_api: httpx.Client) -> None:
    unknown = f"missing-{uuid4().hex}"
    for method, suffix in (("GET", ""), ("POST", "/apply"), ("POST", "/decline")):
        assert_problem(
            plans_api.request(method, f"/change-plans/{unknown}{suffix}"),
            404,
            "change_plan_not_found",
        )
    for path in (session_plans(unknown), f"/sessions/{unknown}/events"):
        assert_problem(plans_api.get(path), 404, "session_not_found")
    for params in ({"status": "declined"}, {"limit": "0"}, {"cursor": "!"}):
        assert_problem(plans_api.get("/change-plans", params=params), 400, "validation_error")


def test_plan_bearer_protection(plans_api: httpx.Client) -> None:
    if not auth_headers():
        pytest.skip("set CONFORMANCE_TOKEN to exercise bearer protection")
    headers = {"Authorization": f"Bearer invalid-{uuid4().hex}"}
    for method, path in (
        ("GET", "/change-plans"),
        ("GET", "/sessions/unknown/change-plans"),
        ("GET", "/change-plans/unknown"),
        ("POST", "/change-plans/unknown/apply"),
        ("POST", "/change-plans/unknown/decline"),
        ("GET", "/sessions/unknown/events"),
    ):
        assert_problem(plans_api.request(method, path, headers=headers), 401, "unauthorized")


def test_review_lists_detail_and_decline(plans_api: httpx.Client, proposer: dict) -> None:
    client = plans_api
    first = create_session(client, agent_id=proposer["id"])["id"]
    second = create_session(client, agent_id=proposer["id"])["id"]
    name = f"Review guide {uuid4().hex}"
    plan = submit(client, first, [skill_item("guide", name)])
    other = submit(client, second, [skill_item("guide", f"Other {uuid4().hex}")])

    overall = list_plans(client, "/change-plans", limit=1)
    ids = [entry["id"] for entry in overall]
    assert len(set(ids)) == len(ids)
    assert {plan["id"], other["id"]} <= set(ids)
    ordering = [(datetime.fromisoformat(entry["created_at"]), entry["id"]) for entry in overall]
    assert ordering == sorted(ordering, reverse=True)
    page = assert_json(client.get("/change-plans", params={"limit": 1}), 200, "change_plan_page")
    cursor = page["next_cursor"]
    assert cursor
    assert_problem(
        client.get(session_plans(first), params={"cursor": cursor}), 400, "validation_error"
    )
    assert_problem(
        client.get("/change-plans", params={"cursor": cursor, "status": "applied"}),
        400,
        "validation_error",
    )
    assert list_plans(client, session_plans(first)) == [plan]
    assert list_plans(client, session_plans(second)) == [other]

    path = plan_path(plan)
    detail = assert_json(client.get(path), 200, "change_plan_detail")
    assert all(detail[key] == plan[key] for key in plan)
    assert detail["proposer_id"] == proposer["id"]
    assert detail["validation_state"] == "validated"
    assert detail["status"] == "pending_review"
    assert name in detail["summary"]

    for action, payload in (("apply", {"items": []}), ("decline", {"approver_id": "forged"})):
        assert_problem(client.post(f"{path}/{action}", json=payload), 400, "validation_error")
        assert assert_json(client.get(path), 200, "change_plan_detail") == detail

    declined = assert_json(client.post(f"{path}/decline"), 200, "change_plan_detail")
    assert declined["status"] == "declined"
    assert "items" not in declined
    assert list_plans(client, session_plans(first)) == []
    assert list_plans(client, session_plans(first), status="applied") == []
    for action in ("apply", "decline"):
        assert_problem(client.post(f"{path}/{action}"), 409, "change_plan_not_pending")
    assert assert_json(client.get(path), 200, "change_plan_detail") == declined
    assert_json(client.post(f"{plan_path(other)}/decline"), 200, "change_plan_detail")


def test_apply_mixed_outcomes_and_read_audit(plans_api: httpx.Client, proposer: dict) -> None:
    client = plans_api
    session_id = create_session(client, agent_id=proposer["id"])["id"]
    nonce = uuid4().hex
    dependency = create_skill(client)
    agent_path = f"/agents/{proposer['id']}"
    assert proposer["skill_ids"] == [], (
        "the fixture proposer must start without managed attachments"
    )
    patch = {"skill_ids": [dependency["id"]]}
    assert_json(
        client.patch(settings_write_url(client, agent_path), json=patch, headers=MERGE_PATCH),
        200,
        "agent",
    )
    collision_name = f"Collision {nonce}"
    independent_name = f"Independent {nonce}"
    agent_item = {"kind": "agent", "backend_id": proposer["backend_id"], "workspace": None}
    items = [
        skill_item("collision", collision_name),
        {
            **agent_item,
            "key": "dependent",
            "name": f"Dependent {nonce}",
            "skills": [{"kind": "item", "key": "collision"}],
        },
        skill_item("independent", independent_name),
        {
            **agent_item,
            "key": "stale",
            "name": f"Stale {nonce}",
            "skills": [{"kind": "existing", "id": dependency["id"]}],
        },
    ]
    try:
        plan = submit(client, session_id, items)
    finally:
        assert_json(
            client.patch(
                settings_write_url(client, agent_path), json={"skill_ids": []}, headers=MERGE_PATCH
            ),
            200,
            "agent",
        )
        assert client.delete(f"/skills/{dependency['id']}").status_code == 204

    collision = create_skill(client, name=collision_name, body="Existing content")
    path = plan_path(plan)
    applied = assert_json(client.post(f"{path}/apply"), 200, "change_plan_detail")
    assert applied["status"] == "applied"
    assert applied["proposer_id"] == proposer["id"]
    viewer = client.get("/me")
    assert viewer.status_code == 200, viewer.text
    assert applied["approver_id"] == viewer.json()["id"]
    assert [(item["key"], item["state"]) for item in applied["items"]] == [
        ("collision", "conflict"),
        ("dependent", "skipped_dependency"),
        ("independent", "created"),
        ("stale", "failed"),
    ]
    assert applied["items"][1]["missing_dependencies"] == ["collision"]
    created_id = applied["items"][2]["resource_id"]
    assert (
        assert_json(client.get(f"/skills/{created_id}"), 200, "skill")["name"] == independent_name
    )
    assert assert_json(client.get(f"/skills/{collision['id']}"), 200, "skill") == collision
    assert list_plans(client, session_plans(session_id)) == []
    assert list_plans(client, session_plans(session_id), status="applied") == [
        {key: applied[key] for key in plan}
    ]
    for action in ("apply", "decline"):
        assert_problem(client.post(f"{path}/{action}"), 409, "change_plan_not_pending")

    assert client.delete(f"/sessions/{session_id}").status_code == 204
    assert assert_json(client.get(path), 200, "change_plan_detail") == applied
    overall = list_plans(client, "/change-plans", status="applied")
    assert {key: applied[key] for key in plan} in overall


def test_live_and_replayed_session_events(plans_api: httpx.Client, proposer: dict) -> None:
    client = plans_api
    session_id = create_session(client, agent_id=proposer["id"])["id"]
    other_session = create_session(client, agent_id=proposer["id"])["id"]
    stream_path = f"/sessions/{session_id}/events"
    with open_events(client, stream_path) as live:
        invalid_turn = run_proposal(client, session_id, [])
        assert all(
            plan["turn_id"] != invalid_turn["id"]
            for plan in list_plans(client, session_plans(session_id))
        )
        foreign = submit(client, other_session, [skill_item("other", f"Other {uuid4().hex}")])
        assert_json(client.post(f"{plan_path(foreign)}/decline"), 200, "change_plan_detail")

        first = submit(client, session_id, [skill_item("apply", f"Apply {uuid4().hex}")])
        submitted = assert_session_event(live, "change_plan.submitted", first, "pending_review")
        assert_json(client.post(f"{plan_path(first)}/apply"), 200, "change_plan_detail")
        first_result = assert_session_event(live, "change_plan.applied", first, "applied")

        second = submit(client, session_id, [skill_item("decline", f"Decline {uuid4().hex}")])
        second_submission = assert_session_event(
            live, "change_plan.submitted", second, "pending_review"
        )
        assert_json(client.post(f"{plan_path(second)}/decline"), 200, "change_plan_detail")
        second_result = assert_session_event(live, "change_plan.declined", second, "declined")

    with open_events(client, stream_path, last_event_id=submitted[1]) as replay:
        transitions = (frame for frame in replay if frame[0] in PLAN_EVENTS)
        assert [next(transitions) for _ in range(3)] == [
            first_result,
            second_submission,
            second_result,
        ]
    assert (
        len({frame[1] for frame in (submitted, first_result, second_submission, second_result)})
        == 4
    )
    assert list_plans(client, session_plans(session_id)) == []


def test_review_projection_preview_and_apply(review_api: httpx.Client, proposer: dict) -> None:
    client = review_api
    session_id = create_session(client, agent_id=proposer["id"])["id"]
    nonce = uuid4().hex
    early = skill_item("early", f"Early {nonce}")
    late = skill_item("late", f"Late {nonce}")
    helper = {
        "key": "helper",
        "kind": "agent",
        "name": f"Helper {nonce}",
        "workspace": None,
        "backend_id": proposer["backend_id"],
        "system_prompt": "<p>Use the guide.</p>",
        "skills": [{"kind": "item", "key": "early"}],
    }
    plan = submit(client, session_id, [helper, early, late])
    occupied = create_skill(client, name=early["name"], body="Preserve this")
    path = plan_path(plan)
    try:
        detail = assert_json(client.get(path), 200, "change_plan_detail")
        assert detail["proposed_items"] == [
            {**helper, "model": None},
            {**early, "description": ""},
            {**late, "description": ""},
        ]
        assert detail["conflict_preview"] == [
            {"key": "helper", "state": "skipped_dependency", "missing_dependencies": ["early"]},
            {"key": "early", "state": "conflict", "reason": "skill_name_conflict"},
            {"key": "late", "state": "no_conflict_detected"},
        ]
        assert detail["status"] == "pending_review"
        assert not {"approver_id", "items"} & detail.keys()
        assert assert_json(client.get(path), 200, "change_plan_detail") == detail
        assert list_plans(client, session_plans(session_id)) == [plan]
        assert assert_json(client.get(f"/skills/{occupied['id']}"), 200, "skill") == occupied

        if auth_headers():
            unauthorized = {"Authorization": f"Bearer invalid-{nonce}"}
            for resource in (path, session_plans(session_id)):
                assert_problem(client.get(resource, headers=unauthorized), 401, "unauthorized")
        late_collision = create_skill(client, name=late["name"], body="Preserve this too")
        try:
            applied = assert_json(client.post(f"{path}/apply"), 200, "change_plan_detail")
            assert applied["proposed_items"] == detail["proposed_items"]
            assert "conflict_preview" not in applied
            assert [(item["key"], item["state"]) for item in applied["items"]] == [
                ("helper", "skipped_dependency"),
                ("early", "conflict"),
                ("late", "conflict"),
            ]
            assert (
                assert_json(client.get(f"/skills/{late_collision['id']}"), 200, "skill")
                == late_collision
            )
        finally:
            assert client.delete(f"/skills/{late_collision['id']}").status_code == 204
    finally:
        assert client.delete(f"/skills/{occupied['id']}").status_code == 204


def test_review_session_history_and_cursor_binding(
    review_api: httpx.Client, proposer: dict
) -> None:
    client = review_api
    session_id = create_session(client, agent_id=proposer["id"])["id"]
    other_id = create_session(client, agent_id=proposer["id"])["id"]
    nonce = uuid4().hex
    applied = submit(client, session_id, [skill_item("applied", f"Applied {nonce}")])
    result = assert_json(client.post(f"{plan_path(applied)}/apply"), 200, "change_plan_detail")
    resource_id = result["items"][0]["resource_id"]
    declined = submit(client, session_id, [skill_item("declined", f"Declined {nonce}")])
    declined_path = plan_path(declined)
    before = assert_json(client.get(declined_path), 200, "change_plan_detail")
    decision = assert_json(client.post(f"{declined_path}/decline"), 200, "change_plan_detail")
    assert decision["proposed_items"] == before["proposed_items"]
    assert "conflict_preview" not in decision
    pending = submit(client, session_id, [skill_item("pending", f"Pending {nonce}")])

    path = session_plans(session_id)
    try:
        assert list_plans(client, path) == [pending]
        assert [item["id"] for item in list_plans(client, path, status="applied")] == [
            applied["id"]
        ]
        assert [
            (item["id"], item["status"]) for item in list_plans(client, path, status="all", limit=1)
        ] == [
            (pending["id"], "pending_review"),
            (declined["id"], "declined"),
            (applied["id"], "applied"),
        ]
        page = assert_json(
            client.get(path, params={"status": "all", "limit": 1}), 200, "change_plan_page"
        )
        cursor = page["next_cursor"]
        assert cursor
        assert_problem(client.get(path, params={"cursor": cursor}), 400, "validation_error")
        assert_problem(
            client.get(session_plans(other_id), params={"status": "all", "cursor": cursor}),
            400,
            "validation_error",
        )
        assert_problem(
            client.get("/change-plans", params={"status": "all"}), 400, "validation_error"
        )
    finally:
        assert_json(client.post(f"{plan_path(pending)}/decline"), 200, "change_plan_detail")
        assert client.delete(f"/skills/{resource_id}").status_code == 204
