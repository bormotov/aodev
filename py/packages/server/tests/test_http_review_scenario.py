"""HTTP runtime tests for Review scenario runs."""

from __future__ import annotations

import asyncio
import inspect
import json
import time
from pathlib import Path
from typing import Any

import pytest
from aodev_core.domain import Done, TextDelta
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app
from test_http_skills import checked

MERGE = {"content-type": "application/merge-patch+json"}


class ReviewBackend(FakeBackend):
    """Scripted backend that handles Review phases and ordinary chat."""

    def __init__(self, script=None, block=None) -> None:
        super().__init__()
        self.requests: list[Any] = []
        self.calls: list[dict] = []
        self.script = script or (lambda phase, data, calls: [])
        self.block = block or (lambda phase, data, calls: False)
        self.unblock: asyncio.Event | None = None
        self.blocked = False

    async def stream(self, request):
        if request.conversation_id is not None:
            yield TextDelta("ordinary answer")
            yield Done()
            return
        instruction = request.messages[0].text
        data = json.loads(request.messages[1].text)
        if "draft holder" in instruction:
            phase = "revision"
        elif "author of the listed blockers" in instruction:
            phase = "decision"
        else:
            phase = "review"
        call = {"phase": phase, "instruction": instruction, "data": data}
        self.calls.append(call)
        self.requests.append(request)
        if self.block(phase, data, self.calls):
            self.unblock = asyncio.Event()
            self.blocked = True
            await self.unblock.wait()
            self.blocked = False
        answer = self.script(phase, data, self.calls)
        if inspect.isawaitable(answer):
            answer = await answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        yield TextDelta(text)
        yield Done()

    async def check(self, load: bool = False):
        from aodev_core.domain import BackendStatus

        return BackendStatus(ok=True, detail="ready")


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not met in time")


