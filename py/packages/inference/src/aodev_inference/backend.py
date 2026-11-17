"""Deterministic inference backend used for development and tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from aodev_core.domain import (
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    Message,
    ReasoningDelta,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
    Usage,
)

_TOOL_PREFIX = "/tool "

# Deterministic generation metadata reported on every completion so e2e can
# assert generation without a real model (see the stub-components spec).
_STUB_MODEL = "stub-1"
_STUB_USAGE = Usage(prompt_tokens=12, completion_tokens=24)


def _done() -> Done:
    """Terminate a stream with stable generation metadata."""
    return Done(model=_STUB_MODEL, finish_reason="stop", usage=_STUB_USAGE)


class StubInferenceBackend:
    """A backend that echoes the prompt instead of performing inference."""

    supports_tools = True

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, name: str = "stub") -> None:
        self.name = name

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        # Brief simulated inference delay so a turn stays "running" long enough
        # for a concurrent createTurn on the same session to observe the busy
        # conflict instead of racing with instant completion.
        await asyncio.sleep(0.01)
        last = request.messages[-1] if request.messages else None
        if last is not None and last.role == "user" and last.text.startswith("/think "):
            yield ReasoningDelta(last.text[len("/think ") :])
        if last is not None and last.role == "user" and last.text.startswith(_TOOL_PREFIX):
            tool_call = _parse_tool_directive(last)
            if tool_call is not None:
                yield ToolCallChunk(tool_call)
                yield _done()
                return
        for line in self._reply(request.messages).splitlines(keepends=True):
            yield TextDelta(line)
        yield _done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail=f"stub backend {self.name!r} is ready")

    async def aclose(self) -> None: ...

    def _reply(self, messages: tuple[Message, ...]) -> str:
        lines = [
            f"[stub-inference backend={self.name}] "
            f"model received {len(messages)} message(s) as the prompt:",
            "--- prompt ---",
            *(f"{message.role}: {message.text}" for message in messages),
            "--- end prompt ---",
            "and would answer here. No real inference was performed.",
        ]
        return "\n".join(lines)


def _parse_tool_directive(message: Message) -> ToolCall | None:
    parts = message.text.split(maxsplit=2)
    if len(parts) < 2:
        return None
    rest = parts[2] if len(parts) == 3 else ""
    return ToolCall(
        id="stub-call-1",
        name=parts[1],
        arguments={"raw": rest},
    )
