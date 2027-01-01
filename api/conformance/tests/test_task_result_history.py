"""HTTP checks for the negotiated board worker lifecycle and card result history."""

import json
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from board_workflow import CAPABILITY, assert_scenario_history
from conftest import v2_url
from test_agents import create_agent
from test_board_session_summaries import delete_session, wait_for_session
from test_projects import _project_api, assert_json, assert_problem
from test_review_scenario import await_progress
from test_session_panel import frames, next_event, open_events
from test_task_session_links import card, chat, project, take, tool_card, user_input

Fixture = tuple[httpx.Client, str, str, ExitStack]


@pytest.fixture
def history_api(base_url: str) -> Iterator[Fixture]:
    for client, _, collection in _project_api(base_url, CAPABILITY):
        with ExitStack() as cleanup:
            project_id, project_path = project(client, collection, cleanup)
            yield client, project_id, project_path, cleanup


def read_card(client: httpx.Client, path: str) -> dict:
    return assert_json(client.get(path), 200, "project_board_card")


def results(client: httpx.Client, path: str, **params: int | str) -> dict:
    return assert_json(
        client.get(f"{path}/results", params=params), 200, "project_board_card_result_page"
    )


def start(client: httpx.Client, path: str, request_id: str | None = None) -> dict:
    return assert_json(
        client.post(v2_url(client, f"{path}/take"), json={"request_id": request_id or uuid4().hex}),
        200,
        "project_board_take_receipt",
    )


def finish_input(worker_id: str, summary: str = "Completed the task.") -> dict:
    return {"worker_id": worker_id, "request_id": uuid4().hex, "summary": summary}


def finish(client: httpx.Client, path: str, body: dict) -> dict:
    return assert_json(
        client.post(v2_url(client, f"{path}/finish"), json=body),
        200,
        "project_board_finish_receipt",
    )


def test_legacy_workflow_writes_are_retired(history_api: Fixture) -> None:
    client, project_id, owner, cleanup = history_api
    path = card(client, owner, "Retirement", description="Run the check.")
    before = read_card(client, path)
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    actions: dict[str, dict] = {"take": {}, "finish": {}}
    if "project-board-runs" in capabilities:
        actions["runs"] = {"launch_id": uuid4().hex, "task_type": "task", "agent_id": "missing"}
    if "task-session-links" in capabilities:
        backend = client.get("/backends").raise_for_status().json()["backends"][0]["id"]
        session_id = chat(client, cleanup, project_id=project_id, backend_id=backend)
        actions["take-into-chat"] = {"session_id": session_id, "request_id": uuid4().hex}
    for action, body in actions.items():
        response = (
            client.post(f"{path}/{action}", json=body) if body else client.post(f"{path}/{action}")
        )
        problem = assert_problem(response, 410, "board_workflow_version_retired")
        assert f"/v2{path}/{action}" in problem["detail"]
        assert read_card(client, path) == before


def test_manual_start_from_all_columns_and_stable_history_pages(history_api: Fixture) -> None:
    client, _, owner, _ = history_api
    path = card(client, owner, "Repeat")
    backlog = read_card(client, path)
    request_id = uuid4().hex
    first = start(client, path, request_id)
    second = start(client, path)
    assert start(client, path, request_id) == first
    assert first["card"]["column_id"] != backlog["column_id"]
    assert second["card"]["column_id"] == first["card"]["column_id"]
    assert len(second["card"]["active_workers"]) == 2
    one = finish(
        client,
        path,
        {
            **finish_input(first["worker"]["id"], "First summary."),
            "request_id": f"board-history-tie-{uuid4().hex}",
        },
    )
    assert one["card"]["column_id"] == first["card"]["column_id"]
    two = finish(
        client,
        path,
        {
            **finish_input(second["worker"]["id"], "Second summary."),
            "request_id": f"board-history-tie-{uuid4().hex}",
        },
    )
    if os.getenv("CONFORMANCE_BOARD_HISTORY_TIES") == "1":
        assert one["result"]["created_at"] == two["result"]["created_at"]
    assert two["card"]["column_id"] != one["card"]["column_id"]
    assert two["card"]["active_workers"] == []
    first_page = results(client, path, limit=1)
    assert first_page["items"] == [two["result"]]
    assert first_page["next_cursor"]

    third = start(client, path)
    assert third["card"]["column_id"] == first["card"]["column_id"]
    assert third["card"]["taker"] == first["card"]["taker"]
    assert third["card"]["result_count"] == 2
    finish(
        client,
        path,
        {
            **finish_input(third["worker"]["id"]),
            "request_id": f"board-history-tie-{uuid4().hex}",
        },
    )
    assert results(client, path, cursor=first_page["next_cursor"]) == {
        "items": [one["result"]],
        "next_cursor": None,
    }
    other = card(client, owner, "Other card")
    assert_problem(
        client.get(f"{other}/results", params={"cursor": first_page["next_cursor"]}),
        400,
        "validation_error",
    )


