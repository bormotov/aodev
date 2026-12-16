"""Configured Gemma 4 smoke test: workspace tool call round trip.

Runs the real llama.cpp adapter with the configured Gemma 4 model against a
temporary workspace containing a known fixture, and verifies the trace from
model call through the tool result to the final reply. Marker-gated like the
other live tests:

    uv run pytest -m integration -m llamacpp

``AODEV_LLAMACPP_MODEL`` may be a local GGUF path or a Hugging Face model id
resolved from the local cache.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from aodev_core.domain import AgentConfig
from aodev_core.events import ToolCalled, ToolReturned, TurnFinished
from aodev_core.loop import AgentLoop
from aodev_inference.llamacpp.backend import LlamaCppBackend
from aodev_server.composition import build_tools
from aodev_store import InMemorySessionStore, StubMemory

pytestmark = [pytest.mark.integration, pytest.mark.llamacpp]

HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"
DEFAULT_LLAMACPP_MODEL = "google/gemma-4-12B-it-qat-q4_0-gguf"

FIXTURE_TEXT = "THE_ANSWER_IS_42\n"
PROMPT = (
    "Use the read tool to open answer.txt in the workspace, "
    "then reply with exactly the text the tool returns."
)


def _resolve_model_path(model_ref: str) -> str:
    if os.path.exists(model_ref):
        return model_ref
    cache_dir = HF_CACHE / f"models--{model_ref.replace('/', '--')}"
    if cache_dir.is_dir():
        for snapshot in sorted(cache_dir.glob("snapshots/*")):
            gguf = next(snapshot.glob("*.gguf"), None)
            if gguf is not None:
                return str(gguf)
    return model_ref


async def test_gemma4_workspace_tool_round_trip(
    tmp_path, llamacpp_n_ctx: int, run_llamacpp_in_subprocess
) -> None:
    if await run_llamacpp_in_subprocess():
        return
    (tmp_path / "answer.txt").write_text(FIXTURE_TEXT, encoding="utf-8")

    model_path = _resolve_model_path(os.environ.get("AODEV_LLAMACPP_MODEL", DEFAULT_LLAMACPP_MODEL))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path=model_path,
        supports_tools=True,
        n_ctx=llamacpp_n_ctx,
    )
    registry = build_tools(backend, tmp_path)
    store = InMemorySessionStore()
    agent = AgentConfig(id="agent-1", name="smoke", max_steps=8, backend_id="llamacpp")
    session = await store.create(agent)

    loop = AgentLoop(backend, store, StubMemory(), registry)
    try:
        events = [event async for event in loop.run(agent, session.id, user_input=PROMPT)]
    finally:
        # Release the model deterministically: llama.cpp frees global state on
        # destruction, which must not race another test's generation.
        await backend.aclose()

    terminal = events[-1]
    assert isinstance(terminal, TurnFinished), f"turn did not finish: {events[-1]}"

    # Trace: model call -> tool result -> final reply.
    calls = [event for event in events if isinstance(event, ToolCalled)]
    results = [event for event in events if isinstance(event, ToolReturned)]
    assert calls, "the model did not attempt a tool call"
    assert len(calls) == len(results) == 1
    assert calls[0].call.name == "read"
    assert results[0].result.tool_call_id == calls[0].call.id
    assert FIXTURE_TEXT.strip() in results[0].result.content

    # The final reply quotes the fixture content the tool returned.
    assert FIXTURE_TEXT.strip() in terminal.message.text

    # The stored transcript records the call and its result under one id.
    stored = await store.get(session.id)
    roles = [message.role for message in stored.messages]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert stored.messages[1].tool_calls[0].id == calls[0].call.id
    assert FIXTURE_TEXT.strip() in stored.messages[2].text
