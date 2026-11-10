"""In-memory session storage for development and tests."""

from __future__ import annotations

from collections.abc import Sequence

from aodev_core.domain import Message, Session
from aodev_core.errors import SessionNotFound


class InMemorySessionStore:
    """Keeps sessions and their ordered history for the process lifetime."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    async def create(self, session_id: str) -> Session:
        session = Session(id=session_id)
        self._sessions[session_id] = session
        return session

    async def get(self, session_id: str) -> Session:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionNotFound(session_id) from None

    async def append(self, session_id: str, messages: Sequence[Message]) -> Session:
        session = await self.get(session_id)
        updated = Session(id=session.id, messages=session.messages + tuple(messages))
        self._sessions[session_id] = updated
        return updated
