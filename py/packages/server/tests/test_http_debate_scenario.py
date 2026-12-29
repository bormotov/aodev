"""HTTP runtime tests for Debate scenario runs."""

from __future__ import annotations

import asyncio
import inspect
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from aodev_core.authors import runtime_author
from aodev_core.domain import BackendStatus, Done, TextDelta
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app
from test_http_skills import checked

MERGE = {"content-type": "application/merge-patch+json"}


class DebateBackend(FakeBackend):
    """Scripted backend that handles Debate phases and ordinary chat."""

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
        data = json.loads(request.messages[1].text)
        if data.get("phase") not in {"seed", "critique", "reply", "verdict", "new_ideas"}:
            yield TextDelta("ordinary answer")
            yield Done()
            return
        phase = data["phase"]
        call = {
            "phase": phase,
            "round": data["round"],
            "member": data["member"]["name"],
            "data": data,
            "instruction": request.messages[0].text,
        }
        self.calls.append(call)
        self.requests.append(request)
        if self.block(phase, data, self.calls):
            self.unblock = asyncio.Event()
            self.blocked = True
            try:
                await self.unblock.wait()
            finally:
                self.blocked = False
        answer = self.script(phase, data, self.calls)
        if inspect.isawaitable(answer):
            answer = await answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        yield TextDelta(text)
        yield Done()

    async def check(self, load: bool = False):
        return BackendStatus(ok=True, detail="ready")


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not met in time")


def setup_debate(
    client: TestClient,
    description: str = "Debate brief.",
    *,
    max_rounds: int | None = None,
    roster_names: tuple[str, ...] = ("One", "Two"),
):
    info = checked(client.get("/v1/info"), 200, "info")
    assert {"scenario-runs-ideas", "scenario-runs-review", "scenario-runs-debate"} <= set(
        info["capabilities"]
    )
    collection = f"/v1/workspaces/{info['active_workspace_id']}/projects"
    project = checked(client.post(collection, json={"name": "Debate"}), 201, "project")
    detail = f"{collection}/{project['id']}"
    checked(client.patch(detail, json={"board_enabled": True}, headers=MERGE), 200, "project")
    agent = checked(
        client.post("/v2/agents", json={"name": "Debater", "backend_id": "stub"}),
        201,
        "agent",
    )
    board = f"{detail}/board"
    card = checked(
        client.post(
            f"{board}/cards",
            json={
                "creation_id": "debate-card",
                "title": "Debate",
                "task_type": "debate",
                "description": description,
            },
        ),
        201,
        "project_board_card",
    )
    roster = [{"agent_id": agent["id"], "display_name": name} for name in roster_names]
    body: dict[str, Any] = {
        "launch_id": "debate-launch",
        "task_type": "debate",
        "agent_participants": roster,
    }
    if max_rounds is not None:
        body["max_rounds"] = max_rounds
    return board, card, body, agent


def launch_debate(client: TestClient, card: dict, board: str, body: dict) -> dict:
    return checked(
        client.post(f"{board}/cards/{card['id']}/runs", json=body), 201, "project_board_card_run"
    )


def wait_scenario(client: TestClient, session: str, predicate, timeout=5.0) -> dict:
    def current():
        scenario = checked(client.get(session), 200, "session")["scenario"]
        return scenario if predicate(scenario) else None

    return wait_until(current, timeout)


def completed_scenario(client: TestClient, session: str, timeout=5.0) -> dict:
    return wait_scenario(
        client,
        session,
        lambda s: s["status"] in {"completed", "failed", "cancelled"},
        timeout,
    )


def event_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM project_board_events").fetchone()[0]