def test_parallel_finishes_replay_and_exact_targets(history_api: Fixture) -> None:
    client, _, owner, _ = history_api
    path = card(client, owner, "Concurrent finish")
    other = card(client, owner, "Foreign worker")
    worker = start(client, path)["worker"]["id"]
    foreign = start(client, other)["worker"]["id"]
    active = start(client, path)["worker"]["id"]
    route = v2_url(client, f"{path}/finish")
    assert_problem(client.post(route, json=finish_input(foreign)), 409, "board_worker_conflict")
    valid = finish_input(worker)
    for bad in ({**valid, "summary": " \n\t"}, {**valid, "extra": True}):
        assert_problem(client.post(route, json=bad), 400, "validation_error")
    competing = finish_input(worker, "Other finisher.")
    bodies = [valid, competing]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda body: client.post(route, json=body), bodies))
    assert sorted(response.status_code for response in responses) == [200, 409]
    for body, response in zip(bodies, responses, strict=True):
        if response.status_code == 409:
            assert_problem(response, 409, "board_worker_conflict")
            continue
        receipt = assert_json(response, 200, "project_board_finish_receipt")
        assert finish(client, path, body) == receipt
        assert_problem(
            client.post(route, json={**body, "summary": "Changed."}),
            409,
            "board_work_request_conflict",
        )
        assert results(client, path)["items"] == [receipt["result"]]
    assert [item["id"] for item in read_card(client, path)["active_workers"]] == [active]
    assert [item["id"] for item in read_card(client, other)["active_workers"]] == [foreign]


@pytest.mark.parametrize("failure_last", [False, True])
def test_terminal_order_with_failed_chat(history_api: Fixture, failure_last: bool) -> None:
    client, project_id, owner, cleanup = history_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    if "task-session-links" not in capabilities:
        pytest.skip("requires task-session-links")
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic /fail fixture")
    session_id = chat(client, cleanup, project_id=project_id, backend_id="conformance")
    path = card(client, owner, "/fail")
    manual = start(client, path)
    body = finish_input(manual["worker"]["id"])
    if failure_last:
        finish(client, path, body)
    turn, _ = take(client, path, session_id)
    wait_for_session(client, session_id, active_turn_id=None)
    assert user_input(client, session_id, turn)["content"] == [{"type": "text", "text": "/fail"}]
    failure = results(client, path)["items"][0]
    assert failure["outcome"] == "failed" and failure["summary"] and "document" not in failure
    assert failure["worker"]["id"] == turn["worker_id"]
    if not failure_last:
        finish(client, path, body)
    current = read_card(client, path)
    assert current["result_count"] == 2 and current["active_workers"] == []
    assert (current["column_id"] == manual["card"]["column_id"]) is failure_last


@pytest.mark.parametrize("starting_column", ["backlog", "in_progress", "done"])
def test_group_run_contributes_one_ordered_worker(
    history_api: Fixture, starting_column: str
) -> None:
    client, _, owner, cleanup = history_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    if "project-board-runs" not in capabilities:
        pytest.skip("requires project-board-runs")
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic ordinary responders")
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    path = card(client, owner, "Parallel roster", description="Reply with the task status.")
    manual = start(client, path) if starting_column != "backlog" else None
    if starting_column == "done":
        finish(client, path, finish_input(manual["worker"]["id"]))
    request = {
        "launch_id": uuid4().hex,
        "task_type": "task",
        "agent_participants": [
            {"agent_id": agent["id"], "display_name": name} for name in ("First", "Second")
        ],
    }
    run_url = v2_url(client, f"{path}/runs")
    admission = assert_json(client.post(run_url, json=request), 201, "project_board_card_run_v2")
    cleanup.callback(delete_session, client, admission["session_id"])
    assert (
        assert_json(client.post(run_url, json=request), 201, "project_board_card_run_v2")
        == admission
    )
    wait_for_session(client, admission["session_id"], active_turn_id=None)
    workers = {worker["id"]: worker for worker in read_card(client, path)["active_workers"]}
    expected = {admission["worker_id"]}
    if starting_column == "in_progress":
        expected.add(manual["worker"]["id"])
    assert set(workers) == expected
    board = assert_json(client.get(f"{owner}/board"), 200, "project_board")
    progress_id = next(
        column["id"] for column in board["columns"] if column["role"] == "in_progress"
    )
    assert read_card(client, path)["column_id"] == progress_id
    roster = workers[admission["worker_id"]]["roster"]
    assert [(member["name"], member["agent_id"]) for member in roster] == [
        ("First", agent["id"]),
        ("Second", agent["id"]),
    ]
    assert roster[0]["membership_id"] != roster[1]["membership_id"]


