"""Durable harness action outcomes, separate from the model transcript."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from aodev_core.domain import Page


@dataclass(frozen=True, slots=True)
class CommandResult:
    code: str
    detail: str
    data: Mapping[str, Any] = field(default_factory=dict)
    resource: str | None = None


@dataclass(frozen=True, slots=True)
class CommandEvent:
    id: str
    session_id: str
    name: str
    created_at: str
    result: CommandResult
    origin: Literal["system"] = field(default="system", init=False)


@runtime_checkable
class CommandHistoryStore(Protocol):
    async def append_command_event(self, event: CommandEvent) -> None: ...

    async def list_command_events(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandEvent]: ...