def debatable_script(phase: str, data: dict, calls: list[dict]):
    """Script that exercises every phase in both members' roster order."""
    member = data["member"]["name"]
    round_number = data["round"]
    if phase == "seed":
        return [f"{member} idea"]
    if phase == "critique":
        if round_number == 1:
            target = next(idea for idea in data["ideas"] if idea["author"]["name"] != member)
            return {
                "objections": [
                    {
                        "idea_id": target["id"],
                        "argument": f"{member} argument round one",
                        "criterion": f"{member} criterion round one",
                    }
                ],
                "answers": [],
            }
        question = data["questions"][0]
        return {
            "objections": [],
            "answers": [
                {
                    "question_id": question["id"],
                    "text": f"{member} costs {data['constraints'][-1]}",
                }
            ],
        }
    if phase == "reply":
        return {
            "replies": [
                {
                    "objection_id": objection_id,
                    "reason": f"{member} reply round {round_number}",
                    "argument": f"{member} reply argument round {round_number}",
                }
                for objection_id in data["assigned_objection_ids"]
            ],
            "revisions": [],
            "withdrawals": [],
        }
    if phase == "verdict":
        return [
            {
                "objection_id": objection_id,
                "outcome": "disputed",
                "reason": f"{member} verdict round {round_number}",
                "argument": f"{member} verdict argument round {round_number}",
            }
            for objection_id in data["assigned_objection_ids"]
        ]
    if phase == "new_ideas":
        return []
    return []