def test_admitted_chat_keeps_its_original_ordered_snapshot(history_api: Fixture) -> None:
    client, project_id, owner, cleanup = history_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    if "task-session-links" not in capabilities:
        pytest.skip("requires task-session-links")
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic task context fixture")
    session_id = chat(client, cleanup, project_id=project_id, backend_id="conformance")
    path = card(client, owner, "/task-history-context")
    for text in ("First.", "Second."):
        worker = start(client, path)["worker"]["id"]
        finish(client, path, finish_input(worker, text))
    turn, _ = take(client, path, session_id)
    wait_for_session(client, session_id, active_turn_id=None)
    assert user_input(client, session_id, turn)["content"] == [
        {"type": "text", "text": "/task-history-context"}
    ]
    messages = client.get(f"/sessions/{session_id}/messages").raise_for_status().json()["items"]
    [reply] = [message for message in messages if message["role"] == "assistant"]
    [context] = json.loads(reply["content"][0]["text"])
    assert context["worker_id"] == turn["worker_id"] and context["title"] == "/task-history-context"
    assert [row["summary"] for row in context["prior_results"]] == ["First.", "Second."]
    later = start(client, path)["worker"]["id"]
    finish(client, path, finish_input(later, "Later."))
    page = tool_card(client, session_id, "inspect", worker_id=turn["worker_id"], limit=1)
    assert [row["summary"] for row in page["items"]] == ["First."]
    rest = tool_card(
        client, session_id, "inspect", worker_id=turn["worker_id"], cursor=page["next_cursor"]
    )
    assert [row["summary"] for row in rest["items"]] == ["Second."]


def test_stopping_running_scenario_yields_one_text_result(history_api: Fixture) -> None:
    client, _, owner, cleanup = history_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    if not {"project-board-runs", "scenario-runs-ideas"} <= set(capabilities):
        pytest.skip("requires Ideas scenario runs")
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic slow Ideas fixture")
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    path = card(client, owner, "Stop a scenario", description="/slow", task_type="ideas")
    request = {
        "launch_id": uuid4().hex,
        "task_type": "ideas",
        "agent_participants": [
            {"agent_id": agent["id"], "display_name": name} for name in ("First", "Second")
        ],
    }
    run = assert_json(
        client.post(v2_url(client, f"{path}/runs"), json=request), 201, "project_board_card_run_v2"
    )
    cleanup.callback(delete_session, client, run["session_id"])
    session_path = f"/sessions/{run['session_id']}"
    scenario = assert_json(client.get(session_path), 200, "session")["scenario"]
    location = f"{session_path}/messages/{scenario['message_id']}/cancel"
    cleanup.callback(client.post, location)
    [worker] = read_card(client, path)["active_workers"]
    assert worker["id"] == run["worker_id"] and worker["scenario_controlled"]
    assert_problem(
        client.post(v2_url(client, f"{path}/finish"), json=finish_input(worker["id"])),
        409,
        "board_worker_conflict",
    )
    for _ in range(2):
        stopped = assert_json(client.post(location), 200, "session")
        assert stopped["scenario"]["status"] == "cancelled"
    [result] = results(client, path)["items"]
    assert result["worker"]["id"] == worker["id"] and result["outcome"] == "cancelled"
    assert result["summary"] and "document" not in result
    assert read_card(client, path)["active_workers"] == []
    assert client.get(f"{owner}/board/results/{result['id']}").status_code == 404


def test_agent_finishes_only_the_selected_worker(history_api: Fixture) -> None:
    client, project_id, owner, cleanup = history_api
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic board tool fixture")
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    session_id = chat(client, cleanup, project_id=project_id, agent_id=agent["id"])
    path = card(client, owner, "Assigned")
    target = start(client, path)["worker"]
    parallel = start(client, path)["worker"]
    result = tool_card(
        client,
        session_id,
        "finish",
        card_id=path.rsplit("/", 1)[-1],
        worker_id=target["id"],
        summary="Checked by the agent.",
    )
    assert [worker["id"] for worker in result["active_workers"]] == [parallel["id"]]
    [entry] = results(client, path)["items"]
    assert entry["id"] == result["result"]["id"]
    assert entry["author"] == {"kind": "agent", "id": agent["id"]}
    assert entry["worker"]["actor"] == target["actor"]


