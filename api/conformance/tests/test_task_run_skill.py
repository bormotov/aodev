"""HTTP coverage for listProjectBoardRunSkills and createProjectBoardCardRunV2."""

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from conftest import v2_url
from test_agent_roles import create_role, patch
from test_agents import create_agent
from test_board_session_summaries import delete_session, history, wait_for_session
from test_projects import _project_api, assert_json, assert_problem, set_board
from test_session_panel import frames, next_event, open_events
from test_session_roles import archive_role, session_ids_for_agent
from test_skills import create_skill
from test_task_relations import add, relation
from test_task_result_history import finish, finish_input, read_card, results, start
from test_task_session_links import card, chat, project

Fixture = tuple[httpx.Client, str, str, str, ExitStack]


@pytest.fixture
def skill_board(base_url: str) -> Iterator[Fixture]:
    for client, workspace, collection in _project_api(base_url, "task-run-skill"):
        capabilities = client.get("/info").raise_for_status().json()["capabilities"]
        assert {"task-result-history", "project-board-runs", "skill-references"} <= set(
            capabilities
        )
        backends = client.get("/backends").raise_for_status().json()["backends"]
        backend = next((item for item in backends if item["id"] == "conformance"), backends[0])
        with ExitStack() as cleanup:
            _, owner = project(client, collection, cleanup)
            yield client, workspace, owner, backend["id"], cleanup


def managed(client: httpx.Client, cleanup: ExitStack, **changes: object) -> dict:
    skill = create_skill(client, **changes)
    cleanup.callback(client.delete, f"/skills/{skill['id']}")
    return skill


def agent(client: httpx.Client, backend: str, cleanup: ExitStack, **config: object) -> dict:
    created = create_agent(client, backend, **config)
    cleanup.callback(client.post, f"/agents/{created['id']}/archive")
    return created


def test_run_skill_choices_resolve_roles_and_exclusions(skill_board: Fixture) -> None:
    client, _, owner, backend, cleanup = skill_board
    capabilities = client.get("/info").json()["capabilities"]
    if "session-roles" not in capabilities:
        pytest.skip("requires session-roles")
    direct, inherited, granted, excluded, catalog_only = [
        managed(client, cleanup) for _ in range(5)
    ]
    role = create_role(
        client,
        overrides={"skills": {inherited["skill_ref"]: True, granted["skill_ref"]: False}},
    )
    selected = create_role(
        client, overrides={"skills": {item["skill_ref"]: True for item in (granted, excluded)}}
    )
    for item in (role, selected):
        cleanup.callback(client.post, f"/roles/{item['id']}/archive")
    member = agent(
        client,
        backend,
        cleanup,
        settings={
            "role_id": role["id"],
            "overrides": {"skills": {direct["skill_ref"]: True, excluded["skill_ref"]: False}},
        },
    )
    direct_member = agent(client, backend, cleanup, skill_refs=[direct["skill_ref"]])
    route = f"{owner}/board/run-skills"
    direct_choices = assert_json(
        client.get(route, params={"agent_id": direct_member["id"]}), 200, "project_board_run_skills"
    )
    assert {item["skill_ref"] for item in direct_choices["items"]} & {
        direct["skill_ref"],
        catalog_only["skill_ref"],
    } == {direct["skill_ref"]}
    selector = [("agent_id", member["id"])]
    params = [*selector, ("session_role_ids", selected["id"]), ("session_role_ids", role["id"])]
    before = session_ids_for_agent(client, member["id"])
    board = client.get(f"{owner}/board").raise_for_status().json()
    listed = assert_json(client.get(route, params=params), 200, "project_board_run_skills")
    test_refs = {item["skill_ref"] for item in (direct, inherited, granted, excluded)}
    assert {
        item["skill_ref"]: item for item in listed["items"] if item["skill_ref"] in test_refs
    } == {
        item["skill_ref"]: {
            "skill_ref": item["skill_ref"],
            "name": item["name"],
            "description": item["description"],
            "origin": "global",
        }
        for item in (direct, inherited, granted)
    }
    assert len(listed["items"]) == len({item["skill_ref"] for item in listed["items"]})
    baseline = assert_json(client.get(route, params=selector), 200, "project_board_run_skills")
    assert {item["skill_ref"] for item in baseline["items"]} & test_refs == {
        direct["skill_ref"],
        inherited["skill_ref"],
    }
    assert session_ids_for_agent(client, member["id"]) == before
    assert client.get(f"{owner}/board").json() == board
    assert_problem(
        client.get(route, params=[*selector, ("session_role_ids", "missing")]),
        404,
        "role_not_found",
    )
    archive_role(client, selected["id"])
    assert_problem(client.get(route, params=params), 409, "role_archived")


