"""HTTP work receipts, authorization and batched board projections."""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

from aodev_core.authors import local_human_author
from aodev_core.board_relations import RelationInput, RelationKind
from aodev_core.domain import Agent, ToolCall, ToolMessage
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.inference import Done, TextDelta, ToolCallChunk
from aodev_core.kanban import BoardSessionState, BoardTaskType
from aodev_server.kanban_tools import FINISH, INSPECT, TAKE
from aodev_store import InMemorySessionStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app, _settings
from test_http_skills import checked
from test_kanban_tools import MERGE, create_card, new_project

TOKEN = {"Authorization": "Bearer task-history-test"}


def v2(path: str) -> str:
    return "/v2/" + path.removeprefix("/v1/")


class ObservedBoardStore(SqliteSessionStore):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.projection_batches: list[set[str]] = []

    async def get_board_session_states(self, session_ids: set[str]) -> dict[str, BoardSessionState]:
        self.projection_batches.append(set(session_ids))
        return await super().get_board_session_states(session_ids)


def test_run_assignment_continues_through_inspect_take_and_later_finish(tmp_path: Path):
    class BoardBackend(FakeBackend):
        async def stream(self, request):
            system = next(item.text for item in request.messages if item.role == "system")
            last = request.messages[-1]
            if isinstance(last, ToolMessage) and last.tool_call_id == "finish-run":
                assert '"origin": "run"' not in system
                yield TextDelta("Recorded.")
                yield Done()
                return
            live_marker = "Current project task assignments (quoted data):\n"
            assignments, _ = json.JSONDecoder().raw_decode(system.split(live_marker, 1)[1])
            original = next(item for item in assignments if item["origin"] == "run")
            assert original["assigned_to_you"] and original["can_finish"]
            assert original["initiator"]["kind"] == "human"
            assert original["executors"][0]["agent_id"] == "worker-agent"
            assert "Do not take them again" in system
            if last.text == "Original task brief":
                assert original["admitted_for_input"]
            elif last.text == "Inspect my assignments":
                assert not original["admitted_for_input"] and len(assignments) == 2
                assert original["column"]["label"] == "Underway"
                assert "Admitted project task context" not in system
                yield ToolCallChunk(
                    ToolCall("inspect-run", INSPECT, {"card_id": original["card_id"]})
                )
            elif isinstance(last, ToolMessage) and last.tool_call_id == "inspect-run":
                [worker] = json.loads(last.text)["active_workers"]
                assert worker["id"] == original["worker_id"] and worker["assigned_to_you"]
                yield ToolCallChunk(ToolCall("reuse-run", TAKE, {"card_id": original["card_id"]}))
            elif isinstance(last, ToolMessage) and last.tool_call_id == "reuse-run":
                receipt = json.loads(last.text)
                assert receipt["reused"] and receipt["worker_id"] == original["worker_id"]
            elif last.text == "Record the original result":
                yield ToolCallChunk(
                    ToolCall(
                        "finish-run",
                        FINISH,
                        {
                            "card_id": original["card_id"],
                            "worker_id": original["worker_id"],
                            "summary": "Verified the original work.",
                        },
                    )
                )
            elif last.text == "Start a different task":
                yield ToolCallChunk(
                    ToolCall("new-assignment", TAKE, {"card_id": self.extra_card_id})
                )
            elif isinstance(last, ToolMessage) and last.tool_call_id == "new-assignment":
                fresh = json.loads(last.text)
                assert not fresh["reused"]
                assignment = next(
                    item for item in assignments if item["worker_id"] == fresh["worker_id"]
                )
                assert assignment["admitted_for_input"] and assignment["origin"] == "agent_take"
                marker = "Admitted project task context (quoted data):\n"
                [brief], _ = json.JSONDecoder().raw_decode(system.split(marker, 1)[1])
                assert (
                    brief["title"] == "Different task" and brief["worker_id"] == fresh["worker_id"]
                )
            elif last.text == "Fail this unrelated turn":
                raise BackendError(BackendErrorKind.BAD_RESPONSE, "Scripted unrelated failure")
            elif last.text == "Cancel this unrelated turn":
                await asyncio.sleep(30)
            else:
                assert last.text == "Second task brief"
            yield TextDelta("Acknowledged.")
            yield Done()

    backend = BoardBackend()
    store = SqliteSessionStore(tmp_path / "assigned-run.db")
    app = _build_app(
        store=store,
        backends={"stub": backend},
        workspace_root=tmp_path,
        settings=_settings(auth_enabled=True, token="task-history-test"),
    )
    with TestClient(app, headers=TOKEN) as client:
        owner = new_project(client, "Assignments")
        client.portal.call(store.create_agent, Agent("worker-agent", "Beam", backend_id="stub"))

        def make_card(key, title, description=None):
            created = checked(
                client.post(
                    f"{owner}/board/cards",
                    json={"creation_id": key, "title": title, "description": description},
                ),
                201,
                "project_board_card",
            )
            return f"{owner}/board/cards/{created['id']}"

        path = make_card("original", "Original task", "Original task brief")
        launch = checked(
            client.post(
                v2(path) + "/runs",
                json={"agent_id": "worker-agent", "launch_id": "original-run", "task_type": "task"},
            ),
            201,
            "project_board_card_run_v2",
        )
        session = f"/v1/sessions/{launch['session_id']}"

        def completed(turn_id):
            events = client.get(f"{session}/turns/{turn_id}/events").text
            assert "event: turn.finished" in events, events

        completed(launch["turn_id"])
        second_path = make_card("second", "Second task brief")
        response = client.post(
            v2(second_path) + "/take-into-chat",
            json={"session_id": launch["session_id"], "request_id": "second-task"},
        )
        assert response.status_code == 202, response.text
        assert "event: turn.finished" in client.get(response.headers["location"] + "/events").text

        def send(prompt):
            turn = checked(client.post(session + "/turns", json={"text": prompt}), 202, "turn")
            return turn["id"]

        original = checked(client.get(path), 200, "project_board_card")
        second = checked(client.get(second_path), 200, "project_board_card")
        renamed = client.patch(
            f"{owner}/board/columns/{original['column_id']}",
            headers=MERGE,
            json={"label": "Underway"},
        )
        assert renamed.status_code == 200, renamed.text
        failed = send("Fail this unrelated turn")
        assert "event: turn.failed" in client.get(f"{session}/turns/{failed}/events").text
        stopped = send("Cancel this unrelated turn")
        response = client.post(f"{session}/turns/{stopped}/cancel", json={})
        assert response.status_code == 200, response.text
        assert "event: turn.cancelled" in client.get(f"{session}/turns/{stopped}/events").text
        assert checked(client.get(path), 200, "project_board_card") == original
        assert checked(client.get(second_path), 200, "project_board_card") == second
        completed(send("Inspect my assignments"))
        assert checked(client.get(path), 200, "project_board_card") == original
        extra = make_card("extra", "Different task")
        backend.extra_card_id = extra.rsplit("/", 1)[-1]
        completed(send("Start a different task"))
        completed(send("Record the original result"))
        current = checked(client.get(path), 200, "project_board_card")
        [result] = checked(client.get(path + "/results"), 200, "project_board_card_result_page")[
            "items"
        ]
        assert not current["active_workers"] and current["result_count"] == 1
        assert result["worker"]["id"] == launch["worker_id"]
        assert result["launch_id"] == "original-run"
        assert result["author"] == {"kind": "agent", "id": "worker-agent"}
        assert original["linked_sessions"] == current["linked_sessions"]
        board = checked(client.get(owner + "/board"), 200, "project_board")
        assert current["column_id"] == next(
            col["id"] for col in board["columns"] if col["role"] == "done"
        )
        assert (
            len(checked(client.get(second_path), 200, "project_board_card")["active_workers"]) == 1
        )


