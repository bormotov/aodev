"""Black-box checks for the optional Debate scenario."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from board_workflow import assert_scenario_history, workflow_url
from conftest import auth_headers
from test_agents import create_agent
from test_projects import assert_json, assert_problem, create_project, set_board
from test_review_scenario import await_progress, history, launch

type DebateAPI = tuple[httpx.Client, str, list[dict]]


@pytest.fixture
def debate_api(base_url: str) -> Iterator[DebateAPI]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        capabilities = set(info["capabilities"])
        if "scenario-runs-debate" not in capabilities:
            pytest.skip("implementation does not advertise scenario-runs-debate")
        assert {"project-board-runs", "scenario-runs-ideas"} <= capabilities
        projects = f"/workspaces/{info['active_workspace_id']}/projects"
        with ExitStack() as cleanup:
            project = create_project(client, projects, name=f"Debate {uuid4().hex}")
            detail = f"{projects}/{project['id']}"
            cleanup.callback(client.delete, detail)
            set_board(client, detail, True)
            backends = [
                item["id"] for item in client.get("/backends").raise_for_status().json()["backends"]
            ]
            backend = os.getenv("CONFORMANCE_DEBATE_BACKEND_ID")
            backend = backend or ("conformance" if "conformance" in backends else backends[0])
            agent = create_agent(client, backend)
            cleanup.callback(client.post, f"/agents/{agent['id']}/archive")

            def delete_sessions() -> None:
                sessions = client.get("/sessions", params={"project_id": project["id"]})
                for session in sessions.raise_for_status().json()["items"]:
                    path = f"/sessions/{session['id']}"
                    if (scenario := session.get("scenario")) and scenario["status"] == "running":
                        client.post(f"{path}/messages/{scenario['message_id']}/cancel")
                    client.delete(path)

            cleanup.callback(delete_sessions)
            roster = [{"agent_id": agent["id"], "display_name": name} for name in ("One", "Two")]
            yield client, f"{detail}/board", roster


@pytest.fixture
def scripted_debate(debate_api: DebateAPI) -> DebateAPI:
    if not os.getenv("CONFORMANCE_DEBATE_BACKEND_ID"):
        pytest.skip("set CONFORMANCE_DEBATE_BACKEND_ID for scripted Debate cases")
    return debate_api


def make_card(client: httpx.Client, board: str, description: str) -> str:
    card = assert_json(
        client.post(
            f"{board}/cards",
            json=dict(
                creation_id=uuid4().hex, title="Debate", description=description, task_type="debate"
            ),
        ),
        201,
        "project_board_card",
    )
    return f"{board}/cards/{card['id']}"


def launch_body(roster: list[dict], **settings: object) -> dict:
    return dict(launch_id=uuid4().hex, task_type="debate", agent_participants=roster, **settings)


def continuation(card: str, request: dict) -> str:
    return f"{card}/runs/{request['launch_id']}/debate/continue"


def edits(round_number: int = 1, **changes: object) -> dict:
    return {"round": round_number, "closures": [], "constraints": [], "questions": [], **changes}


def test_debate_launch_validation_and_replay(debate_api: DebateAPI) -> None:
    client, board, roster = debate_api
    brief = "  Conformance Debate launch.\n"
    card = make_card(client, board, brief)
    body = launch_body(roster)
    for change in [
        {"agent_participants": roster[:1]},
        {"agent_participants": roster * 3},
        {"holder_index": 0},
        {"max_proposals": 3},
        {"unknown": True},
        *({"max_rounds": limit} for limit in (0, 11, True, "3", 2.5, None)),
    ]:
        assert_problem(
            client.post(workflow_url(client, f"{card}/runs"), json=body | change),
            400,
            "validation_error",
        )
    assert_problem(
        client.post(
            workflow_url(client, f"{card}/runs"), json=body | {"input_result_id": uuid4().hex}
        ),
        404,
        "project_board_result_not_found",
    )
    assert history(client, card) == []
    assert (
        client.get("/sessions", params={"project_id": board.split("/")[-2]}).json()["items"] == []
    )
    run = launch(client, card, body)
    session = f"/sessions/{run['session_id']}"
    state = assert_json(client.get(session), 200, "session")
    members = [member for member in state["session_participants"] if member["kind"] == "agent"]
    assert [member["agent_id"] for member in members] == [roster[0]["agent_id"]] * 2
    assert len({member["id"] for member in members}) == 2
    assert state["scenario"]["debate"]["max_rounds"] == 3
    assert client.get(f"{session}/messages").json()["items"][0]["content"] == [
        {"type": "text", "text": brief}
    ]
    assert launch(client, card, body | {"max_rounds": 3}) == run
    for change in (
        {"max_rounds": 4},
        {"agent_participants": roster[::-1]},
        {"input_result_id": "other"},
    ):
        assert_problem(
            client.post(workflow_url(client, f"{card}/runs"), json=body | change),
            409,
            "project_board_run_conflict",
        )
    assert [item["launch_id"] for item in history(client, card)] == [body["launch_id"]]


def test_debate_pause_intervention_and_replay(scripted_debate: DebateAPI) -> None:
    client, board, roster = scripted_debate
    card = make_card(client, board, "Conformance Debate intervention.")
    body = launch_body(roster, max_rounds=2)
    run = launch(client, card, body)
    session = f"/sessions/{run['session_id']}"
    for phase in ("seed", "critique", "reply", "verdict", "new_ideas", "waiting"):
        progress = await_progress(client, session, lambda p, phase=phase: p["phase"] == phase)
        assert progress["status"] == "running"
        assert progress["debate"]["round"] == 1
    assert assert_json(client.get(session), 200, "session")["scenario"] == progress
    assert_problem(
        client.post(f"{session}/turns", json={"text": "Competing input"}), 409, "answers_pending"
    )

    first, second = progress["debate"]["ideas"]
    assert first["original_text"] == second["original_text"]
    assert first["id"] != second["id"]
    assert first["author"]["membership_id"] != second["author"]["membership_id"]
    path = continuation(card, body)
    if auth_headers():
        with httpx.Client(base_url=client.base_url) as anonymous:
            assert anonymous.post(path, json=edits()).status_code == 401
    if token := os.getenv("CONFORMANCE_DEBATE_AGENT_TOKEN"):
        with httpx.Client(
            base_url=client.base_url, headers={"Authorization": f"Bearer {token}"}
        ) as agent:
            assert_problem(
                agent.post(path, json=edits()), 403, "project_board_debate_human_required"
            )
    projects = board.rsplit("/", 2)[0]
    foreign = create_project(client, projects, name=f"Foreign Debate {uuid4().hex}")
    foreign_detail = f"{projects}/{foreign['id']}"
    try:
        set_board(client, foreign_detail, True)
        foreign_path = f"{foreign_detail}/board" + path.removeprefix(board)
        assert_problem(
            client.post(foreign_path, json=edits()), 404, "project_board_debate_not_found"
        )
    finally:
        client.delete(foreign_detail)

    for invalid in (
        edits(closures=[{"idea_id": first["id"], "reason": " "}]),
        edits(closures=[{"idea_id": first["id"], "reason": "Budget"}] * 2),
        edits(constraints=[" "]),
        edits(actor_id="spoofed"),
    ):
        assert_problem(client.post(path, json=invalid), 422, "project_board_debate_invalid")
    assert assert_json(client.get(session), 200, "session")["scenario"] == progress
    request = edits(
        closures=[{"idea_id": first["id"], "reason": "Budget"}],
        constraints=["Use existing equipment"],
        questions=["How much will it cost?"],
    )
    for _ in range(2):
        advanced = assert_json(client.post(path, json=request), 200, "scenario_progress")
        assert advanced["message_id"] == progress["message_id"]
        assert advanced["debate"]["round"] == 2
        [committed] = advanced["debate"]["user_input"]
        assert committed["actor_id"] == advanced["debate"]["ideas"][0]["withdrawal"]["actor_id"]
    assert_problem(client.post(path, json=edits()), 409, "project_board_debate_conflict")
    final = await_progress(client, session, lambda p: p["status"] == "completed")
    question = final["debate"]["user_input"][0]["questions"][0]
    assert {answer["author"]["membership_id"] for answer in question["answers"]} == {
        idea["author"]["membership_id"] for idea in (first, second)
    }
    assert len(history(client, card)) == 1


def test_debate_stop_while_waiting(scripted_debate: DebateAPI) -> None:
    client, board, roster = scripted_debate
    card = make_card(client, board, "Conformance Debate intervention.")
    body = launch_body(roster)
    run = launch(client, card, body)
    session = f"/sessions/{run['session_id']}"
    waiting = await_progress(client, session, lambda p: p["phase"] == "waiting")
    assert_scenario_history(client, card, run, "running")
    for _ in range(2):
        cancelled = assert_json(
            client.post(f"{session}/messages/{waiting['message_id']}/cancel"), 200, "session"
        )
        assert cancelled["scenario"]["status"] == "cancelled"
    assert_problem(
        client.post(continuation(card, body), json=edits()), 409, "project_board_debate_conflict"
    )
    assert client.post(f"{session}/turns", json={"text": "Ordinary follow-up."}).status_code == 202
    [entry] = history(client, card)
    assert entry["scenario_status"] == "cancelled" and entry.get("result_id") is None
    assert_scenario_history(client, card, run, "cancelled")
    assert (
        assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")["items"] == []
    )


def result_after(client: httpx.Client, board: str, session: str) -> dict:
    final = await_progress(client, session, lambda p: p["status"] == "completed")
    return assert_json(
        client.get(f"{board}/results/{final['result_id']}"), 200, "project_board_result"
    )


@pytest.mark.parametrize("script", ["empty", "repeated"])
def test_debate_stops_when_nothing_new_is_accepted(scripted_debate: DebateAPI, script: str) -> None:
    client, board, roster = scripted_debate
    card = make_card(client, board, f"Conformance Debate {script}.")
    body = launch_body(roster, max_rounds=3)
    run = launch(client, card, body)
    session = f"/sessions/{run['session_id']}"
    if script == "repeated":
        waiting = await_progress(client, session, lambda p: p["phase"] == "waiting")
        assert waiting["debate"]["round"] == 1
        assert_json(client.post(continuation(card, body), json=edits()), 200, "scenario_progress")
    result = result_after(client, board, session)["debate"]
    assert result["stop_reason"] == "no_new_arguments_or_ideas"
    assert result["rounds"] == (2 if script == "repeated" else 1)
    if script == "repeated":
        [dispute] = result["disputes"]
        [objection] = result["objections"]
        assert objection["id"] == dispute and objection["status"] == "outstanding"
        assert len(objection["exchanges"]) == 4
    else:
        assert result["disputes"] == result["objections"] == []


def test_debate_all_scheduled_critiques_fail(scripted_debate: DebateAPI) -> None:
    client, board, roster = scripted_debate
    card = make_card(client, board, "Conformance Debate failure.")
    run = launch(client, card, launch_body(roster))
    session = f"/sessions/{run['session_id']}"
    failed = await_progress(client, session, lambda p: p["status"] == "failed")
    assert failed["phase"] == "critique"
    assert len(failed["debate"]["failures"]) == failed["failure_count"] == 2
    assert failed.get("result_id") is None
    assert_scenario_history(client, card, run, "failed")
    assert (
        assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")["items"] == []
    )


def test_debate_result_survives_chat_deletion_and_can_be_attached(
    scripted_debate: DebateAPI,
) -> None:
    client, board, roster = scripted_debate
    roster = [*roster, {**roster[0], "display_name": "Three"}]
    brief = "Conformance Debate publication."
    card = make_card(client, board, brief)
    body = launch_body(roster, max_rounds=2)
    run = launch(client, card, body)
    session = f"/sessions/{run['session_id']}"
    await_progress(client, session, lambda p: p["phase"] == "waiting")
    assert_json(client.post(continuation(card, body), json=edits()), 200, "scenario_progress")
    document = result_after(client, board, session)
    assert_scenario_history(client, card, run, "completed", document["id"])
    assert document["kind"] == "debate"
    assert document["card_id"] == card.rsplit("/", 1)[-1]
    assert document["options"] == document["unscored_option_ids"] == []
    assert len(document["failures"]) == 1
    result = document["debate"]
    assert result["stop_reason"] == "round_limit" and result["rounds"] == 2
    [withdrawn] = result["withdrawals"]
    assert withdrawn["author"]["name"] == "One"
    assert withdrawn["withdrawal"]["actor_kind"] == "agent"
    assert withdrawn["withdrawal"]["actor_id"] == withdrawn["author"]["membership_id"]
    assert withdrawn["withdrawal"]["reason"].strip()
    [addition] = [idea for idea in result["survivors"] if idea["unexamined"]]
    assert addition["introduced_round"] == 2 and addition["author"]["name"] == "Two"
    [dispute] = result["disputes"]
    objection = next(item for item in result["objections"] if item["id"] == dispute)
    assert objection["status"] == "outstanding" and objection["critic"]["name"] == "One"
    assert objection["idea_id"] in {idea["id"] for idea in result["survivors"]}
    assert assert_json(client.get(card), 200, "project_board_card")["description"] == brief

    assert client.delete(session).status_code == 204
    [entry] = history(client, card)
    assert not entry["available"] and entry["result_id"] == document["id"]
    assert (
        assert_json(client.get(f"{board}/results/{document['id']}"), 200, "project_board_result")
        == document
    )
    [summary] = assert_json(client.get(f"{board}/results"), 200, "project_board_result_page")[
        "items"
    ]
    assert (summary["id"], summary["kind"]) == (document["id"], "debate")

    followup_brief = "Conformance Debate reference."
    followup = make_card(client, board, followup_brief)
    later = launch(client, followup, launch_body(roster[:2], input_result_id=document["id"]))
    later_session = f"/sessions/{later['session_id']}"
    assert client.get(f"{later_session}/messages").json()["items"][0]["content"] == [
        {"type": "text", "text": followup_brief}
    ]
    assert result_after(client, board, later_session)["kind"] == "debate"
