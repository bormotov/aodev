"""Errors shared by the agent loop and its adapters."""

from __future__ import annotations

from enum import StrEnum


class BackendErrorKind(StrEnum):
    """The machine-readable reason an inference backend call failed."""

    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    MODEL_NOT_FOUND = "model_not_found"
    REJECTED = "rejected"
    SERVER_ERROR = "server_error"
    BAD_RESPONSE = "bad_response"
    LOAD_FAILED = "load_failed"
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"


class BackendError(RuntimeError):
    """A classified inference backend failure.

    ``str(error)`` is the human-readable detail; the kind is never parsed from
    that text.
    """

    def __init__(
        self,
        kind: BackendErrorKind,
        detail: str,
        status_code: int | None = None,
    ) -> None:
        self.kind = kind
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class SessionNotFound(LookupError):
    """Raised when a session store does not know the requested session."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        super().__init__(f"session not found: {session_id}")


class ToolNotFound(LookupError):
    """Raised when a tool registry does not know the requested tool."""

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"tool not found: {name}")
