"""Structural interfaces the agent loop drives.

Adapters and test doubles implement these protocols structurally, without
inheriting from anything in this package.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from aodev_core.domain import (
    AgentConfig,
    BackendStatus,
    CompletionChunk,
    CompletionRequest,
    MemoryRecord,
    Message,
    Page,
    Session,
    SessionSummary,
    ToolCall,
    ToolResult,
    ToolSpec,
)


@runtime_checkable
class InferenceBackend(Protocol):
    """Streams completion chunks for a prompt."""

    def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]: ...

    async def aclose(self) -> None: ...


@runtime_checkable
class BackendHealth(Protocol):
    """Reports whether a backend is ready to serve requests."""

    async def check(self, load: bool = False) -> BackendStatus: ...


@runtime_checkable
class SessionStore(Protocol):
    """Persists sessions and their ordered message history.

    Nothing SQLite-specific (or store-specific) leaks through this protocol: ids
    and cursors are opaque strings, and the agent configuration is carried as a
    domain snapshot so a cluster can adopt a different store.
    """

    async def create(self, agent: AgentConfig, title: str | None = None) -> Session: ...

    async def get(self, session_id: str) -> Session: ...

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> None: ...

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
    ) -> Page[SessionSummary]: ...

    async def set_title(self, session_id: str, title: str) -> None: ...

    async def delete(self, session_id: str) -> None: ...

    async def resolve_id(self, prefix: str) -> str: ...

    async def aclose(self) -> None: ...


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
