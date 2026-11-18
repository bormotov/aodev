"""Deterministic HTTP integration for llama.cpp tool calls.

Exercises the real llama.cpp adapter (scripted model deltas) through the HTTP
API with a temporary workspace: one tool call round trip with the Gemma 4 frame
representation, the stored transcript, the continuation request and the final
reply, plus a malformed completion that must fail without dispatch.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pytest
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_inference.llamacpp.backend import LlamaCppBackend
from aodev_server.api.app import create_app
from aodev_server.config import ServerSettings
from aodev_store import InMemorySessionStore
from starlette.testclient import TestClient

Q = '<|"|>'
FRAME = f"<|tool_call>call:read{{path:{Q}notes.txt{Q}}}<tool_call|>"


class ScriptedModel:
    """A fake llama.cpp model whose completions are canned chunk streams."""

    def __init__(self, completions: list[list[dict[str, Any]]]) -> None:
        self._completions = list(completions)
        self.requests: list[dict[str, Any]] = []

    def create_chat_completion(self, **kwargs: Any):
        self.requests.append(kwargs)
        return iter(self._completions.pop(0))


def frame_completion() -> list[dict[str, Any]]:
    """A reply that narrates, calls ``read`` via a frame, then finishes."""
    cut = len("<|tool_call>call:") + 8
    return [
        {"choices": [{"delta": {"content": "Reading it. "}, "finish_reason": None}]},
        {"choices": [{"delta": {"content": FRAME[:cut]}, "finish_reason": None}]},
        {"choices": [{"delta": {"content": FRAME[cut:]}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]


def reply_completion(text: str) -> list[dict[str, Any]]:
    return [
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]


def malformed_completion() -> list[dict[str, Any]]:
    return [
        {
            "choices": [
                {
                    "delta": {"content": "<|tool_call>call:read{path:" + Q + "notes.txt" + Q},
                    "finish_reason": None,
                }
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "length"}]},
    ]


def _settings() -> ServerSettings:
    return ServerSettings(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=("testserver",),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=1000,
        max_events_per_turn=100_000,
        max_request_bytes=1_048_576,
        cancel_wait_seconds=5,
        shutdown_grace_seconds=10,
    )


def build_app(workspace_root, model: ScriptedModel):
    store = InMemorySessionStore()
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/gemma-4.gguf",
        chat_format="gemma",
        supports_tools=True,
        model_factory=lambda: model,
    )
    return create_app(
        settings=_settings(),
        backends={"llamacpp": backend},
        backend_configs={},
        store=store,
        turn_store=store,
        tools=None,
        workspace_root=workspace_root,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )


def sse_events(client: TestClient, session_id: str, turn_id: str) -> list[dict]:
    response = client.get(f"/v1/sessions/{session_id}/turns/{turn_id}/events")
    assert response.status_code == 200, response.text
    return [
        json.loads(line[5:].strip())
        for line in response.text.splitlines()
        if line.startswith("data:")
    ]


def run_turn(client: TestClient, text: str) -> tuple[str, list[dict]]:
    created = client.post("/v1/sessions", json={"system_prompt": "", "backend_id": "llamacpp"})
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]
    turn = client.post(f"/v1/sessions/{session_id}/turns", json={"text": text})
    assert turn.status_code == 202, turn.text
    turn_id = turn.json()["id"]
    # Wait for the detached turn to reach a terminal state, then read the
    # complete replayed event history.
    for _ in range(200):
        record = client.get(f"/v1/sessions/{session_id}/turns/{turn_id}").json()
        if record["status"] != "running":
            break
        time.sleep(0.01)
    events = sse_events(client, session_id, turn_id)
    return session_id, events


@pytest.mark.asyncio
async def test_workspace_tool_call_round_trip_over_http(tmp_path) -> None:
    (tmp_path / "notes.txt").write_text("fixture contents\n", encoding="utf-8")
    model = ScriptedModel(
        [
            frame_completion(),
            reply_completion("The fixture says hello."),
        ]
    )
    # The detached turn outlives its request, so keep one portal alive.
    with TestClient(build_app(tmp_path, model)) as client:
        session_id, events = run_turn(client, "read the fixture")

        kinds = [event["type"] for event in events]
        # One call and one result, in order, with the terminal event last.
        assert kinds.count("tool.called") == 1
        assert kinds.count("tool.returned") == 1
        assert kinds.index("tool.called") < kinds.index("tool.returned")
        assert kinds[-1] == "turn.finished"

        called = next(e for e in events if e["type"] == "tool.called")
        assert called["tool_call"]["name"] == "read"
        returned = next(e for e in events if e["type"] == "tool.returned")
        assert "fixture contents" in returned["tool_result"]
        assert returned["tool_call_id"] == called["tool_call"]["id"]

        # Display text keeps the narration and drops the tool-call frame.
        deltas = [e["text"] for e in events if e["type"] == "model.delta" and e["part"] == "text"]
        display = "".join(deltas)
        assert "Reading it. " in display
        assert "tool_call" not in display
        assert "The fixture says hello." in display

        # The continuation request carries the result, name and call association.
        assert len(model.requests) == 2
        wire = model.requests[1]["messages"]
        tool_message = next(m for m in wire if m["role"] == "tool")
        assert tool_message["content"] == "fixture contents\n"
        assert tool_message["name"] == "read"
        assistant_call = next(
            call for m in wire if m["role"] == "assistant" for call in m.get("tool_calls", [])
        )
        assert tool_message["tool_call_id"] == assistant_call["id"]
        assert assistant_call["function"]["arguments"] == {"path": "notes.txt"}

        # The stored transcript records the call, its result and the final reply.
        transcript = client.get(f"/v1/sessions/{session_id}/messages").json()["items"]
        roles = [message["role"] for message in transcript]
        assert roles == ["user", "assistant", "tool", "assistant"]
        assert transcript[1]["tool_calls"][0]["name"] == "read"
        assert transcript[2]["content"][0]["text"] == "fixture contents\n"
        assert transcript[3]["content"][0]["text"] == "The fixture says hello."


@pytest.mark.asyncio
async def test_malformed_completion_fails_without_dispatch(tmp_path) -> None:
    model = ScriptedModel([malformed_completion()])
    with TestClient(build_app(tmp_path, model)) as client:
        session_id, events = run_turn(client, "read the fixture")

        kinds = [event["type"] for event in events]
        assert "tool.called" not in kinds
        assert "tool.returned" not in kinds
        assert kinds[-1] == "turn.failed"
        failed = events[-1]
        assert failed["turn"]["reason"] == "backend_error"
        assert failed["turn"]["error_kind"] == "bad_response"