def test_debate_phases_are_ordered_isolated_and_share_one_input(tmp_path: Path) -> None:
    backend = DebateBackend(debatable_script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _ = setup_debate(client, max_rounds=2)
        run = launch_debate(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        waiting = wait_scenario(client, session, lambda s: s["phase"] == "waiting")
        assert waiting["debate"]["round"] == 1
        assert [call["phase"] for call in backend.calls] == [
            "seed",
            "seed",
            "critique",
            "critique",
            "reply",
            "reply",
            "verdict",
            "verdict",
            "new_ideas",
            "new_ideas",
        ]
        assert [call["member"] for call in backend.calls] == ["One", "Two"] * 5
        # Independent seed contexts do not contain peer output.
        assert "ideas" not in backend.calls[0]["data"]
        assert "ideas" not in backend.calls[1]["data"]
        # Both critiques saw the same starting snapshot without new peer objections.
        assert backend.calls[2]["data"]["objections"] == []
        assert backend.calls[3]["data"]["objections"] == []
        assert backend.calls[0]["data"]["brief"] == "Debate brief."

        request = {
            "round": 1,
            "closures": [],
            "constraints": ["Use existing equipment"],
            "questions": ["How much will it cost?"],
        }
        advanced = checked(
            client.post(
                f"{board}/cards/{card['id']}/runs/{body['launch_id']}/debate/continue",
                json=request,
            ),
            200,
            "scenario_progress",
        )
        assert advanced["debate"]["round"] == 2
        assert advanced["debate"]["user_input"][0]["constraints"] == ["Use existing equipment"]
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed", json.dumps(scenario)
        assert scenario["debate"]["failures"] == []
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"),
            200,
            "project_board_result",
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
        [question] = result["debate"]["user_input"][0]["questions"]
        assert question["text"] == "How much will it cost?"
        assert {answer["author"]["name"] for answer in question["answers"]} == {"One", "Two"}
        assert result["debate"]["rounds"] == 2
        assert result["debate"]["stop_reason"] == "round_limit"

        round_two_critiques = [
            call for call in backend.calls if call["phase"] == "critique" and call["round"] == 2
        ]
        assert [call["member"] for call in round_two_critiques] == ["One", "Two"]
        for call in round_two_critiques:
            assert call["data"]["questions"] == [
                {"id": question["id"], "text": "How much will it cost?"}
            ]
            assert call["data"]["assigned_question_ids"] == [question["id"]]
            assert call["data"]["constraints"] == ["Use existing equipment"]

        stored = client.portal.call(store.get, run["session_id"])
        turn_ids = [turn_id for turn_id, _ in stored.turn_inputs]
        assert len(turn_ids) == len(set(turn_ids)) == 18
        assert {message_id for _, message_id in stored.turn_inputs} == {scenario["message_id"]}


def test_debate_continuation_strict_payloads_replay_and_single_event(tmp_path: Path) -> None:
    backend = DebateBackend(debatable_script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _ = setup_debate(client, max_rounds=2)
        run = launch_debate(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        waiting = wait_scenario(client, session, lambda s: s["phase"] == "waiting")
        path = f"{board}/cards/{card['id']}/runs/{body['launch_id']}/debate/continue"
        for invalid in (
            {"round": 1},
            {"round": 1, "closures": [], "constraints": [], "questions": [], "actor_id": "x"},
            {
                "round": 1,
                "closures": [{"idea_id": "missing", "reason": "Budget"}],
                "constraints": [],
                "questions": [],
            },
            {"round": 1, "closures": [], "constraints": [" "], "questions": []},
        ):
            problem = checked(client.post(path, json=invalid), 422, "problem")
            assert problem["code"] == "project_board_debate_invalid"
        assert checked(client.get(session), 200, "session")["scenario"] == waiting
        before = event_count(tmp_path / "sessions.db")
        request = {
            "round": 1,
            "closures": [],
            "constraints": ["Reuse parts"],
            "questions": ["How long?"],
        }
        first = checked(client.post(path, json=request), 200, "scenario_progress")
        assert event_count(tmp_path / "sessions.db") == before + 1
        replay = checked(client.post(path, json=request), 200, "scenario_progress")
        assert replay["message_id"] == first["message_id"]
        assert replay["debate"]["round"] == first["debate"]["round"] == 2
        assert event_count(tmp_path / "sessions.db") == before + 1
        conflict = checked(
            client.post(path, json={**request, "constraints": ["Different"]}),
            409,
            "problem",
        )
        assert conflict["code"] == "project_board_debate_conflict"
        assert event_count(tmp_path / "sessions.db") == before + 1
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed"


def test_debate_skips_empty_reply_and_verdict_schedules(tmp_path: Path) -> None:
    def script(phase, data, calls):
        if phase == "seed":
            return ["Only idea"] if data["member"]["name"] == "One" else []
        if phase == "critique":
            return {"objections": [], "answers": []}
        return []

    backend = DebateBackend(script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _ = setup_debate(client, max_rounds=3)
        run = launch_debate(client, card, board, body)
        scenario = completed_scenario(client, f"/v1/sessions/{run['session_id']}")
        assert scenario["status"] == "completed"
        assert scenario["debate"]["round"] == 1
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"),
            200,
            "project_board_result",
        )
        assert result["debate"]["stop_reason"] == "no_new_arguments_or_ideas"
        assert [call["phase"] for call in backend.calls] == [
            "seed",
            "seed",
            "critique",
            "new_ideas",
            "new_ideas",
        ]


def test_debate_timeout_is_disclosed_and_other_submission_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import aodev_server.runtime.debate as debate_runtime

    monkeypatch.setattr(debate_runtime, "DEBATE_RESPONSE_TIMEOUT_SECONDS", 0.05)

    def script(phase, data, calls):
        if phase == "seed":
            return [f"{data['member']['name']} idea"]
        if phase == "critique":
            return {"objections": [], "answers": []}
        return []

    backend = DebateBackend(
        script,
        block=lambda phase, data, calls: phase == "seed" and data["member"]["name"] == "Two",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _ = setup_debate(client, max_rounds=1)
        run = launch_debate(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        scenario = completed_scenario(client, session)
        assert scenario["status"] == "completed"
        assert scenario["failure_count"] == 1
        assert len(scenario["debate"]["failures"]) == 1
        assert "Two" in scenario["debate"]["failures"][0]
        result = checked(
            client.get(f"{board}/results/{scenario['result_id']}"),
            200,
            "project_board_result",
        )
        assert len(result["failures"]) == 1
        assert [idea["author"]["name"] for idea in result["debate"]["survivors"]] == ["One"]


def test_debate_pause_defers_system_input_and_stop_releases_session(tmp_path: Path) -> None:
    backend = DebateBackend(debatable_script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    with TestClient(app) as client:
        board, card, body, _ = setup_debate(client, max_rounds=3)
        run = launch_debate(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        waiting = wait_scenario(client, session, lambda s: s["phase"] == "waiting")
        assert checked(client.get(session), 200, "session").get("active_turn_id") is None
        busy = client.post(f"{session}/turns", json={"text": "Competing input"})
        assert busy.status_code == 409 and busy.json()["code"] == "answers_pending"
        assert client.portal is not None
        assert client.portal.call(
            app.state.runner.deliver_system_input,
            run["session_id"],
            "deferred-debate-input",
            "Scheduled follow up",
            runtime_author("test"),
        )
        time.sleep(0.05)
        messages = client.get(f"{session}/messages").json()["items"]
        assert len(messages) == 1
        stop = f"{session}/messages/{waiting['message_id']}/cancel"
        for _ in range(2):
            stopped = checked(client.post(stop), 200, "session")["scenario"]
            assert stopped["status"] == "cancelled"
            assert not stopped.get("result_id")
        wait_until(
            lambda: (
                "Scheduled follow up" in client.get(f"{session}/messages").text
                and not checked(client.get(session), 200, "session").get("active_turn_id")
            ),
            timeout=5,
        )
        late = checked(
            client.post(
                f"{board}/cards/{card['id']}/runs/{body['launch_id']}/debate/continue",
                json={"round": 1, "closures": [], "constraints": [], "questions": []},
            ),
            409,
            "problem",
        )
        assert late["code"] == "project_board_debate_conflict"
        assert client.post(f"{session}/turns", json={"text": "Follow up"}).status_code == 202
        wait_until(lambda: "Follow up" in client.get(f"{session}/messages").text, timeout=5)


@pytest.mark.parametrize("stopped_phase", ["critique", "verdict"])
def test_debate_stop_cancels_active_phase_and_ignores_late_callback(
    tmp_path: Path, stopped_phase: str
) -> None:
    backend = DebateBackend(
        debatable_script,
        block=lambda phase, data, calls: (
            phase == stopped_phase and data["round"] == 1 and data["member"]["name"] == "One"
        ),
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _ = setup_debate(client, max_rounds=1)
        run = launch_debate(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        wait_until(lambda: backend.blocked, timeout=5)
        progress = checked(client.get(session), 200, "session")["scenario"]
        assert progress["status"] == "running"
        assert progress["phase"] == stopped_phase
        assert client.post(f"{session}/turns", json={"text": "Busy"}).status_code == 409
        stop = f"{session}/messages/{progress['message_id']}/cancel"
        for _ in range(2):
            stopped = checked(client.post(stop), 200, "session")["scenario"]
            assert stopped["status"] == "cancelled"
            assert not stopped.get("result_id")
        if backend.unblock is not None:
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


def test_restarted_waiting_debate_is_released_without_redispatch(tmp_path: Path) -> None:
    backend = DebateBackend(debatable_script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": backend})
    ) as client:
        board, card, body, _ = setup_debate(client, max_rounds=3)
        run = launch_debate(client, card, board, body)
        session = f"/v1/sessions/{run['session_id']}"
        wait_scenario(client, session, lambda s: s["phase"] == "waiting")
    reopened_backend = DebateBackend(debatable_script)
    reopened_store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(
            workspace_root=workspace,
            store=reopened_store,
            backends={"stub": reopened_backend},
        )
    ) as client:
        reopened = checked(client.get(session), 200, "session")
        assert reopened["scenario"]["status"] == "failed"
        assert not reopened["scenario"].get("result_id")
        assert not reopened.get("active_turn_id")
        assert reopened_backend.calls == []
        late = checked(
            client.post(
                f"{board}/cards/{card['id']}/runs/{body['launch_id']}/debate/continue",
                json={"round": 1, "closures": [], "constraints": [], "questions": []},
            ),
            409,
            "problem",
        )
        assert late["code"] == "project_board_debate_conflict"
        assert client.post(f"{session}/turns", json={"text": "Follow up"}).status_code == 202


def test_debate_capabilities_require_scenario_support(tmp_path: Path) -> None:
    with TestClient(_build_app()) as client:
        info = client.get("/v1/info").json()
        assert "scenario-runs-ideas" not in info["capabilities"]
        assert "scenario-runs-review" not in info["capabilities"]
        assert "scenario-runs-debate" not in info["capabilities"]
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        _build_app(workspace_root=workspace, store=store, backends={"stub": FakeBackend()})
    ) as client:
        info = checked(client.get("/v1/info"), 200, "info")
        assert {
            "project-board-runs",
            "scenario-runs-ideas",
            "scenario-runs-review",
            "scenario-runs-debate",
        } <= set(info["capabilities"])