def test_board_worker_links_are_batched_and_scoped(tmp_path: Path) -> None:
    store = ObservedBoardStore(tmp_path / "work.db")
    app = _build_app(
        store=store,
        workspace_root=tmp_path,
        backends={"stub": FakeBackend()},
        settings=_settings(auth_enabled=True, token="task-history-test"),
    )
    with TestClient(app, headers=TOKEN) as client:
        project = new_project(client, "History")
        foreign = new_project(client, "Other")
        collection = f"{project}/board/cards"
        cards = []
        for title in ("First", "Second"):
            created = checked(
                client.post(collection, json={"creation_id": title, "title": title}),
                201,
                "project_board_card",
            )
            cards.append(f"{collection}/{created['id']}")
        sessions = [
            checked(
                client.post(
                    "/v1/sessions",
                    json={"project_id": project.rsplit("/", 1)[-1], "backend_id": "stub"},
                ),
                201,
                "session",
            )
            for _ in cards
        ]
        for path, session in zip(cards, sessions, strict=True):
            response = client.post(
                v2(path) + "/take-into-chat",
                json={"session_id": session["id"], "request_id": "request"},
            )
            turn = checked(response, 202, "take_into_chat_admission_v2")
            assert (
                "event: turn.finished" in client.get(response.headers["location"] + "/events").text
            )
            assert turn["worker_id"]
        store.projection_batches.clear()
        board = checked(client.get(project + "/board"), 200, "project_board")
        assert len(store.projection_batches) <= 2
        assert set.union(*store.projection_batches) == {session["id"] for session in sessions}
        for card in board["cards"]:
            assert card["result_count"] == 0
            assert card["active_workers"][0]["session_available"] is True
        path = cards[0]
        session_id = sessions[0]["id"]
        assert (
            client.patch(
                f"/v1/sessions/{session_id}",
                json={"project_id": foreign.rsplit("/", 1)[-1]},
                headers=MERGE,
            ).status_code
            == 200
        )
        state = checked(client.get(path), 200, "project_board_card")
        [worker] = state["active_workers"]
        assert worker["session_id"] == session_id and worker["session_available"] is False
        accepted = checked(
            client.post(
                v2(path) + "/finish",
                json={"request_id": "finish", "worker_id": worker["id"], "summary": "Done."},
            ),
            200,
            "project_board_finish_receipt",
        )
        [result] = checked(client.get(path + "/results"), 200, "project_board_card_result_page")[
            "items"
        ]
        assert result["id"] == accepted["result"]["id"]
        assert (
            result["session_available"] is False and result["worker"]["session_available"] is False
        )
        foreign_card = f"{foreign}/board/cards/{state['id']}"
        assert client.get(foreign_card + "/results").status_code == 404
        assert client.post(foreign_card + "/finish").status_code == 404
        assert (
            client.patch(project, json={"board_enabled": False}, headers=MERGE).status_code == 200
        )
        assert client.get(path + "/results").json()["code"] == "project_board_unavailable"
        assert client.post(path + "/take").status_code == 404


