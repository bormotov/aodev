"""Typed events emitted by an agent turn."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from aodev_core.domain import (
    AssistantMessage,
    Author,
    Completion,
    Interruption,
    MemoryRecord,
    Message,
    ToolCall,
    ToolResult,
)
from aodev_core.errors import BackendErrorKind
from aodev_core.user_input import UserInputRequest


class TurnFailureReason(StrEnum):
    """The reasons a turn can end without a reply."""

    BACKEND_ERROR = "backend_error"
    TOOL_ERROR = "tool_error"
    SESSION_NOT_FOUND = "session_not_found"
    MAX_STEPS_EXCEEDED = "max_steps_exceeded"
    SESSION_CONFLICT = "session_conflict"
    STORAGE_ERROR = "storage_error"
    EVENT_LIMIT_EXCEEDED = "event_limit_exceeded"
    REPETITION_DETECTED = "repetition_detected"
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
    author: Author


@dataclass(frozen=True, slots=True)
class ModelRequested:
    step: int
    message_count: int
    author: Author
    participant_id: str | None = None


@dataclass(frozen=True, slots=True)
class ModelDelta:
    step: int
    text: str
    author: Author
    part: str = "text"
    participant_id: str | None = None


@dataclass(frozen=True, slots=True)
class ModelResponded:
    step: int
    completion: Completion
    duration_ms: int
    message: Message

    @property
    def author(self) -> Author | None:
        return self.message.author

    @property
    def participant_id(self) -> str | None:
        return self.message.participant_id


@dataclass(frozen=True, slots=True)
class ModelInterrupted:
    """Repetition stopped generation before the model finished.

    ``message`` is the uncommitted partial assistant message: the consumer
    persists it at ``expected_count`` (the guarded append position) so a
    runtime can commit it together with the turn outcome. The loop ends the
    turn with ``TurnFailed(REPETITION_DETECTED)`` immediately afterwards.
    """

    step: int
    message: AssistantMessage
    expected_count: int

    @property
    def author(self) -> Author | None:
        return self.message.author

    @property
    def participant_id(self) -> str | None:
        return self.message.participant_id

    @property
    def interruption(self) -> Interruption | None:
        generation = self.message.generation
        return generation.interruption if generation is not None else None


@dataclass(frozen=True, slots=True)
class ToolCalled:
    call: ToolCall
    author: Author
    tool_author: Author | None = None
    participant_id: str | None = None


@dataclass(frozen=True, slots=True)
class ToolReturned:
    result: ToolResult
    message: Message

    @property
    def author(self) -> Author | None:
        return self.message.author

    @property
    def participant_id(self) -> str | None:
        return self.message.participant_id


@dataclass(frozen=True, slots=True)
class TurnFinished:
    message: Message


@dataclass(frozen=True, slots=True)
class TurnFailed:
    reason: TurnFailureReason
    detail: str
    error_kind: BackendErrorKind | None = None
    source: Author | None = None


@dataclass(frozen=True, slots=True)
class TurnSuspended:
    """A turn paused at a committed tool boundary waiting for user input.

    The turn stays running and its session reserved; the runner releases the
    task without emitting a terminal event. ``remaining_calls`` are the sibling
    tool calls that follow the suspended call in the same batch and must be
    completed in order when execution resumes.
    """

    turn_id: str
    session_id: str
    call_id: str
    request: UserInputRequest
    history_position: int
    steps_consumed: int
    max_steps: int
    remaining_calls: tuple[ToolCall, ...]


AgentEvent = (
    TurnStarted
    | MemoryRecalled
    | ModelRequested
    | ModelDelta
    | ModelResponded
    | ModelInterrupted
    | ToolCalled
    | ToolReturned
    | TurnFinished
    | TurnFailed
    | TurnSuspended
)