def test_agent_take_reuses_its_original_run(history_api: Fixture) -> None:
    client, project_id, owner, cleanup = history_api
    capabilities = set(client.get("/info").raise_for_status().json()["capabilities"])
    if "project-board-runs" not in capabilities:
        pytest.skip("requires project-board-runs")
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic board tool fixture")
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    path = card(client, owner, "Original assignment", description="Reply with status.")
    card_id = path.rsplit("/", 1)[-1]
    arguments = {"agent_id": agent["id"], "launch_id": uuid4().hex, "task_type": "task"}
    run = assert_json(
        client.post(v2_url(client, f"{path}/runs"), json=arguments),
        201,
        "project_board_card_run_v2",
    )
    session_id = run["session_id"]
    cleanup.callback(delete_session, client, session_id)
    wait_for_session(client, session_id, active_turn_id=None)
    original = read_card(client, path)
    [worker] = original["active_workers"]
    assert worker["origin"] == "run" and worker["id"] == run["worker_id"]
    stream_path = f"/sessions/{session_id}/events"
    baseline = None
    if "session-panel" in capabilities:
        with open_events(client, stream_path) as live:
            card(client, owner, "Event baseline")
            _, baseline, _ = next_event(live, "board.updated")
    inspected = tool_card(client, session_id, "inspect", card_id=card_id)
    [assignment] = inspected["active_workers"]
    assert assignment["assigned_to_you"] and assignment["can_finish"]
    for _ in range(2):
        receipt = tool_card(client, session_id, "take", card_id=card_id)
        assert receipt["reused"] and receipt["worker_id"] == worker["id"]
        assert receipt["assignment"]["origin"] == "run"
    assert read_card(client, path) == original
    if baseline is not None:
        card(client, owner, "Event sentinel")
        with open_events(
            client, stream_path, last_event_id=baseline, timeout=httpx.Timeout(10, read=0.3)
        ) as replay:
            changes = (data for name, _, data in frames(replay) if name == "board.updated")
            assert next(changes)["project_id"] == project_id
            with pytest.raises(httpx.ReadTimeout):
                next(changes)
    result = tool_card(
        client, session_id, "finish", card_id=card_id, worker_id=worker["id"], summary="Done."
    )
    assert not result["active_workers"]
    [entry] = results(client, path)["items"]
    assert entry["worker"]["id"] == worker["id"] and entry["launch_id"] == arguments["launch_id"]
    assert entry["author"] == {"kind": "agent", "id": agent["id"]}
    board = assert_json(client.get(f"{owner}/board"), 200, "project_board")
    assert result["column_id"] == next(
        col["id"] for col in board["columns"] if col["role"] == "done"
    )

    other_session = chat(client, cleanup, project_id=project_id, agent_id=agent["id"])
    restarted = tool_card(client, session_id, "take", card_id=card_id)
    assert not restarted["reused"] and restarted["worker_id"] != worker["id"]
    fresh = tool_card(client, other_session, "take", card_id=card_id)
    assert not fresh["reused"] and fresh["worker_id"] not in {worker["id"], restarted["worker_id"]}
    assert fresh["assignment"]["session_id"] == other_session
    assert {item["id"] for item in read_card(client, path)["active_workers"]} == {
        restarted["worker_id"],
        fresh["worker_id"],
    }


@pytest.mark.parametrize(
    "brief,outcome",
    [("Conformance Ideas reference.", "completed"), ("Conformance Ideas failure.", "failed")],
)
def test_ideas_publication_and_failed_proposals(
    history_api: Fixture, brief: str, outcome: str
) -> None:
    client, _, owner, cleanup = history_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    if not {"project-board-runs", "scenario-runs-ideas"} <= set(capabilities):
        pytest.skip("requires Ideas scenario runs")
    if "conformance" not in {item["id"] for item in client.get("/backends").json()["backends"]}:
        pytest.skip("requires deterministic Ideas fixture")
    agent = create_agent(client, "conformance")
    cleanup.callback(client.post, f"/agents/{agent['id']}/archive")
    path = card(client, owner, "Ideas outcome", description=brief, task_type="ideas")
    run = assert_json(
        client.post(
            v2_url(client, f"{path}/runs"),
            json={
                "launch_id": uuid4().hex,
                "task_type": "ideas",
                "agent_participants": [
                    {"agent_id": agent["id"], "display_name": name} for name in ("First", "Second")
                ],
            },
        ),
        201,
        "project_board_card_run_v2",
    )
    cleanup.callback(delete_session, client, run["session_id"])
    final = await_progress(
        client, f"/sessions/{run['session_id']}", lambda p: p["status"] == outcome
    )
    document_id = final.get("result_id")
    assert_scenario_history(client, path, run, outcome, document_id)
    documents = assert_json(client.get(f"{owner}/board/results"), 200, "project_board_result_page")
    assert [item["id"] for item in documents["items"]] == ([document_id] if document_id else [])
    assert bool(document_id) == (outcome == "completed")
