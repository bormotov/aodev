"""Errors shared by the agent loop and its adapters."""

from __future__ import annotations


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
