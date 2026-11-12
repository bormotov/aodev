"""Typed events emitted by an agent turn."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from aodev_core.domain import Completion, MemoryRecord, Message, ToolCall, ToolMessage, ToolResult
from aodev_core.errors import BackendErrorKind


class TurnFailureReason(StrEnum):
    """The reasons a turn can end without a reply."""

    BACKEND_ERROR = "backend_error"
    TOOL_ERROR = "tool_error"
    SESSION_NOT_FOUND = "session_not_found"
    MAX_STEPS_EXCEEDED = "max_steps_exceeded"
    SESSION_CONFLICT = "session_conflict"
    STORAGE_ERROR = "storage_error"
    EVENT_LIMIT_EXCEEDED = "event_limit_exceeded"
    SERVER_SHUTDOWN = "server_shutdown"
    SERVER_RESTARTED = "server_restarted"


@dataclass(frozen=True, slots=True)
class TurnStarted:
    turn_id: str
    session_id: str
    agent_id: str


@dataclass(frozen=True, slots=True)
class MemoryRecalled:
    records: tuple[MemoryRecord, ...]


@dataclass(frozen=True, slots=True)
class ModelRequested:
    step: int
    message_count: int


@dataclass(frozen=True, slots=True)
class ModelDelta:
    step: int
    text: str
    part: str = "text"


@dataclass(frozen=True, slots=True)
class ModelResponded:
    step: int
    completion: Completion
    duration_ms: int
    message: Message | None = None


@dataclass(frozen=True, slots=True)
class ToolCalled:
    call: ToolCall


@dataclass(frozen=True, slots=True)
class ToolReturned:
    result: ToolResult
    message: ToolMessage | None = None


@dataclass(frozen=True, slots=True)
class TurnFinished:
    message: Message


@dataclass(frozen=True, slots=True)
class TurnFailed:
    reason: TurnFailureReason
    detail: str
    error_kind: BackendErrorKind | None = None


AgentEvent = (
    TurnStarted
    | MemoryRecalled
    | ModelRequested
    | ModelDelta
    | ModelResponded
    | ToolCalled
    | ToolReturned
    | TurnFinished
    | TurnFailed
)