def setup_review(client: TestClient, description: str = "Launch draft.", **launch_extra):
    info = checked(client.get("/v1/info"), 200, "info")
    assert {"scenario-runs-ideas", "scenario-runs-review"} <= set(info["capabilities"])
    collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
    project = checked(client.post(collection, json={"name": "Review"}), 201, "project")
    detail = f"{collection}/{project['id']}"
    checked(client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project")
    agent = checked(
        client.post("/v2/agents", json={"name": "Reviewer", "backend_id": "stub"}),
        201,
        "agent",
    )
    board = f"{detail}/board"
    card = checked(
        client.post(
            f"{board}/cards",
            json={
                "creation_id": "review-card",
                "title": "Review",
                "task_type": "review",
                "description": description,
            },
        ),
        201,
        "project_board_card",
    )
    roster = [
        {"agent_id": agent["id"], "display_name": "Reviewer"},
        {"agent_id": agent["id"], "display_name": "Holder"},
    ]
    body = {
        "launch_id": "review-launch",
        "task_type": "review",
        "agent_participants": roster,
        "holder_index": 1,
        **launch_extra,
    }
    return board, card, body, agent, f"review{launch_extra.get('max_rounds', '')}"


def launch_review(client: TestClient, card: dict, board: str, body: dict) -> dict:
    return checked(
        client.post(f"{board}/cards/{card['id']}/runs", json=body), 201, "project_board_card_run"
    )


def wait_scenario(client: TestClient, session: str, predicate, timeout=5.0) -> dict:
    def current():
        scenario = checked(client.get(session), 200, "session")["scenario"]
        return scenario if predicate(scenario) else None

    return wait_until(current, timeout)


def completed_scenario(client: TestClient, session: str) -> dict:
    return wait_scenario(
        client,
        session,
        lambda s: s["status"] in {"completed", "failed", "cancelled"},
    )


def test_review_round_runs_role_specific_serial_phases(tmp_path: Path) -> None:
    def script(phase, data, calls):
        if phase == "review":
            if len([call for call in calls if call["phase"] == "review"]) == 1:
                return [
                    {"classification": "blocking", "text": "Missing owner."},
                    {"classification": "suggestion", "text": "Shorten title."},
                ]
            return [{"classification": "blocking", "text": "Still unclear."}]
        if phase == "revision":
            if data["round"] == 1:
                assert {thread["text"] for thread in data["new_comments"]} == {
                    "Missing owner.",
                    "Shorten title.",
                }
                return {
                    "draft": "Launch draft revised.",
                    "replies": [
                        {"comment_id": data["new_comments"][0]["id"], "text": "Owner added."},
                        {"comment_id": data["new_comments"][1]["id"], "text": "Kept title."},
                    ],
                }
            assert [thread["text"] for thread in data["new_comments"]] == ["Still unclear."]
            assert [thread["text"] for thread in data["carried_blockers"]] == ["Missing owner."]
            assert all(thread["replies"] for thread in data["carried_blockers"])
            replies = [
                {"comment_id": thread["id"], "text": "Answered again."}
                for thread in (*data["new_comments"], *data["carried_blockers"])
            ]
            return {"draft": "Launch draft final.", "replies": replies}
        assert phase == "decision"
        outcome = "keep" if data["round"] == 1 else "close"
        return [{"comment_id": thread["id"], "decision": outcome} for thread in data["blockers"]]

    backend = ReviewBackend(script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    with TestClient(app) as client:
        board, card, body, _, _ = setup_review(client, max_rounds=2)
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed", json.dumps(scenario)
        assert scenario["completed_steps"] == scenario["total_steps"]
        assert scenario["review"]["round"] == 2
        assert scenario["review"]["draft"] == "Launch draft final."
        assert len(scenario["review"]["threads"]) == 3
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
        )
        [summary] = checked(client.get(f"{board}/results"), 200, "project_board_result_page")[
            "items"
        ]
        assert summary == {
            key: result[key] for key in ("id", "card_id", "launch_id", "created_at", "kind")
        }
        assert "author" not in result and "summary" not in result
        [history] = checked(
            client.get(f"{board}/cards/{card['id']}/runs"), 200, "project_board_card_run_history"
        )["items"]
        assert history["result_id"] == scenario["result_id"] == result["id"]
        assert result["kind"] == "review"
        assert result["review"]["draft"] == "Launch draft final."
        assert result["review"]["open_disagreement_ids"] == []
        assert result["review"]["accepted_risk_ids"] == []
        assert result["options"] == result["unscored_option_ids"] == []
        assert [call["phase"] for call in backend.calls] == [
            "review",
            "revision",
            "decision",
            "review",
            "revision",
            "decision",
        ]
        assert "Reviewer" in backend.calls[0]["instruction"]
        assert "Holder" in backend.calls[1]["instruction"]
        assert "Reviewer" in backend.calls[2]["instruction"]
        # Each reviewer turn only sees its own prior threads.
        assert backend.calls[0]["data"]["own_threads"] == []
        assert len(backend.calls[3]["data"]["own_threads"]) == 2
        # Turns are serial with distinct IDs sharing the same input.
        stored = client.portal.call(store.get, run["session_id"])
        assert len({turn_id for turn_id, _ in stored.turn_inputs}) == 6
        assert {message_id for _, message_id in stored.turn_inputs} == {scenario["message_id"]}
        messages = client.get(f"{session}/messages").json()["items"]
        assert len(messages) == 1
        assert "Launch draft" in json.dumps(messages)
        info = client.get("/v1/info").json()
        collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
        destination = checked(
            client.post(collection, json={"name": "Moved review"}), 201, "project"
        )
        destination_path = f"{collection}/{destination['id']}"
        checked(
            client.patch(destination_path, json={"board_enabled": True}, headers=MERGE),
            200,
            "project",
        )
        destination_board = f"{destination_path}/board"
        moved = client.patch(session, json={"project_id": destination["id"]}, headers=MERGE)
        assert moved.status_code == 200 and moved.json()["project_id"] == destination["id"]
        reopened = checked(client.get(session), 200, "session")
        assert reopened["scenario"]["result_id"] == scenario["result_id"]
        source_result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
        )
        assert source_result["id"] == scenario["result_id"]
        destination_results = client.get(f"{destination_board}/results").json()["items"]
        assert scenario["result_id"] not in {item["id"] for item in destination_results}


def test_review_empty_review_publishes_unchanged_draft(tmp_path: Path) -> None:
    backend = ReviewBackend(lambda phase, data, calls: [])
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _, _ = setup_review(client, "Untouched draft.")
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed"
        assert scenario["review"]["draft"] == "Untouched draft."
        assert scenario["review"]["threads"] == []
        assert scenario["completed_steps"] == 1
        assert scenario["total_steps"] == 1
        assert [call["phase"] for call in backend.calls] == ["review"]


