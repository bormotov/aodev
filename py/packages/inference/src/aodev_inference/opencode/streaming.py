"""Decode OpenCode SSE streams through the shared Chat Completions state machine."""

from __future__ import annotations

from typing import Any

from aodev_inference.chat_completions_stream import (
    StreamDialect,
    sse_data,
)
from aodev_inference.chat_completions_stream import (
    StreamState as _StreamState,
)
from aodev_inference.opencode.wire import provider_error

__all__ = ["StreamState", "sse_data"]


def _text_reasoning(delta: dict[str, Any]) -> str:
    for key in ("reasoning", "reasoning_content"):
        if isinstance(value := delta.get(key), str) and value:
            return value
    return ""


_DIALECT = StreamDialect(
    provider="OpenCode",
    error=lambda error, chat: provider_error(error, chat=chat),
    terminal_error=lambda: provider_error(None),
    reasoning=_text_reasoning,
)


class StreamState(_StreamState):
    def __init__(self) -> None:
        super().__init__(_DIALECT)