def test_workflow_capability_requires_the_complete_authenticated_board(tmp_path: Path) -> None:
    settings = _settings(auth_enabled=True, token="task-history-test")
    store = InMemorySessionStore()
    with TestClient(_build_app(store=store, settings=settings), headers=TOKEN) as client:
        assert "task-result-history" not in client.get("/v1/info").json()["capabilities"]
    with TestClient(_build_app(workspace_root=tmp_path)) as client:
        project = new_project(client, "Legacy")
        path = f"{project}/board/cards/{create_card(client, project, 'Legacy')['id']}"
        assert "task-result-history" not in client.get("/v1/info").json()["capabilities"]
        assert client.post(v2(path) + "/take", json={"request_id": "request"}).status_code == 404
        assert client.get(path + "/results").status_code == 404
        taken = checked(client.post(path + "/take"), 200, "project_board_card")
        assert "active_workers" not in taken and "result_count" not in taken
        assert client.post(path + "/finish").status_code == 200
    with TestClient(
        _build_app(workspace_root=tmp_path, settings=settings), headers=TOKEN
    ) as client:
        project = new_project(client, "Supported")
        path = f"{project}/board/cards/{create_card(client, project, 'Protected')['id']}"
        info = client.get("/v1/info").json()
        assert {
            "projects",
            "project-kanban-board",
            "task-session-links",
            "task-result-history",
        } <= set(info["capabilities"])
        assert "project-board-runs" not in info["capabilities"]
        assert client.post(v2(path) + "/runs", json={}).status_code == 404
        for method, route in [
            ("GET", path + "/results"),
            ("POST", path + "/take"),
            ("POST", v2(path) + "/take"),
        ]:
            assert (
                client.request(method, route, headers={"Authorization": "Bearer wrong"}).status_code
                == 401
            )