def test_review_malformed_comment_is_discarded_and_disclosed(tmp_path: Path) -> None:
    def script(phase, data, calls):
        if phase == "review":
            if "Bad" in calls[-1]["instruction"]:
                return [{"classification": "unknown", "text": "Bad"}]
            return [{"classification": "blocking", "text": "Valid risk."}]
        if phase == "revision":
            return {
                "draft": "Revised.",
                "replies": [{"comment_id": data["new_comments"][0]["id"], "text": "Fixed."}],
            }
        return [{"comment_id": data["blockers"][0]["id"], "decision": "close"}]

    backend = ReviewBackend(script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, agent, _ = setup_review(client, "Draft.", max_rounds=1)
        body["agent_participants"] = [
            {"agent_id": agent["id"], "display_name": "Bad"},
            {"agent_id": agent["id"], "display_name": "Good"},
            {"agent_id": agent["id"], "display_name": "Holder"},
        ]
        body["holder_index"] = 2
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed"
        assert len(scenario["review"]["failures"]) == 1
        assert "Bad" in scenario["review"]["failures"][0]
        assert [thread["text"] for thread in scenario["review"]["threads"]] == ["Valid risk."]
        assert scenario["completed_steps"] == scenario["total_steps"]
        assert [call["phase"] for call in backend.calls] == [
            "review",
            "review",
            "revision",
            "decision",
        ]


def test_review_all_malformed_fails_without_result(tmp_path: Path) -> None:
    backend = ReviewBackend(lambda phase, data, calls: "not-json")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _, _ = setup_review(client, "Draft.", max_rounds=1)
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "failed"
        assert not scenario.get("result_id")
        assert scenario["review"]["failures"]
        assert scenario["review"]["draft"] == "Draft."
        assert client.get(f"{board}/results").json()["items"] == []


def test_review_invalid_revision_fails_without_publishing(tmp_path: Path) -> None:
    def script(phase, data, calls):
        if phase == "review":
            return [{"classification": "blocking", "text": "Risk."}]
        if phase == "revision":
            return {"draft": "Changed.", "replies": []}
        raise AssertionError("decision must not run")

    backend = ReviewBackend(script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _, _ = setup_review(client, "Draft.", max_rounds=1)
        run = launch_review(client, card, board, body)
        scenario = completed_scenario(client, f"/v1/sessions/{run['session_id']}")
        assert scenario["status"] == "failed"
        assert scenario["review"]["draft"] == "Draft."
        assert scenario["review"]["failures"]
        assert client.get(f"{board}/results").json()["items"] == []


def test_review_round_limit_publishes_open_disagreement(tmp_path: Path) -> None:
    def script(phase, data, calls):
        if phase == "review":
            return [{"classification": "blocking", "text": "Open risk."}]
        if phase == "revision":
            return {
                "draft": "Draft revision.",
                "replies": [{"comment_id": data["new_comments"][0]["id"], "text": "Changed."}],
            }
        return [{"comment_id": data["blockers"][0]["id"], "decision": "keep"}]

    backend = ReviewBackend(script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _, _ = setup_review(client, "Draft.", max_rounds=1)
        run = launch_review(client, card, board, body)
        scenario = completed_scenario(client, f"/v1/sessions/{run['session_id']}")
        assert scenario["status"] == "completed"
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
        )
        assert len(result["review"]["open_disagreement_ids"]) == 1
        assert result["review"]["accepted_risk_ids"] == []
        assert result["review"]["threads"][0]["replies"]
        open_id = result["review"]["open_disagreement_ids"][0]
        late = checked(
            client.post(
                f"{board}/cards/{card['id']}/runs/{body['launch_id']}/comments/{open_id}/close"
            ),
            409,
            "problem",
        )
        assert late["code"] == "project_board_review_comment_conflict"


def review_script(phase, data, calls):
    if phase == "review":
        return [
            {"classification": "blocking", "text": "Open risk."},
            {"classification": "blocking", "text": "Second risk."},
            {"classification": "suggestion", "text": "Polish wording."},
        ]
    if phase == "revision":
        return {
            "draft": "Revised draft.",
            "replies": [
                {"comment_id": thread["id"], "text": f"Answered {thread['id']}."}
                for thread in (*data["new_comments"], *data["carried_blockers"])
            ],
        }
    return [{"comment_id": thread["id"], "decision": "close"} for thread in data["blockers"]]


@pytest.mark.parametrize("stopped_phase", ["review", "revision", "decision"])
def test_review_stop_cancels_each_phase_and_rejects_late_reply(
    tmp_path: Path, stopped_phase: str
) -> None:
    backend = ReviewBackend(review_script, block=lambda phase, data, calls: phase == stopped_phase)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _, _ = setup_review(client, max_rounds=1)
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        wait_until(lambda: backend.blocked, timeout=5)
        progress = checked(client.get(session), 200, "session")["scenario"]
        assert progress["status"] == "running"
        assert progress["phase"] == stopped_phase
        busy = client.post(f"{session}/turns", json={"text": "Busy"})
        assert busy.status_code == 409 and busy.json()["code"] == "answers_pending"
        stop = f"{session}/messages/{progress['message_id']}/cancel"
        for _ in range(2):
            stopped = checked(client.post(stop), 200, "session")["scenario"]
            assert stopped["status"] == "cancelled"
            assert not stopped.get("result_id")
        client.portal.call(backend.unblock.set)
        time.sleep(0.1)
        after = checked(client.get(session), 200, "session")["scenario"]
        assert after["status"] == "cancelled"
        assert not after.get("result_id")
        assert client.get(f"{board}/results").json()["items"] == []
        [entry] = checked(
            client.get(f"{board}/cards/{card['id']}/runs"),
            200,
            "project_board_card_run_history",
        )["items"]
        assert entry["scenario_status"] == "cancelled" and "result_id" not in entry
        response = client.post(f"{session}/turns", json={"text": "Follow up"})
        assert response.status_code == 202
        follow_up = checked(client.get(f"{session}/turns/{response.json()['id']}"), 200, "turn")
        assert follow_up["status"] in {"finished", "running"}


def test_review_defers_system_input_until_completion_and_releases_session(tmp_path: Path) -> None:
    backend = ReviewBackend(review_script, block=lambda phase, data, calls: phase == "revision")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    with TestClient(app) as client:
        board, card, body, _, _ = setup_review(client, max_rounds=1)
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        wait_until(lambda: backend.blocked, timeout=5)
        active_workspace = checked(client.get("/v1/info"), 200, "info")["active_workspace_id"]
        destination = checked(
            client.post(
                f"/v1/workspaces/{active_workspace}/projects",
                json={"name": "Busy review destination"},
            ),
            201,
            "project",
        )
        before_move = checked(client.get(session), 200, "session")
        rejected_move = client.patch(session, json={"project_id": destination["id"]}, headers=MERGE)
        assert rejected_move.status_code == 409
        assert rejected_move.json()["code"] == "session_busy"
        assert (
            checked(client.get(session), 200, "session")["project_id"] == before_move["project_id"]
        )
        from aodev_core.authors import runtime_author

        assert client.portal is not None
        assert client.portal.call(
            app.state.runner.deliver_system_input,
            run["session_id"],
            "deferred-review-input",
            "Scheduled follow up",
            runtime_author("test"),
        )
        assert len(client.get(f"{session}/messages").json()["items"]) == 1
        client.portal.call(backend.unblock.set)
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed", json.dumps(scenario)
        wait_until(
            lambda: (
                "Scheduled follow up" in client.get(f"{session}/messages").text
                and not checked(client.get(session), 200, "session").get("active_turn_id")
            ),
            timeout=5,
        )
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
        )
        assert result["review"]["accepted_risk_ids"] == []
        assert result["review"]["open_disagreement_ids"] == []
        # Ordinary follow-up remains available after completion.
        response = client.post(f"{session}/turns", json={"text": "Ordinary follow-up"})
        assert response.status_code == 202
        wait_until(
            lambda: "Ordinary follow-up" in client.get(f"{session}/messages").text, timeout=5
        )


def test_restarted_review_run_is_interrupted_without_redispatch(tmp_path: Path) -> None:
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
                    "creation_id": "interrupted-review",
                    "title": "Review",
                    "task_type": "review",
                    "description": "Draft to review.",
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
                "interrupted-review-launch",
                BoardTaskType.REVIEW,
                "Draft to review.",
                tuple(
                    SessionAgentMemberConfig(agent["id"], name) for name in ("Reviewer", "Holder")
                ),
                holder_index=1,
            ),
        )
        session = f"/v1/sessions/{admission.session_id}"
        initial = checked(client.get(session), 200, "session")["scenario"]
        assert initial["status"] == "running"
        assert initial["review"]["holder"]["name"] == "Holder"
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


