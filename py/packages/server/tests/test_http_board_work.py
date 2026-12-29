"""HTTP work receipts, authorization and batched board projections."""

from pathlib import Path

from aodev_core.kanban import BoardSessionState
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
