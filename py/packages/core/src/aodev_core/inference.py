"""Aggregation of streaming completions into a single completion."""

from __future__ import annotations

from collections.abc import AsyncIterable
from typing import Protocol, runtime_checkable

from aodev_core.domain import (
    Completion,
    CompletionChunk,
    Done,
    ReasoningDelta,
    ReasoningPart,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    Usage,
)
from aodev_core.errors import BackendError, BackendErrorKind


@runtime_checkable
class CompletionDiagnosticStore(Protocol):
    """Internal sink for summaries of empty output in a backend stream."""

    async def record_completion_diagnostic(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        *,
        empty_text: int,
        empty_reasoning: int,
        usage: Usage | None,
    ) -> None: ...


class CompletionAccumulator:
    """Aggregates chunks into a completion and enforces the stream invariants.

    Exactly one ``Done`` chunk is required and it must be last. A chunk after it
    is a protocol violation, as is a stream that ends without ``Done``.
    """

    def __init__(self) -> None:
        self._parts: list[TextPart | ReasoningPart] = []
        self._tool_calls: list[ToolCall] = []
        self._done: Done | None = None

    def add(self, chunk: CompletionChunk) -> None:
        if self._done is not None:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "received a chunk after the final Done",
            )
        if isinstance(chunk, (TextDelta, ReasoningDelta)):
            if not chunk.text:
                return
            part_type = TextPart if isinstance(chunk, TextDelta) else ReasoningPart
            if self._parts and isinstance(self._parts[-1], part_type):
                previous = self._parts.pop()
                self._parts.append(part_type(previous.text + chunk.text))
            else:
                self._parts.append(part_type(chunk.text))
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
            content=tuple(self._parts),
            tool_calls=tuple(self._tool_calls),
            finish_reason=self._done.finish_reason,
            usage=self._done.usage,
            model=self._done.model,
        )

    def partial(self) -> tuple[tuple[TextPart | ReasoningPart, ...], tuple[ToolCall, ...]]:
        """Return what has been accumulated so far without requiring ``Done``.

        Used to finalize an interrupted generation: the parts are preserved
        and any tool call still buffered for the incomplete segment is
        reported separately so the caller can discard it.
        """
        return tuple(self._parts), tuple(self._tool_calls)


async def collect_completion(chunks: AsyncIterable[CompletionChunk]) -> Completion:
    """Consume a chunk stream and return its aggregated completion."""
    accumulator = CompletionAccumulator()
    async for chunk in chunks:
        accumulator.add(chunk)
    return accumulator.completion()
