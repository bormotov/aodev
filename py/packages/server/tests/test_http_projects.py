"""HTTP routing, workspace directory validation and project conflicts."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest
from aodev_core.domain import Agent, AgentConfig, Done, Project, SkillContext, TextDelta
from aodev_store import InMemorySessionStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app, _settings
from test_http_skills import checked

MERGE = {"content-type": "application/merge-patch+json"}


def test_project_routes_are_gated_and_protected(tmp_path: Path) -> None:
    with TestClient(_build_app()) as client:
        assert "projects" not in client.get("/v1/info").json()["capabilities"]
        assert client.get("/v1/workspaces/unknown/projects").status_code == 404

    with TestClient(
        _build_app(workspace_root=tmp_path, settings=_settings(auth_enabled=True, token="secret"))
    ) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert "projects" in info["capabilities"]
        assert "project-skill-catalog" in info["capabilities"]
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        detail = f"{collection}/unknown"
        for method, path in (
            ("GET", collection),
            ("POST", collection),
            ("GET", detail),
            ("PATCH", detail),
            ("DELETE", detail),
        ):
            response = client.request(method, path)
            assert checked(response, 401, "problem")["code"] == "unauthorized"
            assert response.headers["www-authenticate"].lower().startswith("bearer")
        assert checked(
            client.get(collection, headers={"authorization": "Bearer secret"}), 200, "project_page"
        ) == {"items": [], "next_cursor": None}


def test_project_directory_writes_are_validated_and_atomic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    directory = workspace / "repo"
    directory.mkdir(parents=True)
    inaccessible = workspace / "inaccessible"
    inaccessible.mkdir()
    (workspace / "file").touch()
    (workspace / "escape").symlink_to(tmp_path, target_is_directory=True)
    (workspace / "alias").symlink_to(directory, target_is_directory=True)
    from aodev_server import projects

    check_access = projects.os.access
    with monkeypatch.context() as denied:
        denied.setattr(
            projects.os,
            "access",
            lambda candidate, mode: (
                candidate != inaccessible.resolve() and check_access(candidate, mode)
            ),
        )
        with TestClient(_build_app(workspace_root=workspace)) as client:
            info = client.get("/v1/info").json()
            collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
            response = client.post(collection, json={"name": "  Project  ", "directory": "alias"})
            before = checked(response, 201, "project")
            assert before["directory"] == "repo"
            assert before["name"] == "Project"
            detail = response.headers["location"]
            assert detail == f"{collection}/{before['id']}"

            for directory_value in (
                str(directory),
                "missing",
                "inaccessible",
                "file",
                "escape",
                "..",
                "\x00",
            ):
                response = client.patch(
                    detail, headers=MERGE, json={"directory": directory_value, "name": "Changed"}
                )
                problem = checked(response, 400, "problem")
                assert (problem["code"], problem["errors"]) == ("validation_error", ["directory"])
                assert str(tmp_path) not in response.text
            for payload, field in (
                ({"unknown": "invalid"}, "unknown"),
                ({"name": None}, "name"),
                ({"name": "\t\x1c"}, "name"),
                ({"workspace_id": "remote"}, "workspace_id"),
                ({"id": "id"}, "id"),
            ):
                error = checked(client.patch(detail, headers=MERGE, json=payload), 400, "problem")
                assert (error["code"], error["errors"]) == ("validation_error", [field])
            for content in ("{", "null", "[]"):
                assert (
                    checked(
                        client.post(
                            collection,
                            content=content,
                            headers={"content-type": "application/json"},
                        ),
                        400,
                        "problem",
                    )["code"]
                    == "validation_error"
                )
            assert checked(client.get(detail), 200, "project") == before
            directory.rmdir()
            assert checked(client.get(detail), 200, "project") == before
            cleared = checked(
                client.patch(detail, headers=MERGE, json={"directory": None}), 200, "project"
            )
            assert cleared == {**before, "directory": None}


def test_project_scope_name_and_session_conflicts(tmp_path: Path) -> None:
    store = InMemorySessionStore()

    async def seed() -> None:
        await store.create_project(Project("other", "remote", "Other"))
        await store.create_project(Project("busy", "local", "Busy", str(tmp_path)))
        await store.create(AgentConfig("agent", "Agent"), project_id="busy", workspace_id="local")

    asyncio.run(seed())
    with TestClient(
        _build_app(
            store=store, workspace_root=tmp_path, skill_context=SkillContext("local", str(tmp_path))
        )
    ) as client:
        collection = "/v1/workspaces/local/projects"
        assert (
            checked(client.get(f"{collection}/other"), 404, "problem")["code"]
            == "project_not_found"
        )
        assert (
            checked(client.get("/v1/workspaces/remote/projects"), 404, "problem")["code"]
            == "workspace_not_found"
        )
        assert (
            checked(client.post(collection, json={"name": " Busy "}), 409, "problem")["code"]
            == "project_name_conflict"
        )
        assert (
            checked(client.delete(f"{collection}/busy"), 409, "problem")["code"] == "project_in_use"
        )
        assert checked(client.get(f"{collection}/busy"), 200, "project")["directory"] == "."
        for params, field in (
            ({"limit": 0}, "limit"),
            ({"limit": "invalid"}, "limit"),
            ({"cursor": "?"}, "cursor"),
        ):
            response = client.get(collection, params=params)
            assert checked(response, 400, "problem")["errors"] == [field]
        page = checked(client.get(collection), 200, "project_page")
        assert [project["id"] for project in page["items"]] == ["busy"]


def test_session_project_selectors_do_not_silently_create_projectless_sessions() -> None:
    with TestClient(_build_app()) as client:
        legacy = checked(client.post("/v1/sessions", json={"backend_id": "stub"}), 201, "session")
        assert "project_id" not in legacy
        response = client.post("/v1/sessions", json={"backend_id": "stub", "project_id": "project"})
        assert checked(response, 400, "problem")["errors"] == ["project_id"]
        response = client.get("/v1/sessions", params={"project_id": "project"})
        assert checked(response, 400, "problem")["errors"] == ["project_id"]


@pytest.mark.parametrize("sqlite", [False, True])
def test_session_project_membership_and_rejected_creates(tmp_path: Path, sqlite: bool) -> None:
    store = (
        SqliteSessionStore(tmp_path / "db" / "sessions.db") if sqlite else InMemorySessionStore()
    )
    workspace = tmp_path / "workspace"
    (workspace / "repo").mkdir(parents=True)

    async def seed() -> str:
        await store.create_project(Project("local-project", "local", "Local"))
        await store.create_project(Project("remote-project", "remote", "Remote"))
        await store.create_agent(Agent("remote-agent", "Remote Agent", workspace_id="remote"))
        await store.create_agent(Agent("archived", "Archived", archived=True))
        return (await store.create(AgentConfig("custom", "Custom"))).id

    existing = asyncio.run(seed())
    with TestClient(
        _build_app(
            store=store,
            workspace_root=workspace,
            skill_context=SkillContext("local", str(workspace)),
        )
    ) as client:
        agents_before = client.get("/v1/agents").json()
        sessions_before = client.get("/v1/sessions").json()
        for mode in ({"backend_id": "stub"}, {"agent_id": "custom"}):
            for project_id in ("unknown", "remote-project"):
                response = client.post("/v1/sessions", json={**mode, "project_id": project_id})
                assert checked(response, 404, "problem")["code"] == "project_not_found"
            for project_id in ("", "bad id", 7):
                response = client.post("/v1/sessions", json={**mode, "project_id": project_id})
                assert checked(response, 400, "problem")["errors"] == ["project_id"]
        for agent_id, status, code in (
            ("unknown", 404, "agent_not_found"),
            ("remote-agent", 404, "agent_not_found"),
            ("archived", 409, "agent_archived"),
        ):
            response = client.post(
                "/v1/sessions", json={"agent_id": agent_id, "project_id": "local-project"}
            )
            assert checked(response, status, "problem")["code"] == code
        assert client.get("/v1/agents").json() == agents_before
        assert client.get("/v1/sessions").json() == sessions_before
        for project_id in ("unknown", "remote-project"):
            response = client.get("/v1/sessions", params={"project_id": project_id})
            assert checked(response, 404, "problem")["code"] == "project_not_found"
        for project_id in ("", "bad id"):
            response = client.get("/v1/sessions", params={"project_id": project_id})
            assert checked(response, 400, "problem")["errors"] == ["project_id"]
        assert checked(client.get(f"/v1/sessions/{existing}"), 200, "session")["project_id"] is None

        for payload in ({"backend_id": "stub"}, {"agent_id": "custom", "project_id": None}):
            assert (
                checked(client.post("/v1/sessions", json=payload), 201, "session")["project_id"]
                is None
            )
        created = [
            checked(
                client.post("/v1/sessions", json={**mode, "project_id": "local-project"}),
                201,
                "session",
            )
            for mode in ({"backend_id": "stub"}, {"agent_id": "custom"})
        ]
        project_path = "/v1/workspaces/local/projects/local-project"
        checked(
            client.patch(
                project_path, headers=MERGE, json={"name": "New name", "directory": "repo"}
            ),
            200,
            "project",
        )
        assert checked(client.delete(project_path), 409, "problem")["code"] == "project_in_use"
        listing = {item["id"]: item for item in client.get("/v1/sessions").json()["items"]}
        for session in created:
            path = f"/v1/sessions/{session['id']}"
            assert listing[session["id"]]["project_id"] == session["project_id"] == "local-project"
            assert checked(client.get(path), 200, "session")["project_id"] == "local-project"
            updated = checked(
                client.patch(path, json={"title": "Renamed"}, headers=MERGE), 200, "session"
            )
            assert updated["project_id"] == "local-project"
            assert updated["agent_id"] == session["agent_id"]


def test_board_switch_is_atomic_with_project_edits(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(_build_app(workspace_root=workspace, store=store)) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert "project-kanban-board" in info["capabilities"]
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        checked(client.post(collection, json={"name": "Existing"}), 201, "project")
        response = client.post(collection, json={"name": "Project"})
        project = checked(response, 201, "project")
        detail = response.headers["location"]
        assert project["board_enabled"] is False
        error = checked(
            client.patch(detail, json={"name": "Existing", "board_enabled": True}, headers=MERGE),
            409,
            "problem",
        )
        assert error["code"] == "project_name_conflict"
        assert checked(client.get(detail), 200, "project") == project
        updated = checked(
            client.patch(detail, json={"name": "Updated", "board_enabled": True}, headers=MERGE),
            200,
            "project",
        )
        assert updated == {**project, "name": "Updated", "board_enabled": True}
        assert updated in checked(client.get(collection), 200, "project_page")["items"]
        assert len(checked(client.get(f"{detail}/board"), 200, "project_board")["columns"]) == 3


def test_in_memory_projects_support_cards_without_runs(tmp_path: Path) -> None:
    with TestClient(_build_app(workspace_root=tmp_path)) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert "projects" in info["capabilities"]
        assert "project-kanban-board" in info["capabilities"]
        assert "project-board-runs" not in info["capabilities"]
        assert "project-board-session-summaries" not in info["capabilities"]
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        response = client.post(collection, json={"name": "Project"})
        assert not checked(response, 201, "project")["board_enabled"]
        detail = response.headers["location"]
        assert client.get(f"{detail}/board").status_code == 404
        updated = checked(
            client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project"
        )
        assert updated["board_enabled"]
        board = checked(client.get(f"{detail}/board"), 200, "project_board")
        assert len(board["columns"]) == 3


def test_board_reads_keep_runs_without_session_projection(tmp_path: Path) -> None:
    class LegacyBoardStore(SqliteSessionStore):
        get_board_session_states = None

    store = LegacyBoardStore(tmp_path / "sessions.db")
    with TestClient(_build_app(workspace_root=tmp_path, store=store)) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert "project-board-runs" in info["capabilities"]
        assert "project-board-session-summaries" not in info["capabilities"]
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        project = client.post(collection, json={"name": "Legacy board"})
        detail = project.headers["location"]
        checked(client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project")
        card = checked(
            client.post(
                f"{detail}/board/cards", json={"creation_id": "card", "title": "Legacy card"}
            ),
            201,
            "project_board_card",
        )
        card_path = f"{detail}/board/cards/{card['id']}"
        assert checked(client.get(card_path), 200, "project_board_card") == card
        assert checked(client.get(f"{detail}/board"), 200, "project_board")["cards"] == [card]
        assert checked(client.get(f"{card_path}/runs"), 200, "project_board_card_run_history") == {
            "items": []
        }


def test_board_session_metadata_obeys_session_access_after_move(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aodev_server.api import app

    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=tmp_path, store=store, backends={"stub": FakeBackend()})
    ) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        project = client.post(collection, json={"name": "Source"})
        detail = project.headers["location"]
        destination = checked(client.post(collection, json={"name": "Destination"}), 201, "project")
        checked(client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project")
        agent = checked(
            client.post("/v2/agents", json={"name": "Writer", "backend_id": "stub"}), 201, "agent"
        )
        card = checked(
            client.post(
                f"{detail}/board/cards",
                json={"creation_id": "card", "title": "Card", "description": "Work"},
            ),
            201,
            "project_board_card",
        )
        card_path = f"{detail}/board/cards/{card['id']}"
        run = checked(
            client.post(
                f"{card_path}/runs",
                json={"launch_id": "launch", "task_type": "task", "agent_id": agent["id"]},
            ),
            201,
            "project_board_card_run",
        )
        session_path = f"/v1/sessions/{run['session_id']}"
        deadline = time.monotonic() + 5
        while checked(client.get(session_path), 200, "session")["active_turn_id"] is not None:
            assert time.monotonic() < deadline
            time.sleep(0.02)

        async def may_read_session(actor, session):
            return session.project_id != destination["id"]

        monkeypatch.setattr(app, "_can_access_session", may_read_session)
        initial = checked(client.get(card_path), 200, "project_board_card")
        assert initial["session_count"] == 1
        (before,) = initial["recent_sessions"]
        assert before["available"] is True
        assert before["active_turn_id"] is None and before["waiting_for_user"] is False

        checked(
            client.patch(
                session_path,
                headers=MERGE,
                json={"project_id": destination["id"], "title": "Hidden session"},
            ),
            200,
            "session",
        )
        assert checked(client.get(session_path), 404, "problem")["code"] == "session_not_found"
        unavailable = {
            "session_id": run["session_id"],
            "created_at": before["created_at"],
            "available": False,
        }
        after = checked(client.get(card_path), 200, "project_board_card")
        assert after == {**initial, "recent_sessions": [unavailable]}
        assert checked(client.get(f"{detail}/board"), 200, "project_board")["cards"] == [after]
        history = checked(client.get(f"{card_path}/runs"), 200, "project_board_card_run_history")
        assert history["items"] == [{**unavailable, "launch_id": "launch", "task_type": "task"}]


def test_board_run_routes_are_capability_gated_and_start_regular_and_group_chats(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(
            workspace_root=workspace,
            store=store,
            backends={"stub": FakeBackend()},
        )
    ) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert {
            "project-kanban-board",
            "project-board-runs",
            "project-board-session-summaries",
            "multi-agent-chats",
        } <= set(info["capabilities"])
        assert "task-run-skill" not in info["capabilities"]
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        project = checked(client.post(collection, json={"name": "Runs"}), 201, "project")
        detail = f"{collection}/{project['id']}"
        checked(client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project")
        agent = checked(
            client.post("/v2/agents", json={"name": "Writer", "backend_id": "stub"}),
            201,
            "agent",
        )
        card = checked(
            client.post(
                f"{detail}/board/cards",
                json={
                    "creation_id": "card-create",
                    "title": "Build parser",
                    "description": "  Keep this as the first message.  ",
                    "task_type": "bug",
                },
            ),
            201,
            "project_board_card",
        )
        card_path = f"{detail}/board/cards/{card['id']}"
        assert card["task_type"] == "bug"
        changed = checked(
            client.patch(card_path, json={"task_type": "feature"}, headers=MERGE),
            200,
            "project_board_card",
        )
        assert changed["task_type"] == "feature"

        single_body = {
            "launch_id": "launch-single",
            "task_type": "feature",
            "agent_id": agent["id"],
        }
        single = checked(
            client.post(f"{card_path}/runs", json=single_body),
            201,
            "project_board_card_run",
        )
        assert (
            checked(
                client.post(f"{card_path}/runs", json=single_body), 201, "project_board_card_run"
            )
            == single
        )
        session = checked(client.get(f"/v1/sessions/{single['session_id']}"), 200, "session")
        assert (
            len([item for item in session["session_participants"] if item["kind"] == "agent"]) == 1
        )
        messages = client.get(f"/v1/sessions/{single['session_id']}/messages").json()["items"]
        assert messages[0]["content"] == [
            {"type": "text", "text": "  Keep this as the first message.  "}
        ]

        for invalid in (
            single_body | {"run_mode": "regular"},
            single_body | {"skill_ref": "/skill"},
            single_body | {"author": {"kind": "agent", "id": "spoofed"}},
            single_body | {"task_type": "unknown", "launch_id": "bad-type"},
            {
                "launch_id": "bad-count",
                "task_type": "feature",
                "agent_participants": [
                    {"agent_id": agent["id"], "display_name": f"Member {index}"}
                    for index in range(5)
                ],
            },
        ):
            assert (
                checked(client.post(f"{card_path}/runs", json=invalid), 400, "problem")["code"]
                == "validation_error"
            )

        group = checked(
            client.post(
                f"{card_path}/runs",
                json={
                    "launch_id": "launch-group",
                    "task_type": "feature",
                    "agent_participants": [
                        {"agent_id": agent["id"], "display_name": "First"},
                        {"agent_id": agent["id"], "display_name": "Second"},
                    ],
                },
            ),
            201,
            "project_board_card_run",
        )
        group_session = checked(client.get(f"/v1/sessions/{group['session_id']}"), 200, "session")
        assert (
            len([item for item in group_session["session_participants"] if item["kind"] == "agent"])
            == 2
        )
        history = checked(client.get(f"{card_path}/runs"), 200, "project_board_card_run_history")[
            "items"
        ]
        assert [item["session_id"] for item in history] == [
            group["session_id"],
            single["session_id"],
        ]

        for index, task_type in enumerate(("task", "bug", "feature", "improvement")):
            checked(
                client.patch(card_path, json={"task_type": task_type}, headers=MERGE),
                200,
                "project_board_card",
            )
            one = checked(
                client.post(
                    f"{card_path}/runs",
                    json={
                        "launch_id": f"all-types-one-{index}",
                        "task_type": task_type,
                        "agent_id": agent["id"],
                    },
                ),
                201,
                "project_board_card_run",
            )
            many = checked(
                client.post(
                    f"{card_path}/runs",
                    json={
                        "launch_id": f"all-types-many-{index}",
                        "task_type": task_type,
                        "agent_participants": [
                            {"agent_id": agent["id"], "display_name": f"Member{index}A"},
                            {"agent_id": agent["id"], "display_name": f"Member{index}B"},
                        ],
                    },
                ),
                201,
                "project_board_card_run",
            )
            assert one["session_id"] != many["session_id"]

        sibling = checked(client.post(collection, json={"name": "Sibling"}), 201, "project")
        sibling_path = f"{collection}/{sibling['id']}"
        checked(
            client.patch(sibling_path, json={"board_enabled": True}, headers=MERGE),
            200,
            "project",
        )
        foreign = f"{sibling_path}/board/cards/{card['id']}/runs"
        assert (
            checked(client.get(foreign), 404, "problem")["code"] == "project_board_card_not_found"
        )

        checked(client.patch(detail, json={"board_enabled": False}, headers=MERGE), 200, "project")
        assert (
            checked(client.get(f"{card_path}/runs"), 404, "problem")["code"]
            == "project_board_unavailable"
        )


@pytest.mark.parametrize(
    "outcome", ["completed", "degraded", "empty", "stopped", "deferred", "coauthors", "timeout"]
)
def test_ideas_phases_publish_and_release_session(
    tmp_path: Path, outcome: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aodev_server.runtime.ideas.IDEAS_RESPONSE_TIMEOUT_SECONDS", 0.2)

    class IdeasBackend(FakeBackend):
        def __init__(self):
            super().__init__()
            self.requests = []
            self.unblock = None

        async def stream(self, request):
            self.requests.append(request)
            if request.conversation_id is not None:
                yield TextDelta("ordinary answer")
                yield Done()
                return
            instruction = request.messages[0].text
            data = json.loads(request.messages[1].text)
            if "proposal strings" in instruction:
                if len(self.requests) == 1 and outcome in {"stopped", "deferred"}:
                    self.unblock = asyncio.Event()
                    await self.unblock.wait()
                if outcome == "timeout" and len(self.requests) == 2:
                    await asyncio.Event().wait()
                answer = ["@First: use a cache"] if len(self.requests) == 1 else ["add a queue"]
                if outcome == "empty" or (outcome == "degraded" and len(self.requests) == 2):
                    answer = []
                assert data == {"brief": "Improve the service"}
            elif "Group equivalent" in instruction:
                assert set(data) == {"proposals"}
                assert "First" not in json.dumps(data)
                answer = [[proposal["id"]] for proposal in data["proposals"]]
                if outcome == "degraded":
                    answer = [["unknown"]]
                if outcome == "coauthors":
                    answer = [[proposal["id"] for proposal in data["proposals"]]]
            else:
                assert len(data["options"]) == 1
                expected = (
                    "add a queue"
                    if len(self.requests) == 4 and outcome not in {"degraded", "timeout"}
                    else "use a cache"
                )
                assert data["options"][0]["variants"] == [expected]
                answer = [{"option_id": data["options"][0]["id"], "score": 4}]
            yield TextDelta(json.dumps(answer))
            yield Done()

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    backend = IdeasBackend()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    with TestClient(app) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert "scenario-runs-ideas" in info["capabilities"]
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        project = checked(client.post(collection, json={"name": "Ideas"}), 201, "project")
        detail = f"{collection}/{project['id']}"
        checked(client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project")
        agent = checked(
            client.post("/v2/agents", json={"name": "Writer", "backend_id": "stub"}), 201, "agent"
        )
        board = f"{detail}/board"
        card = checked(
            client.post(
                f"{board}/cards",
                json={
                    "creation_id": "ideas-card",
                    "title": "Improve",
                    "task_type": "ideas",
                    "description": "Improve the service",
                },
            ),
            201,
            "project_board_card",
        )
        run = checked(
            client.post(
                f"{board}/cards/{card['id']}/runs",
                json={
                    "launch_id": "ideas-launch",
                    "task_type": "ideas",
                    "agent_participants": [
                        {"agent_id": agent["id"], "display_name": "First"},
                        {"agent_id": agent["id"], "display_name": "Second"},
                    ],
                },
            ),
            201,
            "project_board_card_run",
        )
        session = f"/v1/sessions/{run['session_id']}"
        if outcome in {"stopped", "deferred"}:
            deadline = time.monotonic() + 3
            while backend.unblock is None and time.monotonic() < deadline:
                time.sleep(0.01)
            assert backend.unblock is not None
            busy = client.post(f"{session}/turns", json={"text": "Busy"})
            assert busy.status_code == 409 and busy.json()["code"] == "answers_pending"
            if outcome == "stopped":
                active = checked(client.get(session), 200, "session")["scenario"]
                stop_path = f"{session}/messages/{active['message_id']}/cancel"
                assert (
                    checked(client.post(stop_path), 200, "session")["scenario"]["status"]
                    == "cancelled"
                )
                assert (
                    checked(client.post(stop_path), 200, "session")["scenario"]["status"]
                    == "cancelled"
                )
            else:
                from aodev_core.authors import runtime_author

                assert client.portal is not None
                assert client.portal.call(
                    app.state.runner.deliver_system_input,
                    run["session_id"],
                    "deferred-input",
                    "Scheduled follow up",
                    runtime_author("test"),
                )
                assert len(client.get(f"{session}/messages").json()["items"]) == 1
                client.portal.call(backend.unblock.set)
        deadline = time.monotonic() + 3
        while True:
            scenario = checked(client.get(session), 200, "session")["scenario"]
            if scenario["status"] != "running" or time.monotonic() >= deadline:
                break
            time.sleep(0.01)
        if outcome in {"empty", "stopped"}:
            assert scenario["status"] == ("failed" if outcome == "empty" else "cancelled")
            assert not scenario.get("result_id")
            assert checked(client.get(f"{board}/results"), 200, "project_board_result_page") == {
                "items": []
            }
            assert client.post(f"{session}/turns", json={"text": "Follow up"}).status_code == 202
            return
        assert scenario["status"] == "completed", scenario
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
        )
        [summary] = checked(client.get(f"{board}/results"), 200, "project_board_result_page")[
            "items"
        ]
        assert summary == {key: result[key] for key in ("id", "card_id", "launch_id", "created_at")}
        assert "author" not in result and "summary" not in result
        assert "kind" not in result
        if outcome == "degraded":
            assert len(result["failures"]) == 2
            assert [item["rank"] for item in result["options"]] == [1]
            expected_calls = 4
        elif outcome == "timeout":
            assert len(result["failures"]) == 1
            assert [item["rank"] for item in result["options"]] == [1]
            expected_calls = 4
        elif outcome == "coauthors":
            assert [item["rank"] for item in result["options"]] == [None]
            assert len(result["options"][0]["authors"]) == 2
            assert result["unscored_option_ids"] == [result["options"][0]["id"]]
            expected_calls = 3
        else:
            assert not result["failures"]
            assert [item["rank"] for item in result["options"]] == [1, 1]
            expected_calls = 5
        assert len(backend.requests) >= expected_calls
        assert all(
            request.conversation_id is None and not request.tools
            for request in backend.requests[:expected_calls]
        )
        if outcome == "deferred":
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if "Scheduled follow up" in client.get(f"{session}/messages").text:
                    break
                time.sleep(0.01)
            else:
                pytest.fail("Deferred input did not reach the transcript")
            return
        messages = client.get(f"{session}/messages").json()["items"]
        assert len(messages) == 1
        assert "Improve the service" in json.dumps(messages)
        inputs = asyncio.run(store.get(run["session_id"])).turn_inputs
        assert len({turn_id for turn_id, _ in inputs}) == expected_calls
        assert {message_id for _, message_id in inputs} == {scenario["message_id"]}
        assert not any(app.state.runner.has_event_stream(turn_id) for turn_id, _ in inputs)
        response = client.post(f"{session}/turns", json={"text": "Follow up"})
        assert response.status_code == 202, response.text
        if outcome != "completed":
            return
        stopped = checked(
            client.post(f"{session}/messages/{scenario['message_id']}/cancel"), 200, "session"
        )
        assert stopped["scenario"] == scenario
        follow_up = checked(client.get(f"{session}/turns/{response.json()['id']}"), 200, "turn")
        assert follow_up["status"] in {"finished", "running"}
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if not checked(client.get(session), 200, "session").get("active_turn_id"):
                break
            time.sleep(0.01)
        assert client.delete(session).status_code == 204
        assert (
            checked(
                client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
            )
            == result
        )
        run_history = checked(
            client.get(f"{board}/cards/{card['id']}/runs"), 200, "project_board_card_run_history"
        )
        assert run_history["items"][0]["available"] is False
        assert run_history["items"][0]["result_id"] == result["id"]
        task = checked(
            client.post(
                f"{board}/cards",
                json={
                    "creation_id": "reuse-card",
                    "title": "Reuse",
                    "description": "Use previous ideas",
                },
            ),
            201,
            "project_board_card",
        )
        reused = checked(
            client.post(
                f"{board}/cards/{task['id']}/runs",
                json={
                    "launch_id": "reuse",
                    "task_type": "task",
                    "agent_id": agent["id"],
                    "input_result_id": result["id"],
                },
            ),
            201,
            "project_board_card_run",
        )
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if any(
                request.conversation_id == reused["session_id"]
                and "Attached project result" in request.messages[-1].text
                and result["id"] in request.messages[-1].text
                for request in backend.requests
            ):
                break
            time.sleep(0.01)
        else:
            pytest.fail("Stored result did not reach the ordinary run")
        assert result["id"] not in client.get(f"/v1/sessions/{reused['session_id']}/messages").text


def test_restarted_ideas_run_is_interrupted_without_redispatch(tmp_path: Path) -> None:
    from aodev_core.domain import SessionAgentMemberConfig
    from aodev_core.kanban import BoardRunLaunch, BoardTaskType

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": FakeBackend()})
    ) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        workspace_id = info["active_workspace_id"]
        collection = f"/v1/workspaces/{workspace_id}/projects"
        project = checked(client.post(collection, json={"name": "Interrupted"}), 201, "project")
        path = f"{collection}/{project['id']}"
        checked(client.patch(path, json={"board_enabled": True}, headers=MERGE), 200, "project")
        agent = checked(
            client.post("/v2/agents", json={"name": "Reviewer", "backend_id": "stub"}),
            201,
            "agent",
        )
        card = checked(
            client.post(
                f"{path}/board/cards",
                json={
                    "creation_id": "interrupted-card",
                    "title": "Ideas",
                    "task_type": "ideas",
                    "description": "Brainstorm",
                },
            ),
            201,
            "project_board_card",
        )
        assert client.portal is not None
        admission = client.portal.call(
            store.create_board_run,
            workspace_id,
            project["id"],
            card["id"],
            BoardRunLaunch(
                "interrupted-launch",
                BoardTaskType.IDEAS,
                "Brainstorm",
                tuple(SessionAgentMemberConfig(agent["id"], name) for name in ("First", "Second")),
            ),
        )
        session = f"/v1/sessions/{admission.session_id}"
        assert checked(client.get(session), 200, "session")["scenario"]["status"] == "running"
    backend = FakeBackend()
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        reopened = checked(client.get(session), 200, "session")
        assert reopened["scenario"]["status"] == "failed"
        assert not reopened["scenario"].get("result_id")
        assert not reopened.get("active_turn_id")
        assert not reopened.get("pending_turns")
        assert backend.calls == 0
        assert client.post(f"{session}/turns", json={"text": "Follow up"}).status_code == 202


def test_legacy_card_address_resolves_only_with_its_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aodev_server.skill_discovery import resolve_skill_context
    from aodev_store import sqlite as sqlite_store

    path = tmp_path / "legacy-board.db"
    workspace = resolve_skill_context(tmp_path).workspace_id
    assert workspace

    async def seed_legacy_cards() -> None:
        store = SqliteSessionStore(path)
        try:
            for owner in ("first", "second"):
                await store.create_project(Project(owner, workspace, owner))
                await store.set_board_enabled(workspace, owner, True)
                await store.create_board_card(workspace, owner, creation_id="create", title=owner)
            async with store._agent_transaction() as conn:
                await conn.execute("UPDATE project_board_cards SET id='shared-old-id'")
        finally:
            await store.aclose()

    with monkeypatch.context() as legacy:
        version = sqlite_store.BOARD_EDIT_SCHEMA_VERSION
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", version)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= version)
        )
        asyncio.run(seed_legacy_cards())

    store = SqliteSessionStore(path)
    app = _build_app(
        store=store,
        backends={"stub": FakeBackend()},
        workspace_root=tmp_path,
        settings=_settings(auth_enabled=True, token="secret"),
    )
    with TestClient(app, headers={"Authorization": "Bearer secret"}) as client:
        root = f"/v1/workspaces/{workspace}"
        first = f"{root}/projects/first/board/cards"
        second = f"{root}/projects/second/board/cards"
        first_card = checked(client.get(f"{first}/shared-old-id"), 200, "project_board_card")
        second_card = checked(client.get(f"{second}/shared-old-id"), 200, "project_board_card")
        assert (first_card["title"], second_card["title"]) == ("first", "second")
        assert len({first_card["id"], second_card["id"], "shared-old-id"}) == 3
        assert client.get(f"{root}/board-cards/shared-old-id").status_code == 404
        assert client.get(f"{second}/{first_card['id']}").status_code == 404
        assert checked(
            client.get(f"{root}/board-cards/{first_card['id']}"), 200, "board_card_owner"
        ) == {
            "card_id": first_card["id"],
            "project_id": "first",
        }

        session = checked(
            client.post("/v1/sessions", json={"backend_id": "stub", "project_id": "first"}),
            201,
            "session",
        )
        payload = {"session_id": session["id"], "request_id": "receipt"}
        received = checked(
            client.post(f"/v2{first[3:]}/shared-old-id/take-into-chat", json=payload),
            202,
            "take_into_chat_admission_v2",
        )
        assert (
            checked(
                client.post(f"/v2{first[3:]}/{first_card['id']}/take-into-chat", json=payload),
                202,
                "take_into_chat_admission_v2",
            )
            == received
        )
        [linked] = checked(
            client.get(f"{first}/shared-old-id/sessions"), 200, "linked_session_page"
        )["items"]
        assert linked["session_id"] == session["id"]
        assert [event["message_id"] for event in linked["events"]] == [received["user_message_id"]]
