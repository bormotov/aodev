"""Black-box conformance for typed configuration plan review."""

import os
from uuid import uuid4

import httpx
import pytest
from conftest import settings_write_url
from test_agent_roles import create_role
from test_agents import MERGE_PATCH, create_session
from test_change_plans import open_events, run_proposal
from test_change_plans import plans_api as plans_api
from test_change_plans import proposer as proposer
from test_user_input import assert_json, assert_problem, validator

pytestmark = pytest.mark.usefixtures("edits_api")
REVIEW = "/configuration-plans"


@pytest.fixture
def edits_api(plans_api: httpx.Client) -> httpx.Client:
    info = assert_json(plans_api.get("/info"), 200, "info")
    if "change-plan-edits" not in info["capabilities"]:
        pytest.skip("implementation does not advertise change-plan-edits")
    return plans_api


def edit_role(key: str, role_id: str, name: str) -> dict:
    return {
        "key": key,
        "kind": "role",
        "operation": "update",
        "target_id": role_id,
        "fields": {"name": name},
    }


def page(client: httpx.Client, path: str, **params: str | int) -> dict:
    return assert_json(client.get(path, params=params), 200, "configuration_plan_page")


def lookup(client: httpx.Client, plan_id: str) -> dict:
    return assert_json(client.get(f"{REVIEW}/{plan_id}"), 200, "configuration_plan_detail")


def submit(client: httpx.Client, session_id: str, items: list[dict]) -> dict:
    turn = run_proposal(client, session_id, items)
    result = page(client, f"/sessions/{session_id}{REVIEW}", limit=50)
    matches = [item for item in result["items"] if item["turn_id"] == turn["id"]]
    assert len(matches) == 1
    return matches[0]


def next_event(records, event_type: str, plan: dict) -> str:
    event, event_id, data = next(frame for frame in records if frame[0] == event_type)
    validator("session_event").validate(data)
    validator("configuration_plan_session_event").validate(data)
    assert event == data["type"]
    assert (data["plan_id"], data["session_id"], data["turn_id"]) == (
        plan["id"],
        plan["session_id"],
        plan["turn_id"],
    )
    return event_id


def test_configuration_plan_review_and_decline_replay(edits_api, proposer) -> None:
    client = edits_api
    session_id = create_session(client, agent_id=proposer["id"])["id"]
    events = f"/sessions/{session_id}/events"
    role = create_role(client)
    change = edit_role("rename", role["id"], f"<b>Literal {uuid4().hex}</b>")
    with open_events(client, events) as records:
        plan = submit(client, session_id, [change])
        cursor = next_event(records, "configuration_plan.submitted", plan)
    path = f"{REVIEW}/{plan['id']}"
    reviewed = lookup(client, plan["id"])
    assert reviewed["review"][0]["operation"] == change
    values = reviewed["review"][0]["changes"][0]
    assert values["path"] == ["name"]
    assert values["before"][0]["value"] == role["name"]
    assert values["after"][0]["value"] == change["fields"]["name"]
    assert assert_json(client.get(f"/roles/{role['id']}"), 200, "role") == role

    for action in ("apply", "decline"):
        assert_problem(
            client.post(f"/change-plans/{plan['id']}/{action}"), 404, "change_plan_not_found"
        )
    assert lookup(client, plan["id"])["status"] == "pending_review"
    declined = assert_json(client.post(f"{path}/decline"), 200, "configuration_plan_detail")
    assert declined["status"] == "declined"
    assert declined["review"] == reviewed["review"]
    assert lookup(client, plan["id"]) == declined
    assert page(client, f"/sessions/{session_id}{REVIEW}")["items"] == []
    assert [item["id"] for item in page(client, REVIEW, status="declined")["items"]].count(
        plan["id"]
    ) == 1
    with open_events(client, events, last_event_id=cursor) as replay:
        assert next_event(replay, "configuration_plan.declined", plan) != cursor
    assert assert_json(client.get(f"/roles/{role['id']}"), 200, "role") == role


def test_only_stored_plan_applies_and_stale_targets_conflict(edits_api, proposer) -> None:
    client = edits_api
    session_id = create_session(client, agent_id=proposer["id"])["id"]
    stale, independent = create_role(client), create_role(client)
    fresh_name = f"Reviewed {uuid4().hex}"
    plan = submit(
        client,
        session_id,
        [
            edit_role("stale", stale["id"], f"Stale {uuid4().hex}"),
            edit_role("independent", independent["id"], fresh_name),
        ],
    )
    path = f"{REVIEW}/{plan['id']}"
    before = lookup(client, plan["id"])
    assert_problem(
        client.post(f"{path}/apply", json={"items": [], "approver_id": "replacement"}),
        400,
        "validation_error",
    )
    assert lookup(client, plan["id"]) == before
    intervening = f"Intervening {uuid4().hex}"
    stale_path = f"/roles/{stale['id']}"
    assert_json(
        client.patch(
            settings_write_url(client, stale_path), headers=MERGE_PATCH, json={"name": intervening}
        ),
        200,
        "role",
    )
    after = lookup(client, plan["id"])
    assert after["review"] == before["review"]
    assert after["conflict_preview"][0]["state"] == "conflict"
    applied = assert_json(client.post(f"{path}/apply"), 200, "configuration_plan_detail")
    assert applied["status"] == "applied"
    assert applied["review"] == before["review"]
    assert [(item["key"], item["state"]) for item in applied["items"]] == [
        ("stale", "conflict"),
        ("independent", "updated"),
    ]
    assert assert_json(client.get(stale_path), 200, "role")["name"] == intervening
    assert assert_json(client.get(f"/roles/{independent['id']}"), 200, "role")["name"] == fresh_name
    assert client.delete(f"/sessions/{session_id}").status_code == 204
    assert lookup(client, plan["id"]) == applied
    assert plan["id"] in {item["id"] for item in page(client, REVIEW, status="applied")["items"]}


def test_configuration_plan_isolated_from_other_authenticated_reviewer(
    edits_api, proposer, base_url
) -> None:
    alternate = os.environ.get("CONFORMANCE_ALTERNATE_REVIEWER_TOKEN")
    if not alternate:
        pytest.skip("set CONFORMANCE_ALTERNATE_REVIEWER_TOKEN for the second human identity")
    client = edits_api
    with httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {alternate}"}) as other:
        reviewer, foreign_reviewer = client.get("/me"), other.get("/me")
        assert reviewer.status_code == foreign_reviewer.status_code == 200
        assert reviewer.json()["id"] != foreign_reviewer.json()["id"]
        session_id = create_session(client, agent_id=proposer["id"])["id"]
        role = create_role(client)
        plan = submit(
            client,
            session_id,
            [
                edit_role("rename", role["id"], f"Private {uuid4().hex}"),
            ],
        )
        path = f"{REVIEW}/{plan['id']}"
        assert plan["id"] not in {item["id"] for item in page(other, REVIEW)["items"]}
        for method, suffix in (("GET", ""), ("POST", "/apply"), ("POST", "/decline")):
            assert_problem(other.request(method, path + suffix), 404, "change_plan_not_found")
        assert lookup(client, plan["id"])["status"] == "pending_review"
