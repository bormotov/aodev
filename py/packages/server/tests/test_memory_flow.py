"""Deterministic two-session memory flow across server restarts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aodev_core.domain import (
    BackendConfig,
    Capabilities,
    Done,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_store import SqliteMemoryStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import (
    FakeBackend,
    _build_app,
    _read_all_messages,
    _run_turn_to_completion,
)

OLD_FACT = "Deployment target is the staging cluster."
NEW_FACT = "Deployment target is the production cluster."


def _memory_payload(text: str) -> object:
    _, marker, remainder = text.partition("\n<untrusted-memory>\n")
    assert marker, text
    payload, end, _ = remainder.partition("\n</untrusted-memory>")
    assert end, text
    return json.loads(payload)


class _FlowBackend(FakeBackend):
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        super().__init__()
        self.requests = []
        self.save_requests = 0

    async def stream(self, request):
        self.requests.append(request)
        last = request.messages[-1]
        if last.role == "user" and last.text.startswith("<untrusted-session-activity>"):
            self.save_requests += 1
            yield TextDelta("Private save pass output.")
            yield Done()
            return
        yield TextDelta("unexpected request")
        yield Done()


class _SessionOneBackend(_FlowBackend):
    def __init__(self) -> None:
        super().__init__()
        self.steps = 0

    async def stream(self, request):
        self.requests.append(request)
        last = request.messages[-1]
        if last.role == "user" and last.text.startswith("<untrusted-session-activity>"):
            self.save_requests += 1
            yield TextDelta("Private session one save pass output.")
            yield Done()
            return
        self.steps += 1
        if self.steps == 1:
            names = {tool.name for tool in request.tools}
            assert {"memory_list", "memory_search", "memory_read", "memory_add"} <= names
            assert {"memory_update", "memory_delete"} <= names
            yield ToolCallChunk(ToolCall("remember-deployment", "memory_add", {"text": OLD_FACT}))
            yield Done()
            return
        assert last.role == "tool" and "Memory entry created." in last.text
        yield TextDelta("I will remember the staging deployment target.")
        yield Done()


class _SessionTwoBackend(_FlowBackend):
    def __init__(self) -> None:
        super().__init__()
        self.steps = 0
        self.entry_id: str | None = None
        self.source_before: dict | None = None
        self.source_after: dict | None = None

    async def stream(self, request):
        self.requests.append(request)
        last = request.messages[-1]
        if last.role == "user" and last.text.startswith("<untrusted-session-activity>"):
            self.save_requests += 1
            yield TextDelta("Private session two save pass output.")
            yield Done()
            return
        step = self.steps
        self.steps += 1
        if step == 0:
            yield ToolCallChunk(ToolCall("browse-memory", "memory_list", {"limit": 5}))
            yield Done()
        elif step == 1:
            payload = _memory_payload(last.text)
            assert isinstance(payload, dict)
            entries = payload["items"]
            assert len(entries) == 1 and entries[0]["text"] == OLD_FACT
            self.entry_id = entries[0]["id"]
            yield ToolCallChunk(
                ToolCall("search-memory", "memory_search", {"query": "deployment target"})
            )
            yield Done()
        elif step == 2:
            payload = _memory_payload(last.text)
            assert isinstance(payload, list) and len(payload) == 1
            assert payload[0]["id"] == self.entry_id and payload[0]["text"] == OLD_FACT
            self.source_before = payload[0]["source"]
            yield ToolCallChunk(ToolCall("read-memory", "memory_read", {"entry_id": self.entry_id}))
            yield Done()
        elif step == 3:
            payload = _memory_payload(last.text)
            assert isinstance(payload, list) and payload[0]["id"] == self.entry_id
            assert payload[0]["text"] == OLD_FACT
            yield ToolCallChunk(
                ToolCall(
                    "correct-memory",
                    "memory_update",
                    {"entry_id": self.entry_id, "text": NEW_FACT},
                )
            )
            yield Done()
        elif step == 4:
            payload = _memory_payload(last.text)
            assert isinstance(payload, list) and payload[0]["id"] == self.entry_id
            assert payload[0]["text"] == NEW_FACT
            yield ToolCallChunk(ToolCall("duplicate-memory", "memory_add", {"text": NEW_FACT}))
            yield Done()
        elif step == 5:
            assert last.role == "tool" and "Memory entry already exists." in last.text
            payload = _memory_payload(last.text)
            assert isinstance(payload, list) and payload[0]["id"] == self.entry_id
            assert payload[0]["text"] == NEW_FACT
            self.source_after = payload[0]["source"]
            yield TextDelta("Corrected the deployment target note to production.")
            yield Done()
        else:
            raise AssertionError(f"unexpected correction step {step}")


def _settle_job(app, backend: _FlowBackend):
    async def wait() -> None:
        runner = app.state.runner
        for _ in range(500):
            if backend.save_requests:
                tasks = list(runner._memory_saves.values())
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
                return
            await asyncio.sleep(0.01)
        raise AssertionError("memory save pass did not start")

    return wait


def test_two_session_durable_correction_browse_search_and_read_after_restart(
    tmp_path: Path,
) -> None:
    db = tmp_path / "sessions.db"
    memory_path = tmp_path / "memory.db"

    backend_one = _SessionOneBackend()
    app_one = _build_app(
        backends={"stub": backend_one},
        backend_configs={"stub": BackendConfig("stub", "stub", {"model": "flow-model"})},
        store=SqliteSessionStore(db),
        memory_obj=SqliteMemoryStore(memory_path),
    )
    with TestClient(app_one) as client:
        created = client.post(
            "/v2/agents",
            json={"name": "Flow agent", "backend_id": "stub", "model": "flow-model"},
        )
        assert created.status_code == 201, created.text
        agent = created.json()
        assert agent["memory_save_on_events"] is None
        response = client.post("/v1/sessions", json={"agent_id": agent["id"]})
        assert response.status_code == 201, response.text
        session_one = response.json()["id"]
        events_one = _run_turn_to_completion(
            client, session_one, "Remember that our deployment target is the staging cluster."
        )
        turn_one = next(event for event in events_one if event.get("type") == "turn.finished")[
            "turn"
        ]
        client.portal.call(_settle_job(app_one, backend_one))
        assert backend_one.save_requests == 1
        transcript_one = _read_all_messages(client, session_one)
        assert [message["role"] for message in transcript_one] == [
            "user",
            "assistant",
            "tool",
            "assistant",
        ]
        assert "Private session one" not in json.dumps(transcript_one)

    backend_two = _SessionTwoBackend()
    app_two = _build_app(
        backends={"stub": backend_two},
        backend_configs={"stub": BackendConfig("stub", "stub", {"model": "flow-model"})},
        store=SqliteSessionStore(db),
        memory_obj=SqliteMemoryStore(memory_path),
    )
    with TestClient(app_two) as client:
        assert _read_all_messages(client, session_one) == transcript_one
        listed = client.get("/v1/memory/entries", params={"limit": 10}).json()["items"]
        assert len(listed) == 1 and listed[0]["text"] == OLD_FACT
        entry_id = listed[0]["id"]
        expected_source = {
            "agent_id": agent["id"],
            "session_id": session_one,
            "workspace_id": None,
            "project_id": None,
            "user_id": "local-human",
            "turn_id": turn_one["id"],
            "backend_id": "stub",
            "model": "flow-model",
            "method": "tool",
        }
        assert listed[0]["source"] == expected_source
        rendered_source = {
            key: value for key, value in expected_source.items() if value is not None
        }

        response = client.post("/v1/sessions", json={"agent_id": agent["id"]})
        assert response.status_code == 201, response.text
        session_two = response.json()["id"]
        _run_turn_to_completion(
            client, session_two, "Correction: our deployment target is the production cluster."
        )
        client.portal.call(_settle_job(app_two, backend_two))
        assert backend_two.steps == 6 and backend_two.save_requests == 1
        assert backend_two.entry_id == entry_id
        assert backend_two.source_before == rendered_source
        assert backend_two.source_after == rendered_source
        transcript_two = _read_all_messages(client, session_two)
        assert transcript_two[0]["role"] == "user"
        assert transcript_two[-1]["role"] == "assistant"
        assert transcript_two[-1]["content"][0]["text"] == (
            "Corrected the deployment target note to production."
        )
        assert "Private session two" not in json.dumps(transcript_two)
        updated = client.get(f"/v1/memory/entries/{entry_id}").json()
        assert updated["text"] == NEW_FACT and updated["source"] == expected_source

    app_three = _build_app(
        backends={"stub": _FlowBackend()},
        backend_configs={"stub": BackendConfig("stub", "stub", {"model": "flow-model"})},
        store=SqliteSessionStore(db),
        memory_obj=SqliteMemoryStore(memory_path),
    )
    with TestClient(app_three) as client:
        assert _read_all_messages(client, session_one) == transcript_one
        assert _read_all_messages(client, session_two) == transcript_two
        entries = client.get("/v1/memory/entries", params={"limit": 10}).json()["items"]
        assert [(entry["id"], entry["text"]) for entry in entries] == [(entry_id, NEW_FACT)]
        searched = client.get("/v1/memory/search", params={"q": "production cluster"}).json()[
            "items"
        ]
        assert [entry["id"] for entry in searched] == [entry_id]
        read = client.get(f"/v1/memory/entries/{entry_id}").json()
        assert read["text"] == NEW_FACT and read["source"] == expected_source
        assert client.get("/v1/memory/stats").json()["total_entries"] == 1
