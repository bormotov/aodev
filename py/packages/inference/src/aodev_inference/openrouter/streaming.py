"""Decode OpenRouter SSE and validate complete tool calls before exposing them."""

from __future__ import annotations

from typing import Any

from aodev_inference.chat_completions_stream import (
    StreamDialect,
    sse_data,
)
from aodev_inference.chat_completions_stream import (
    StreamState as _StreamState,
)
from aodev_inference.openrouter.wire import provider_error

__all__ = ["StreamState", "sse_data"]


def _text_reasoning(delta: dict[str, Any]) -> str:
    if isinstance(reasoning := delta.get("reasoning"), str) and reasoning:
        return reasoning
    details = delta.get("reasoning_details")
    if not isinstance(details, list):
        return ""
    return "".join(
        item["text"]
        for item in details
        if isinstance(item, dict)
        and item.get("type") == "reasoning.text"
        and isinstance(item.get("text"), str)
    )


_DIALECT = StreamDialect(
    provider="OpenRouter",
    error=lambda error, chat: provider_error(error, chat=chat),
    terminal_error=lambda: provider_error(None),
    reasoning=_text_reasoning,
)


class StreamState(_StreamState):
    def __init__(self) -> None:
        super().__init__(_DIALECT)