def test_review_human_closure_progress_events_and_conflicts(tmp_path: Path) -> None:
    backend = ReviewBackend(review_script, block=lambda phase, data, calls: phase == "revision")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _, _ = setup_review(client, max_rounds=1)
        run = launch_review(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        wait_until(lambda: backend.blocked, timeout=5)
        progress = checked(client.get(session), 200, "session")["scenario"]
        assert progress["phase"] == "revision"
        review = progress["review"]
        assert review["round"] == 1 and review["max_rounds"] == 1
        assert review["draft"] == "Launch draft."
        assert review["holder"]["name"] == "Holder"
        assert review["failures"] == []
        blocker, second, suggestion = review["threads"]
        assert blocker["classification"] == "blocking"
        assert suggestion["classification"] == "suggestion"
        base = f"{board}/cards/{card['id']}/runs/{body['launch_id']}/comments"

        def event_count() -> int:
            import sqlite3

            with sqlite3.connect(tmp_path / "sessions.db") as conn:
                return conn.execute("SELECT COUNT(*) FROM project_board_events").fetchone()[0]

        before = event_count()
        closed = checked(client.post(f"{base}/{blocker['id']}/close"), 200, "review_thread")
        assert closed["decision"]["outcome"] == "accepted_risk"
        assert closed["decision"]["actor_id"]
        assert closed["decision"]["actor_name"]
        assert closed["decision"]["round"] == 1
        assert event_count() == before + 1
        replay = checked(client.post(f"{base}/{blocker['id']}/close"), 200, "review_thread")
        assert replay == closed
        assert event_count() == before + 1

        conflict = checked(client.post(f"{base}/{suggestion['id']}/close"), 409, "problem")
        assert conflict["code"] == "project_board_review_comment_conflict"
        missing = checked(client.post(f"{base}/missing/close"), 404, "problem")
        assert missing["code"] == "project_board_review_comment_not_found"

        project_id = board.split("/")[-2]
        collection = board.rsplit("/", 2)[0]
        foreign = checked(client.post(collection, json={"name": "Foreign"}), 201, "project")
        foreign_detail = f"{collection}/{foreign['id']}"
        checked(
            client.patch(foreign_detail, json={"board_enabled": True}, headers=MERGE),
            200,
            "project",
        )
        foreign_card = checked(
            client.post(
                f"{foreign_detail}/board/cards",
                json={"creation_id": "foreign-card", "title": "Foreign"},
            ),
            201,
            "project_board_card",
        )
        foreign_close = (
            f"{foreign_detail}/board/cards/{foreign_card['id']}/runs/{body['launch_id']}"
            f"/comments/{blocker['id']}/close"
        )
        assert (
            checked(client.post(foreign_close), 404, "problem")["code"]
            == "project_board_review_comment_not_found"
        )

        disabled = checked(client.post(collection, json={"name": "Disabled"}), 201, "project")
        disabled_detail = f"{collection}/{disabled['id']}"
        disabled_project = checked(client.get(disabled_detail), 200, "project")
        assert disabled_project["board_enabled"] is False
        disabled_close = (
            f"{disabled_detail}/board/cards/{foreign_card['id']}/runs/{body['launch_id']}"
            f"/comments/{blocker['id']}/close"
        )
        assert (
            checked(client.post(disabled_close), 404, "problem")["code"]
            == "project_board_unavailable"
        )
        checked(client.post(f"{base}/{second['id']}/close"), 200, "review_thread")
        client.portal.call(backend.unblock.set)
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed", json.dumps(scenario)
        assert [call["phase"] for call in backend.calls] == ["review", "revision"]
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"), 200, "project_board_result"
        )
        assert result["review"]["accepted_risk_ids"] == [blocker["id"], second["id"]]
        assert result["review"]["open_disagreement_ids"] == []
        assert result["review"]["draft"] == "Revised draft."
        assert all(thread["replies"] for thread in result["review"]["threads"])
        late_replay = checked(client.post(f"{base}/{second['id']}/close"), 200, "review_thread")
        assert late_replay["decision"]["outcome"] == "accepted_risk"
        assert client.get(session).json()["scenario"]["status"] == "completed"
        assert project_id != foreign["id"]


def test_review_requires_scenario_capabilities(tmp_path: Path) -> None:
    with TestClient(_build_app()) as client:
        info = client.get("/v1/info").json()
        assert "scenario-runs-ideas" not in info["capabilities"]
        assert "scenario-runs-review" not in info["capabilities"]
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": FakeBackend()})
    ) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert {"scenario-runs-ideas", "scenario-runs-review"} <= set(info["capabilities"])