def test_run_skill_choices_enforce_board_access(skill_board: Fixture) -> None:
    client, workspace, owner, backend, cleanup = skill_board
    member = agent(client, backend, cleanup)
    selector = {"agent_id": member["id"]}
    route = f"{owner}/board/run-skills"
    assert assert_json(client.get(route, params=selector), 200, "project_board_run_skills") == {
        "items": []
    }
    for params in (
        {},
        {"agent_id": "bad id"},
        {"agent_id": ["a", "b"]},
        {**selector, "session_role_ids": "bad id"},
    ):
        assert_problem(client.get(route, params=params), 400, "validation_error")
    assert_problem(client.get(route, params={"agent_id": "unknown"}), 404, "agent_not_found")
    assert_problem(
        client.get(route.replace(f"/{workspace}/", "/unknown-workspace/"), params=selector),
        404,
        "workspace_not_found",
    )
    with httpx.Client(base_url=client.base_url) as anonymous:
        assert_problem(anonymous.get(route, params=selector), 401, "unauthorized")
    set_board(client, owner, False)
    assert_problem(client.get(route, params=selector), 404, "project_board_unavailable")


def test_rejected_run_skill_has_no_side_effects(skill_board: Fixture) -> None:
    client, _, owner, backend, cleanup = skill_board
    skill = managed(client, cleanup)
    member = agent(client, backend, cleanup)
    capabilities = client.get("/info").json()["capabilities"]
    stream_path = None
    if "session-panel" in capabilities:
        session_id = chat(client, cleanup, project_id=owner.rsplit("/", 1)[-1], backend_id=backend)
        stream_path = f"/sessions/{session_id}/events"
        with open_events(client, stream_path) as events:
            path = card(client, owner, "Unavailable selection", description="Do the work.")
            _, baseline, _ = next_event(events, "board.updated")
    else:
        path = card(client, owner, "Unavailable selection", description="Do the work.")
    assert_json(
        client.get(f"{owner}/board/run-skills", params={"agent_id": member["id"]}),
        200,
        "project_board_run_skills",
    )
    route = v2_url(client, f"{path}/runs")
    body = {"agent_id": member["id"], "launch_id": uuid4().hex, "task_type": "task"}
    before = read_card(client, path)
    sessions = session_ids_for_agent(client, member["id"])
    for value in (None, 7, "", "unqualified", "/not%2fcanonical"):
        assert_problem(
            client.post(route, json={**body, "skill_ref": value}), 400, "validation_error"
        )
    roster = [{"agent_id": member["id"], "display_name": name} for name in ("One", "Two")]
    for task_type in ("task", "ideas", "review", "debate"):
        group = {
            "launch_id": body["launch_id"],
            "task_type": task_type,
            "agent_participants": roster,
        }
        if task_type == "review":
            group["holder_index"] = 0
        assert_problem(
            client.post(route, json={**group, "skill_ref": skill["skill_ref"]}),
            400,
            "validation_error",
        )
    assert_problem(
        client.post(route, json={**body, "skill_name": "injected"}), 400, "validation_error"
    )
    selected = {**body, "skill_ref": skill["skill_ref"]}
    assert_problem(client.post(route, json=selected), 409, "board_run_skill_unavailable")
    assert_problem(
        client.post(f"{path}/runs", json=selected), 410, "board_workflow_version_retired"
    )
    assert read_card(client, path) == before
    assert history(client, path) == []
    assert results(client, path)["items"] == []
    assert session_ids_for_agent(client, member["id"]) == sessions
    if stream_path is not None:
        card(client, owner, "Event sentinel")
        with open_events(
            client, stream_path, last_event_id=baseline, timeout=httpx.Timeout(10, read=0.3)
        ) as replay:
            changes = (data for name, _, data in frames(replay) if name == "board.updated")
            assert next(changes)["project_id"] == owner.rsplit("/", 1)[-1]
            with pytest.raises(httpx.ReadTimeout):
                next(changes)


