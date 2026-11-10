"""Aggregation of streaming completions into a single completion."""

from __future__ import annotations

from collections.abc import AsyncIterable

from aodev_core.domain import (
    Completion,
    CompletionChunk,
    Done,
    TextDelta,
    ToolCall,
    ToolCallChunk,
)
from aodev_core.errors import BackendError, BackendErrorKind


class CompletionAccumulator:
    """Aggregates chunks into a completion and enforces the stream invariants.

    Exactly one ``Done`` chunk is required and it must be last. A chunk after it
    is a protocol violation, as is a stream that ends without ``Done``.
    """

    def __init__(self) -> None:
        self._text: list[str] = []
        self._tool_calls: list[ToolCall] = []
        self._done: Done | None = None

    def add(self, chunk: CompletionChunk) -> None:
        if self._done is not None:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "received a chunk after the final Done",
            )
        if isinstance(chunk, TextDelta):
            self._text.append(chunk.text)
        elif isinstance(chunk, ToolCallChunk):
            self._tool_calls.append(chunk.call)
        else:
            self._done = chunk

    def completion(self) -> Completion:
        if self._done is None:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "stream ended without Done",
            )
        return Completion(
            content="".join(self._text) if self._text else None,
            tool_calls=tuple(self._tool_calls),
            finish_reason=self._done.finish_reason,
            usage=self._done.usage,
        )


async def collect_completion(chunks: AsyncIterable[CompletionChunk]) -> Completion:
    """Consume a chunk stream and return its aggregated completion."""
    accumulator = CompletionAccumulator()
    async for chunk in chunks:
        accumulator.add(chunk)
    return accumulator.completion()
