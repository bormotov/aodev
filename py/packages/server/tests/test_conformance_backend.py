"""Tests for the conformance backend and permissive tool registry."""

from __future__ import annotations

import asyncio

import pytest
from aodev_core.domain import CompletionRequest, TextPart, ToolCall, UserMessage
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_server.conformance_backend import ConformanceBackend, PermissiveToolRegistry


async def _chunks(backend, text: str):
    return [
        c
        async for c in backend.stream(
            CompletionRequest(messages=(UserMessage(id="m-1", content=(TextPart(text),)),))
        )
    ]


def test_conformance_echo_is_at_least_two_deltas() -> None:
    backend = ConformanceBackend()
    chunks = asyncio.run(_chunks(backend, "hello world"))
    deltas = [c for c in chunks if type(c).__name__ == "TextDelta"]
    assert len(deltas) >= 2
    assert "".join(c.text for c in deltas) == "hello world"
    assert any(type(c).__name__ == "Done" for c in chunks)


def test_conformance_thinking_precedes_reply() -> None:
    chunks = asyncio.run(_chunks(ConformanceBackend(), "/think private"))
    assert type(chunks[0]).__name__ == "ReasoningDelta"
    assert chunks[0].text == "private"
    assert any(type(chunk).__name__ == "TextDelta" for chunk in chunks[1:])


def test_conformance_fail_raises_backend_error() -> None:
    backend = ConformanceBackend()
    with pytest.raises(BackendError) as exc:
        asyncio.run(_chunks(backend, "/fail"))
    assert exc.value.kind == BackendErrorKind.SERVER_ERROR


def test_conformance_slow_runs_until_cancelled() -> None:
    backend = ConformanceBackend()

    async def run_slow() -> None:
        async for _ in backend.stream(
            CompletionRequest(messages=(UserMessage(id="m-1", content=(TextPart("/slow"),)),))
        ):
            pass

    async def cancel_after() -> None:
        task = asyncio.create_task(run_slow())
        await asyncio.sleep(0.2)
        assert not task.done()  # running until cancelled
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_after())


def test_conformance_tool_yields_call_and_done() -> None:
    backend = ConformanceBackend()
    chunks = asyncio.run(_chunks(backend, "/tool echo hello there"))
    calls = [c for c in chunks if type(c).__name__ == "ToolCallChunk"]
    assert len(calls) == 1
    assert calls[0].call.name == "echo"
    assert calls[0].call.arguments == {"raw": "hello there"}
    assert any(type(c).__name__ == "Done" for c in chunks)


def test_permissive_tool_registry_resolves_any_name() -> None:
    registry = PermissiveToolRegistry()
    tool = registry.get("any-name")
    assert tool.spec.name == "any-name"
    result = asyncio.run(tool.invoke(ToolCall(id="c-1", name="any-name", arguments={"x": 1})))
    assert result.content == "[tool result]any-name={'x': 1}"