def test_dependencies_gate_every_start_family_and_survive_reopen(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "dependencies.db")
    with TestClient(
        _build_app(
            store=store,
            workspace_root=tmp_path,
            backends={"stub": FakeBackend()},
            settings=_settings(auth_enabled=True, token="dependencies-token"),
        ),
        headers={"Authorization": "Bearer dependencies-token"},
    ) as client:
        info = client.get("/v1/info").json()
        caps = set(info["capabilities"])
        assert {"task-result-history", "task-relations"} <= caps
        workspace = info["active_workspace_id"]
        project = new_project(client, "Dependencies")
        project_id = project.rsplit("/", 1)[-1]
        prerequisites = [
            checked(
                client.post(
                    f"{project}/board/cards",
                    json={"creation_id": f"pre-{name}", "title": name},
                ),
                201,
                "project_board_card",
            )
            for name in ("Left", "Right")
        ]
        dependent = asyncio.run(
            store.create_board_card(
                workspace,
                project_id,
                creation_id="dependent",
                title="Dependent",
                description="Start a check.",
                relations=tuple(
                    RelationInput(RelationKind.DEPENDS_ON, item["id"], "Needs it.")
                    for item in prerequisites
                ),
            )
        )
        path = f"{project}/board/cards/{dependent.id}"
        expected = {item["id"] for item in prerequisites}

        def blocked(response, want: set[str] | None = None) -> None:
            error = checked(response, 409, "problem")
            assert error["code"] == "board_dependency_blocked"
            assert {item["id"] for item in error["blockers"]} == (
                expected if want is None else want
            )

        blocked(client.post(v2(path) + "/take", json={"request_id": uuid4().hex}))
        chat = checked(
            client.post("/v1/sessions", json={"project_id": project_id, "backend_id": "stub"}),
            201,
            "session",
        )
        blocked(
            client.post(
                v2(path) + "/take-into-chat",
                json={"request_id": uuid4().hex, "session_id": chat["id"]},
            )
        )
        agents = [
            checked(
                client.post("/v2/agents", json={"name": name, "backend_id": "stub"}),
                201,
                "agent",
            )
            for name in ("One", "Two")
        ]
        roster = [
            {"agent_id": item["id"], "display_name": name}
            for item, name in zip(agents, ("One", "Two"), strict=True)
        ]
        families = [("task", {"task_type": "task", "agent_id": agents[0]["id"]})]
        for task_type in ("ideas", "review", "debate"):
            if f"scenario-runs-{task_type}" in caps:
                families.append((task_type, {"task_type": task_type, "agent_participants": roster}))
        for task_type, body in families:
            run_card = asyncio.run(
                store.create_board_card(
                    workspace,
                    project_id,
                    creation_id=f"run-{task_type}",
                    title=f"Run {task_type}",
                    description="Start a check.",
                    task_type=BoardTaskType(task_type),
                    relations=tuple(
                        RelationInput(RelationKind.DEPENDS_ON, item["id"], "Needs it.")
                        for item in prerequisites
                    ),
                )
            )
            run_path = f"{project}/board/cards/{run_card.id}"
            if task_type == "review":
                body = {**body, "holder_index": 0}
            blocked(client.post(v2(run_path) + "/runs", json={"launch_id": uuid4().hex, **body}))

        # A prerequisite stalled In progress without a worker still blocks.
        asyncio.run(
            store.take_board_card(
                workspace, project_id, prerequisites[0]["id"], local_human_author()
            )
        )
        blocked(client.post(v2(path) + "/take", json={"request_id": uuid4().hex}))
        asyncio.run(store.finish_board_card(workspace, project_id, prerequisites[0]["id"]))
        asyncio.run(
            store.take_board_card(
                workspace, project_id, prerequisites[1]["id"], local_human_author()
            )
        )
        asyncio.run(store.finish_board_card(workspace, project_id, prerequisites[1]["id"]))

        board = client.get(f"{project}/board").json()
        done = next(column for column in board["columns"] if column["role"] == "done")
        renamed = client.patch(
            f"{project}/board/columns/{done['id']}",
            json={"label": "Closed"},
            headers=MERGE,
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["label"] == "Closed"
        started = checked(
            client.post(v2(path) + "/take", json={"request_id": "started"}),
            200,
            "project_board_take_receipt",
        )
        worker = started["worker"]["id"]
        checked(
            client.post(
                v2(f"{project}/board/cards/{prerequisites[0]['id']}") + "/take",
                json={"request_id": "reopen"},
            ),
            200,
            "project_board_take_receipt",
        )
        blocked(
            client.post(v2(path) + "/take", json={"request_id": "again"}),
            {prerequisites[0]["id"]},
        )
        finished = checked(
            client.post(
                v2(path) + "/finish",
                json={"request_id": "finish", "worker_id": worker, "summary": "Done."},
            ),
            200,
            "project_board_finish_receipt",
        )
        assert finished["card"]["column_id"] == done["id"]

        for action in ("take", "finish", "runs", "take-into-chat"):
            response = client.post(f"{path}/{action}", json={})
            assert response.status_code == 410
            assert response.json()["code"] == "board_workflow_version_retired"
