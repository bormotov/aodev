"""Structural interfaces the agent loop drives.

Adapters and test doubles implement these protocols structurally, without
inheriting from anything in this package.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from aodev_core.domain import (
    Completion,
    CompletionRequest,
    MemoryRecord,
    Message,
    Session,
    ToolCall,
    ToolResult,
    ToolSpec,
)


@runtime_checkable
class InferenceBackend(Protocol):
    """Produces completions for a prompt."""

    async def complete(self, request: CompletionRequest) -> Completion: ...


@runtime_checkable
class SessionStore(Protocol):
    """Persists sessions and their ordered message history."""

    async def create(self, session_id: str) -> Session: ...

    async def get(self, session_id: str) -> Session: ...

    async def append(self, session_id: str, messages: Sequence[Message]) -> Session: ...


@runtime_checkable
class Memory(Protocol):
    """Recalls and stores persistent knowledge."""

    async def recall(self, query: str, limit: int) -> Sequence[MemoryRecord]: ...

    async def remember(self, record: MemoryRecord) -> None: ...


@runtime_checkable
class Tool(Protocol):
    """A capability an agent can invoke."""

    spec: ToolSpec

    async def invoke(self, call: ToolCall) -> ToolResult: ...


@runtime_checkable
class ToolRegistry(Protocol):
    """Resolves tools by name and lists their specs."""

    def get(self, name: str) -> Tool: ...

    def specs(self) -> Sequence[ToolSpec]: ...


@runtime_checkable
class Clock(Protocol):
    """Provides the current time."""

    def now(self) -> datetime: ...


@runtime_checkable
class IdGenerator(Protocol):
    """Produces opaque identifiers."""

    def new_id(self) -> str: ...
