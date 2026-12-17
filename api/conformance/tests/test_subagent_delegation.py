"""Black-box checks for the optional subagent-delegation capability."""

import json
import time
from collections.abc import Callable, Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_session_branching import finish
from test_user_input import _messages, assert_json, assert_problem, session_detail


@pytest.fixture
def delegation_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "subagent-delegation" not in info["capabilities"]:
            pytest.skip("implementation does not advertise subagent-delegation")
        yield client


def script(*commands: tuple[str, dict]) -> str:
    return "/delegation-fixture " + json.dumps(
        [{"name": name, "arguments": arguments} for name, arguments in commands]
    )


def launch(executor_id: str, task: str) -> tuple[str, dict]:
    return "delegate_task", {"executor_id": executor_id, "task": task}


def eventually[T](check: Callable[[], T | None]) -> T:
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if (value := check()) is not None:
            return value
        time.sleep(0.05)
    pytest.fail("delegation fixture did not reach the expected state")


def create_agent(client: httpx.Client, prefix: str, **settings: object) -> dict:
    return assert_json(
        client.post(
            settings_write_url(client, "/agents"),
            json={"name": f"{prefix}-{uuid4().hex}", "backend_id": "conformance", **settings},
        ),
        201,
        "agent",
    )


def create_architect(client: httpx.Client, executor: dict) -> tuple[dict, dict]:
    architect = create_agent(
        client,
        "architect",
        delegation={"executors": [{"id": executor["id"], "description": "Analyze an assignment"}]},
    )
    session = assert_json(
        client.post("/sessions", json={"agent_id": architect["id"]}), 201, "session"
    )
    return architect, session


def workers(client: httpx.Client, session: dict, count: int) -> dict:
    def discover() -> dict | None:
        response = client.get("/sessions", params={"limit": 200})
        response.raise_for_status()
        matches = {
            item["id"]: session_detail(client, item)
            for item in response.json()["items"]
            if item.get("lineage", {}).get("parent_session_id") == session["id"]
        }
        return matches if len(matches) == count else None

    return eventually(discover)


def test_scripted_success_failure_and_stop(delegation_api: httpx.Client) -> None:
    client = delegation_api
    executor = create_agent(client, "executor")
    architect, parent = create_architect(client, executor)
    path = f"/sessions/{parent['id']}/turns"
    original = assert_json(
        client.post(path, json={"text": "Architect private history"}), 202, "turn"
    )
    finish(client, parent, original)
    turn = assert_json(
        client.post(
            path,
            json={
                "text": script(
                    launch(
                        executor["id"], script(("finish_assignment", {"result": "Analysis ready"}))
                    ),
                    launch(executor["id"], "/fail"),
                    launch(executor["id"], "/slow"),
                )
            },
        ),
        202,
        "turn",
    )
    finish(client, parent, turn)
    children = workers(client, parent, 3)
    waiting = None
    for child in children.values():
        assert child["lineage"] == {
            "parent_session_id": parent["id"],
            "kind": "delegation",
            "message_position": 0,
        }
        inputs = [message for message in _messages(client, child) if message["role"] == "user"]
        assert inputs[0]["author"] == {"kind": "agent", "id": architect["id"]}
        assert all("Architect private history" not in str(message["content"]) for message in inputs)
        if inputs[0]["content"] == [{"type": "text", "text": "/slow"}]:
            waiting = child
    assert waiting is not None and waiting["assignment"]["status"] == "active"
    assert "branch_boundary" not in waiting
    worker_path = f"/sessions/{waiting['id']}"
    for route, body in (
        ("/turns", {"text": "interactive"}),
        (
            "/branches",
            {
                "kind": "text",
                "operation_id": "worker-branch",
                "expected_boundary": "opaque",
                "text": "Branch",
            },
        ),
        ("/user-input/request/answer", {"answers": [{"question_id": "q", "text": "Answer"}]}),
        ("/user-input/request/dismiss", None),
    ):
        assert_problem(
            client.post(worker_path + route, json=body), 409, "delegated_session_read_only"
        )
    assert_problem(
        client.patch(
            worker_path,
            json={"title": "Rename"},
            headers={"Content-Type": "application/merge-patch+json"},
        ),
        409,
        "delegated_session_read_only",
    )
    assert (
        waiting["id"]
        in assert_problem(
            client.delete(f"/sessions/{parent['id']}"), 409, "session_active_assignments"
        )["blocking_session_ids"]
    )
    outcome = assert_json(
        client.post(worker_path + "/assignment/stop"), 200, "delegated_assignment"
    )
    assert outcome["status"] == "cancelled"
    assert client.post(worker_path + "/assignment/stop").json() == outcome

    def results() -> list[dict] | None:
        deliveries = [message for message in _messages(client, parent) if "delegation" in message]
        return deliveries if len(deliveries) == 3 else None

    delivered = eventually(results)
    assert {message["delegation"]["status"] for message in delivered} == {
        "completed",
        "failed",
        "cancelled",
    }
    assert {message["delegation"]["child_session_id"] for message in delivered} == set(children)
    assert all(m["author"] == {"kind": "agent", "id": executor["id"]} for m in delivered)


def test_stop_yielded_assignment_while_its_worker_continues(delegation_api: httpx.Client) -> None:
    client = delegation_api
    executor = create_agent(client, "self-executor")
    assert_json(
        client.patch(
            settings_write_url(client, f"/agents/{executor['id']}"),
            headers={"Content-Type": "application/merge-patch+json"},
            json={
                "delegation": {
                    "executors": [{"id": executor["id"], "description": "Independent review"}],
                }
            },
        ),
        200,
        "agent",
    )
    _, parent = create_architect(client, executor)
    turn = assert_json(
        client.post(
            f"/sessions/{parent['id']}/turns",
            json={
                "text": script(
                    launch(
                        executor["id"],
                        script(launch(executor["id"], "/slow"), ("yield_assignment", {})),
                    )
                )
            },
        ),
        202,
        "turn",
    )
    finish(client, parent, turn)
    (child,) = workers(client, parent, 1).values()
    (grandchild,) = workers(client, child, 1).values()

    def idle_worker() -> dict | None:
        current = session_detail(client, child)
        if current["active_turn_id"] is None and current["assignment"]["status"] == "active":
            return current
        return None

    child = eventually(idle_worker)
    path = f"/sessions/{child['id']}"
    assert (
        assert_json(client.post(path + "/assignment/stop"), 200, "delegated_assignment")["status"]
        == "cancelled"
    )
    assert session_detail(client, grandchild)["assignment"]["status"] == "active"
    assert client.post(f"/sessions/{grandchild['id']}/assignment/stop").status_code == 200

    def late_result() -> dict | None:
        return next(
            (
                message
                for message in _messages(client, child)
                if message.get("delegation", {}).get("child_session_id") == grandchild["id"]
            ),
            None,
        )

    assert eventually(late_result)["delegation"]["status"] == "cancelled"
    stopped = session_detail(client, child)
    assert stopped["active_turn_id"] is None
    assert stopped["assignment"]["status"] == "cancelled"
