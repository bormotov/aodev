"""HTTP conformance for the optional Ideas scenario run capability."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from board_workflow import assert_scenario_history, run_schema, workflow_url
from conftest import auth_headers
from test_agents import create_agent
from test_projects import assert_json, assert_problem, create_project, set_board
from test_user_input import validator


def test_result_fixtures_match_result_schema() -> None:
    fixture_dir = Path(__file__).parents[1] / "fixtures"
    fixtures = json.loads((fixture_dir / "scenario-results.json").read_text(encoding="utf-8"))
    for result in fixtures.values():
        validator("project_board_result").validate(result)
    cases = json.loads((fixture_dir / "scenario-http-cases.json").read_text(encoding="utf-8"))
    validator("project_board_result_page").validate(cases["list_results"]["body"])
    validator("project_board_card_run_create").validate(
        cases["attach_after_source_chat_deletion"]["request"]
    )
    validator("problem").validate(cases["foreign_or_unavailable_reference"]["problem"])


@pytest.fixture
def ideas_api(base_url: str) -> Iterator[tuple[httpx.Client, str]]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        capabilities = set(info["capabilities"])
        if "scenario-runs-ideas" not in capabilities:
            pytest.skip("implementation does not advertise scenario-runs-ideas")
        assert "project-board-runs" in capabilities
        project = create_project(
            client,
            f"/workspaces/{info['active_workspace_id']}/projects",
            name=f"Ideas {uuid4().hex}",
        )
        detail = f"/workspaces/{info['active_workspace_id']}/projects/{project['id']}"
        set_board(client, detail, True)
        yield client, detail
        client.delete(detail)


def test_ideas_launch_validation_and_replay(
    ideas_api: tuple[httpx.Client, str],
) -> None:
    client, detail = ideas_api
    backends = client.get("/backends").json()["backends"]
    assert backends
    backend_ids = [item["id"] for item in backends]
    agent = create_agent(client, "conformance" if "conformance" in backend_ids else backend_ids[0])
    session_id: str | None = None
    try:
        board = f"{detail}/board"
        listed = assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")
        assert listed["items"] == []
        assert_problem(
            client.get(f"{board}/results/{uuid4().hex}"),
            404,
            "project_board_result_not_found",
        )
        card = assert_json(
            client.post(
                f"{board}/cards",
                json={
                    "creation_id": uuid4().hex,
                    "title": "Compare approaches",
                    "description": "Keep this launch brief unchanged.",
                    "task_type": "ideas",
                },
            ),
            201,
            "project_board_card",
        )
        card_path = f"{board}/cards/{card['id']}"
        roster = [
            {"agent_id": agent["id"], "display_name": "First"},
            {"agent_id": agent["id"], "display_name": "Second"},
        ]
        invalid = (
            {"agent_participants": [roster[0]]},
            {"agent_participants": roster, "max_proposals": 0},
            {"agent_participants": roster, "max_proposals": 11},
            {"agent_participants": roster, "max_proposals": 2, "unknown": True},
        )
        for extra in invalid:
            assert_problem(
                client.post(
                    workflow_url(client, f"{card_path}/runs"),
                    json={"launch_id": uuid4().hex, "task_type": "ideas", **extra},
                ),
                400,
                "validation_error",
            )

        launch = {
            "launch_id": uuid4().hex,
            "task_type": "ideas",
            "agent_participants": roster,
            "max_proposals": 2,
        }
        result = assert_json(
            client.post(workflow_url(client, f"{card_path}/runs"), json=launch),
            201,
            run_schema(client),
        )
        session_id = result["session_id"]
        assert result["task_type"] == "ideas"
        session = assert_json(client.get(f"/sessions/{session_id}"), 200, "session")
        progress = session["scenario"]
        assert progress["message_id"]
        assert progress["phase"] in {"proposal", "grouping", "scoring", "publication"}
        assert 0 <= progress["completed_steps"] <= progress["total_steps"]
        assert progress["failure_count"] >= 0
        public_messages = client.get(f"/sessions/{session_id}/messages").json()["items"]
        public_history = json.dumps(public_messages, sort_keys=True)
        for private_field in ("membership_id", "proposal_payload", "grouping_payload", "ballots"):
            assert private_field not in public_history
        assert (
            assert_json(
                client.post(workflow_url(client, f"{card_path}/runs"), json=launch),
                201,
                run_schema(client),
            )
            == result
        )

        if progress["status"] == "running":
            busy = client.post(f"/sessions/{session_id}/turns", json={"text": "Queue another task"})
            if busy.status_code == 202:
                # A fast Ideas run can end between polling and submitting the ordinary turn.
                current = assert_json(client.get(f"/sessions/{session_id}"), 200, "session")
                assert current["scenario"]["status"] in {"completed", "failed", "cancelled"}
                next_message = busy.json()["user_message_id"]
                client.post(f"/sessions/{session_id}/messages/{next_message}/cancel")
            else:
                assert busy.status_code == 409, busy.text
                assert busy.json()["code"] in {"answers_pending", "session_busy"}
            message_path = f"/sessions/{session_id}/messages/{progress['message_id']}/cancel"
            stopped = assert_json(client.post(message_path), 200, "session")
            repeated_stop = assert_json(client.post(message_path), 200, "session")
            assert stopped["scenario"]["status"] in {"cancelled", "completed", "failed"}
            assert repeated_stop["scenario"]["status"] == stopped["scenario"]["status"]

        changed = {**launch, "max_proposals": 3}
        assert_problem(
            client.post(workflow_url(client, f"{card_path}/runs"), json=changed),
            409,
            "project_board_run_conflict",
        )
        history = assert_json(
            client.get(f"{card_path}/runs"), 200, "project_board_card_run_history"
        )["items"]
        entry = next(item for item in history if item["launch_id"] == launch["launch_id"])
        assert_scenario_history(
            client, card_path, result, entry["scenario_status"], entry.get("result_id")
        )

        changed_card = assert_json(
            client.patch(
                card_path,
                headers={"Content-Type": "application/merge-patch+json"},
                json={"task_type": "bug"},
            ),
            200,
            "project_board_card",
        )
        assert changed_card["task_type"] == "bug"
        assert_problem(
            client.post(
                workflow_url(client, f"{card_path}/runs"),
                json={**launch, "launch_id": uuid4().hex},
            ),
            409,
            "project_board_task_type_conflict",
        )
    finally:
        if session_id is not None:
            messages = client.get(f"/sessions/{session_id}/messages").json()["items"]
            if messages:
                client.post(f"/sessions/{session_id}/messages/{messages[0]['id']}/cancel")
            client.delete(f"/sessions/{session_id}")
        client.post(f"/agents/{agent['id']}/archive")
