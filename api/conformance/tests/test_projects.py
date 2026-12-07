"""HTTP lifecycle checks for implementations advertising projects."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import httpx
import jsonschema
import pytest
from conftest import auth_headers

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
MERGE_PATCH = {"Content-Type": "application/merge-patch+json"}


def assert_json(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    jsonschema.validate(body, json.loads((SCHEMAS / f"{schema}.json").read_text()))
    return body


def assert_problem(response: httpx.Response, status: int, code: str) -> dict:
    assert response.headers["content-type"].split(";")[0] == "application/problem+json"
    body = assert_json(response, status, "problem")
    assert (body["status"], body["code"]) == (status, code)
    return body


@pytest.fixture
def project_api(base_url: str) -> Iterator[tuple[httpx.Client, str, str]]:
    yield from _project_api(base_url, "projects")


def _project_api(base_url: str, capability: str) -> Iterator[tuple[httpx.Client, str, str]]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if capability not in info["capabilities"]:
            pytest.skip(f"implementation does not advertise {capability}")
        workspace = info["active_workspace_id"]
        assert workspace
        yield client, workspace, f"/workspaces/{workspace}/projects"


def create_project(client: httpx.Client, collection: str, **payload: object) -> dict:
    response = client.post(collection, json=payload)
    project = assert_json(response, 201, "project")
    assert response.headers["location"].endswith(f"{collection}/{project['id']}")
    return project


def list_project_ids(client: httpx.Client, collection: str, workspace: str) -> set[str]:
    params: dict[str, str | int] = {"limit": 1}
    seen: set[str] = set()
    cursors: set[str] = set()
    last_id = ""
    while True:
        page = assert_json(client.get(collection, params=params), 200, "project_page")
        assert len(page["items"]) <= 1
        for project in page["items"]:
            assert project["workspace_id"] == workspace
            assert project["id"] > last_id
            last_id = project["id"]
            seen.add(last_id)
        cursor = page["next_cursor"]
        if cursor is None:
            return seen
        assert cursor not in cursors and page["items"]
        cursors.add(cursor)
        params["cursor"] = cursor


def test_project_lifecycle(project_api: tuple[httpx.Client, str, str]) -> None:
    client, workspace, collection = project_api
    name = f"Project {uuid4().hex}"
    before = create_project(client, collection, name=f"\t{name}\u00a0")
    path = f"{collection}/{before['id']}"
    other_path = None
    try:
        assert {key: before[key] for key in ("id", "workspace_id", "name", "directory")} == {
            "id": before["id"],
            "workspace_id": workspace,
            "name": name,
            "directory": None,
        }
        assert assert_json(client.get(path), 200, "project") == before
        other = create_project(client, collection, name=name.lower(), directory=None)
        other_path = f"{collection}/{other['id']}"
        assert {before["id"], other["id"]} <= list_project_ids(client, collection, workspace)

        renamed = {**before, "name": f"{name} renamed"}
        assert (
            assert_json(
                client.patch(path, json={"name": renamed["name"]}, headers=MERGE_PATCH),
                200,
                "project",
            )
            == renamed
        )
        assert assert_json(client.get(path), 200, "project") == renamed
        response = client.delete(path)
        assert response.status_code == 204 and not response.content
        for response in (
            client.get(path),
            client.patch(path, headers=MERGE_PATCH, json={}),
            client.delete(path),
        ):
            assert_problem(response, 404, "project_not_found")
        assert before["id"] not in list_project_ids(client, collection, workspace)
    finally:
        client.delete(path)
        if other_path is not None:
            client.delete(other_path)


def test_project_validation_and_conflicts(project_api: tuple[httpx.Client, str, str]) -> None:
    client, workspace, collection = project_api
    name = f"Project {uuid4().hex}"
    existing = create_project(client, collection, name=name)
    path = f"{collection}/{existing['id']}"
    other_path = None
    try:
        original = create_project(client, collection, name=f"{name} other")
        other_path = f"{collection}/{original['id']}"
        assert_problem(
            client.post(collection, json={"name": f"\t{name}\u00a0"}),
            409,
            "project_name_conflict",
        )
        assert_problem(
            client.patch(other_path, headers=MERGE_PATCH, json={"name": name}),
            409,
            "project_name_conflict",
        )
        for payload, field in (
            ({"name": None}, "name"),
            ({"name": " \t "}, "name"),
            ({"id": "chosen"}, "id"),
            ({"workspace_id": workspace}, "workspace_id"),
            ({"extra": True}, "extra"),
            ({"directory": f"missing-{uuid4().hex}"}, "directory"),
            ({"directory": f"/absolute-{uuid4().hex}"}, "directory"),
        ):
            error = assert_problem(
                client.patch(other_path, headers=MERGE_PATCH, json=payload),
                400,
                "validation_error",
            )
            assert field in error["errors"]
        assert assert_json(client.get(other_path), 200, "project") == original
        assert assert_json(client.get(path), 200, "project") == existing
        assert_problem(
            client.get(f"/workspaces/unknown-{uuid4().hex}/projects/{existing['id']}"),
            404,
            "workspace_not_found",
        )
        assert_problem(client.get(f"{collection}/unknown-{uuid4().hex}"), 404, "project_not_found")
    finally:
        client.delete(path)
        if other_path is not None:
            client.delete(other_path)


def test_project_directory_fixture(project_api: tuple[httpx.Client, str, str]) -> None:
    directory = os.environ.get("CONFORMANCE_PROJECT_DIRECTORY")
    if not directory:
        pytest.skip("set CONFORMANCE_PROJECT_DIRECTORY to run configured directory checks")
    client, _, collection = project_api
    before = create_project(
        client, collection, name=f"Directory {uuid4().hex}", directory=directory
    )
    path = f"{collection}/{before['id']}"
    try:
        assert before["directory"] == directory
        inaccessible = os.environ.get("CONFORMANCE_PROJECT_INACCESSIBLE_DIRECTORY")
        if inaccessible:
            error = assert_problem(
                client.patch(path, headers=MERGE_PATCH, json={"directory": inaccessible}),
                400,
                "validation_error",
            )
            assert "directory" in error["errors"]
            assert assert_json(client.get(path), 200, "project") == before
        response = client.patch(path, headers=MERGE_PATCH, json={"directory": None})
        assert assert_json(response, 200, "project") == {**before, "directory": None}
    finally:
        client.delete(path)


def test_project_routes_require_bearer_when_configured(
    project_api: tuple[httpx.Client, str, str], base_url: str
) -> None:
    if not auth_headers():
        pytest.skip("set CONFORMANCE_TOKEN to exercise bearer protection")
    _, _, collection = project_api
    detail = f"{collection}/unknown-{uuid4().hex}"
    with httpx.Client(base_url=base_url, timeout=10) as client:
        for method, path in (
            ("GET", collection),
            ("POST", collection),
            ("GET", detail),
            ("PATCH", detail),
            ("DELETE", detail),
        ):
            response = client.request(method, path)
            assert_problem(response, 401, "unauthorized")
            assert response.headers["www-authenticate"].lower().startswith("bearer")


def list_project_sessions(
    client: httpx.Client, project_id: str, agent_id: str | None = None
) -> list[dict]:
    params: dict[str, str | int] = {"limit": 1, "project_id": project_id}
    if agent_id is not None:
        params["agent_id"] = agent_id
    items: list[dict] = []
    cursors: set[str] = set()
    schema = json.loads((SCHEMAS / "session.json").read_text())
    while True:
        response = client.get("/sessions", params=params)
        assert response.status_code == 200, response.text
        page = response.json()
        assert set(page) == {"items", "next_cursor"}
        assert isinstance(page["items"], list) and len(page["items"]) <= 1
        for session in page["items"]:
            jsonschema.validate(session, schema)
            assert session["project_id"] == project_id
            items.append(session)
        cursor = page["next_cursor"]
        if cursor is None:
            timestamps = [datetime.fromisoformat(item["updated_at"]) for item in items]
            assert timestamps == sorted(timestamps, reverse=True)
            assert len({item["id"] for item in items}) == len(items)
            return items
        assert isinstance(cursor, str) and cursor not in cursors and page["items"]
        cursors.add(cursor)
        params["cursor"] = cursor


def test_project_session_membership_and_filters(project_api: tuple[httpx.Client, str, str]) -> None:
    client, _, collection = project_api
    info = assert_json(client.get("/info"), 200, "info")
    backend_response = client.get("/backends")
    assert backend_response.status_code == 200, backend_response.text
    backend_id = backend_response.json()["backends"][0]["id"]
    projects: list[dict] = []
    sessions: list[dict] = []
    agent_id = None

    def create_session(**payload: object) -> dict:
        response = client.post("/sessions", json=payload)
        session = assert_json(response, 201, "session")
        sessions.append(session)
        assert response.headers["location"].endswith(f"/sessions/{session['id']}")
        assert session["project_id"] == payload.get("project_id")
        return session

    try:
        for _ in range(2):
            projects.append(create_project(client, collection, name=f"Sessions {uuid4().hex}"))
        project, other = projects
        project_path = f"{collection}/{project['id']}"
        inline = {"backend_id": backend_id}
        projectless = create_session(**inline)
        attached = create_session(**inline, project_id=project["id"])
        create_session(**inline, project_id=other["id"])
        attached_again = create_session(**inline, project_id=project["id"])
        members = {attached["id"], attached_again["id"]}

        if "agents" in info["capabilities"]:
            agent = assert_json(
                client.post("/agents", json={"name": f"Project Agent {uuid4().hex}", **inline}),
                201,
                "agent",
            )
            agent_id = agent["id"]
            first = create_session(agent_id=agent_id, project_id=project["id"])
            create_session(agent_id=agent_id, project_id=None)
            create_session(agent_id=agent_id, project_id=other["id"])
            second = create_session(agent_id=agent_id, project_id=project["id"])
            by_agent = {first["id"], second["id"]}
            members.update(by_agent)
            assert {
                item["id"] for item in list_project_sessions(client, project["id"], agent_id)
            } == by_agent

        assert {item["id"] for item in list_project_sessions(client, project["id"])} == members
        unfiltered = client.get("/sessions")
        assert unfiltered.status_code == 200, unfiltered.text
        assert any(
            item["id"] == projectless["id"] and item["project_id"] is None
            for item in unfiltered.json()["items"]
        )
        path = f"/sessions/{attached['id']}"
        assert assert_json(client.get(path), 200, "session")["project_id"] == project["id"]
        patched = assert_json(
            client.patch(path, headers=MERGE_PATCH, json={"title": "Updated"}), 200, "session"
        )
        assert (patched["title"], patched["project_id"]) == ("Updated", project["id"])
        for invalid in (None, other["id"]):
            error = assert_problem(
                client.patch(
                    path, headers=MERGE_PATCH, json={"title": "Rejected", "project_id": invalid}
                ),
                400,
                "validation_error",
            )
            assert "project_id" in error["errors"]
        assert assert_json(client.get(path), 200, "session") == patched
        assert_problem(client.delete(project_path), 409, "project_in_use")
        for session_id in members:
            assert client.delete(f"/sessions/{session_id}").status_code == 204
        assert list_project_sessions(client, project["id"]) == []
        assert client.delete(project_path).status_code == 204
        assert_problem(
            client.get("/sessions", params={"project_id": project["id"]}), 404, "project_not_found"
        )
        assert_problem(
            client.post("/sessions", json={**inline, "project_id": project["id"]}),
            404,
            "project_not_found",
        )
    finally:
        for session in sessions:
            client.delete(f"/sessions/{session['id']}")
        for project in projects:
            client.delete(f"{collection}/{project['id']}")
        if agent_id is not None:
            client.post(f"/agents/{agent_id}/archive")


@pytest.fixture
def board_api(base_url: str) -> Iterator[tuple[httpx.Client, str, str]]:
    yield from _project_api(base_url, "project-kanban-board")


def set_board(client: httpx.Client, project: str, enabled: bool) -> None:
    response = client.patch(project, headers=MERGE_PATCH, json={"board_enabled": enabled})
    assert assert_json(response, 200, "project")["board_enabled"] is enabled


def test_project_board_lifecycle(board_api: tuple[httpx.Client, str, str]) -> None:
    client, _, collection = board_api
    project = create_project(client, collection, name=f"Board {uuid4().hex}")
    detail = f"{collection}/{project['id']}"
    board = f"{detail}/board"
    try:
        assert project["directory"] is None
        assert project["board_enabled"] is False
        assert assert_json(client.get(detail), 200, "project")["board_enabled"] is False
        assert_problem(client.get(board), 404, "project_board_unavailable")
        for invalid in (None, "true", 1):
            response = client.patch(detail, headers=MERGE_PATCH, json={"board_enabled": invalid})
            assert "board_enabled" in assert_problem(response, 400, "validation_error")["errors"]

        set_board(client, detail, True)
        initial = assert_json(client.get(board), 200, "project_board")
        backlog, doing, done = initial["columns"]
        assert initial["project_id"] == project["id"] and initial["cards"] == []
        assert [(col["role"], col["label"]) for col in initial["columns"]] == [
            ("backlog", "Backlog"),
            ("in_progress", "In progress"),
            ("done", "Done"),
        ]
        assert len({column["id"] for column in initial["columns"]}) == 3
        assert initial["transitions"] == [
            {
                "source_column_id": backlog["id"],
                "action": "take",
                "destination_column_id": doing["id"],
            },
            {
                "source_column_id": doing["id"],
                "action": "finish",
                "destination_column_id": done["id"],
            },
        ]

        cards = f"{board}/cards"
        body = {"creation_id": uuid4().hex, "title": "Write notes", "description": "Meeting"}
        for invalid in ({**body, "title": " "}, {**body, "extra": True}):
            assert_problem(client.post(cards, json=invalid), 400, "validation_error")
        response = client.post(cards, json=body)
        card = assert_json(response, 201, "project_board_card")
        card_path = f"{cards}/{card['id']}"
        assert response.headers["location"].endswith(card_path)
        assert (card["column_id"], card["taker"]) == (backlog["id"], None)
        assert assert_json(client.post(cards, json=body), 201, "project_board_card") == card
        assert_problem(
            client.post(cards, json={**body, "title": "Changed"}),
            409,
            "project_board_creation_conflict",
        )
        assert_problem(client.post(f"{card_path}/finish"), 409, "project_board_move_conflict")
        assert assert_json(client.get(card_path), 200, "project_board_card") == card
        taken = assert_json(client.post(f"{card_path}/take"), 200, "project_board_card")
        assert taken["id"] == card["id"] and taken["column_id"] == doing["id"]
        assert taken["taker"]["kind"] == "human" and taken["taker"]["id"]
        assert_problem(client.post(f"{card_path}/take"), 409, "project_board_move_conflict")

        column_path = f"{board}/columns/{doing['id']}"
        assert_problem(
            client.patch(column_path, headers=MERGE_PATCH, json={"label": " "}),
            400,
            "validation_error",
        )
        renamed = assert_json(
            client.patch(column_path, headers=MERGE_PATCH, json={"label": "Building"}),
            200,
            "project_board_column",
        )
        assert renamed == {**doing, "label": "Building"}
        current = assert_json(client.get(board), 200, "project_board")
        assert current["columns"] == [backlog, renamed, done]
        assert current["transitions"] == initial["transitions"]
        assert current["cards"] == [taken]

        set_board(client, detail, False)
        assert assert_json(client.get(detail), 200, "project")["board_enabled"] is False
        for response in (
            client.get(board),
            client.get(card_path),
            client.post(cards, json=body),
            client.post(f"{card_path}/take"),
            client.post(f"{card_path}/finish"),
            client.patch(column_path, headers=MERGE_PATCH, json={"label": "Others"}),
        ):
            assert_problem(response, 404, "project_board_unavailable")
        set_board(client, detail, True)
        assert assert_json(client.get(board), 200, "project_board") == current
        finished = assert_json(client.post(f"{card_path}/finish"), 200, "project_board_card")
        assert finished == {**taken, "column_id": done["id"]}
        assert assert_json(client.post(cards, json=body), 201, "project_board_card") == finished
        assert client.delete(detail).status_code == 204
        assert_problem(client.get(board), 404, "project_not_found")
    finally:
        client.delete(detail)


def test_project_board_access(
    board_api: tuple[httpx.Client, str, str],
    base_url: str,
) -> None:
    client, workspace, collection = board_api
    projects = []
    try:
        for _ in range(2):
            project = create_project(client, collection, name=f"Board {uuid4().hex}")
            detail = f"{collection}/{project['id']}"
            projects.append(detail)
            set_board(client, detail, True)
        first, other = (f"{detail}/board" for detail in projects)
        body = {"creation_id": uuid4().hex, "title": "Scoped"}
        card = assert_json(client.post(f"{first}/cards", json=body), 201, "project_board_card")
        foreign_card = f"{other}/cards/{card['id']}"
        for response in (
            client.get(foreign_card),
            client.post(f"{foreign_card}/take"),
            client.post(f"{foreign_card}/finish"),
        ):
            assert_problem(response, 404, "project_board_card_not_found")
        assert_problem(
            client.patch(
                f"{other}/columns/{card['column_id']}",
                json={"label": "Changed"},
                headers=MERGE_PATCH,
            ),
            404,
            "project_board_column_not_found",
        )
        assert_problem(
            client.get(first.replace(f"/{workspace}/", f"/unknown-{uuid4().hex}/", 1)),
            404,
            "workspace_not_found",
        )
        assert_problem(
            client.get(f"{collection}/unknown-{uuid4().hex}/board"), 404, "project_not_found"
        )
        assert (
            assert_json(client.get(f"{first}/cards/{card['id']}"), 200, "project_board_card")
            == card
        )

        if auth_headers():
            with httpx.Client(base_url=base_url, timeout=10) as anonymous:
                card_path = f"{first}/cards/{card['id']}"
                for method, path in (
                    ("PATCH", projects[0]),
                    ("GET", first),
                    ("GET", card_path),
                    ("PATCH", f"{first}/columns/{card['column_id']}"),
                    ("POST", f"{first}/cards"),
                    ("POST", f"{card_path}/take"),
                    ("POST", f"{card_path}/finish"),
                ):
                    assert_problem(anonymous.request(method, path), 401, "unauthorized")
    finally:
        for detail in projects:
            client.delete(detail)