def test_run_skill_literal_replay_and_attribution(skill_board: Fixture) -> None:
    client, _, owner, backend, cleanup = skill_board
    skill = managed(client, cleanup, name=f'Check "quoted" {uuid4().hex}')
    ref = skill["skill_ref"]
    other = managed(client, cleanup)
    member = agent(client, backend, cleanup, skill_refs=[ref, other["skill_ref"]])
    brief = "  /compact\n@someone ${literal}\n\t "
    path = card(client, owner, "Literal selection", description=brief)
    route = v2_url(client, f"{path}/runs")
    plain = {"agent_id": member["id"], "launch_id": uuid4().hex, "task_type": "task"}
    selected = {**plain, "launch_id": uuid4().hex, "skill_ref": ref}

    def admit(body: dict) -> dict:
        return assert_json(client.post(route, json=body), 201, "project_board_card_run_v2")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, repeated = pool.map(admit, (selected, selected))
    assert first == repeated
    second = admit(plain)
    for receipt in (first, second):
        cleanup.callback(delete_session, client, receipt["session_id"])
        wait_for_session(client, receipt["session_id"], active_turn_id=None)
    assert len(history(client, path)) == 2
    assert "skill_ref" not in second and "skill_name" not in second
    pair = {"skill_ref": ref, "skill_name": skill["name"]}
    assert {key: first[key] for key in pair} == pair
    opening = (
        f"Use the Skill {json.dumps(skill['name'], ensure_ascii=False)} for this task.\n\n{brief}"
    )
    for receipt, text in ((first, opening), (second, brief)):
        messages = (
            client.get(f"/sessions/{receipt['session_id']}/messages").raise_for_status().json()
        )
        [message] = [item for item in messages["items"] if item["role"] == "user"]
        assert message["content"] == [{"type": "text", "text": text}]
    assert read_card(client, path)["description"] == brief

    response = patch(client, f"/agents/{member['id']}", skill_refs=[])
    assert_json(response, 200, "agent")
    assert admit(selected) == first
    for body in (
        {**plain, "launch_id": first["launch_id"]},
        {**selected, "skill_ref": other["skill_ref"]},
        {**plain, "skill_ref": ref},
    ):
        assert_problem(client.post(route, json=body), 409, "project_board_run_conflict")
    assert_problem(
        client.post(route, json={**selected, "launch_id": uuid4().hex}),
        409,
        "board_run_skill_unavailable",
    )
    unrelated = start(client, path)["worker"]["id"]
    for worker in (unrelated, second["worker_id"], first["worker_id"]):
        finish(client, path, finish_input(worker))
    delete_session(client, first["session_id"])
    [selected_result, plain_result, unrelated_result] = results(client, path)["items"]
    assert selected_result["launch_id"] == first["launch_id"]
    assert selected_result["session_available"] is False
    assert {key: selected_result[key] for key in pair} == pair
    assert all(pair.keys().isdisjoint(item) for item in (plain_result, unrelated_result))
    [selected_history] = [
        item for item in history(client, path) if item["launch_id"] == first["launch_id"]
    ]
    assert selected_history["available"] is False
    assert {key: selected_history[key] for key in pair} == pair


def test_attached_skill_keeps_existing_admission_checks(skill_board: Fixture) -> None:
    client, _, owner, backend, cleanup = skill_board
    skill = managed(client, cleanup)
    member = agent(client, backend, cleanup, skill_refs=[skill["skill_ref"]])
    payload = {
        "agent_id": member["id"],
        "task_type": "task",
        "launch_id": uuid4().hex,
        "skill_ref": skill["skill_ref"],
    }
    checked_cards = []
    blank = card(client, owner, "No brief", description=" \n\t")
    checked_cards.append((blank, 400, "validation_error"))
    if backend == "conformance" and "task-relations" in client.get("/info").json()["capabilities"]:
        session = {
            "id": chat(client, cleanup, project_id=owner.rsplit("/", 1)[-1], backend_id=backend)
        }
        board = f"{owner}/board"
        prerequisite = add(client, board, session, "Prerequisite", description="Prepare input.")
        dependent = add(
            client,
            board,
            session,
            "Blocked",
            description="Do the task.",
            relations=[relation("depends_on", prerequisite)],
        )
        checked_cards.append((f"{board}/cards/{dependent['id']}", 409, "board_dependency_blocked"))
    sessions = session_ids_for_agent(client, member["id"])
    for path, status, code in checked_cards:
        before = read_card(client, path)
        assert_problem(client.post(v2_url(client, f"{path}/runs"), json=payload), status, code)
        assert read_card(client, path) == before
        assert history(client, path) == []
    assert session_ids_for_agent(client, member["id"]) == sessions
