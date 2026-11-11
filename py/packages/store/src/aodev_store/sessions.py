"""In-memory session storage for development and tests."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from aodev_core.domain import (
    AgentConfig,
    Message,
    Page,
    Session,
    SessionSummary,
)
from aodev_core.errors import (
    AmbiguousSessionId,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_core.protocols import Clock, IdGenerator
from aodev_core.runtime import SystemClock, Uuid4IdGenerator


@dataclass(frozen=True, slots=True)
class _Record:
    """Internal representation of a stored session."""

    id: str
    agent: AgentConfig | None
    title: str
    messages: tuple[Message, ...]
    created_at: datetime
    updated_at: datetime


class InMemorySessionStore:
    """Keeps sessions and their ordered history for the process lifetime."""

    def __init__(
        self,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
    ) -> None:
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()
        self._sessions: dict[str, _Record] = {}
        self._closed = False

    async def create(self, agent: AgentConfig, title: str | None = None) -> Session:
        if self._closed:
            raise StorageError("store is closed")
        session_id = self._ids.new_id()
        now = self._clock.now()
        record = _Record(
            id=session_id,
            agent=agent,
            title=title or "",
            messages=(),
            created_at=now,
            updated_at=now,
        )
        self._sessions[session_id] = record
        return Session(
            id=session_id,
            agent=agent,
            title=title or "",
            messages=(),
        )

    async def get(self, session_id: str) -> Session:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        return Session(
            id=record.id,
            agent=record.agent,
            title=record.title,
            messages=record.messages,
        )

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> None:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if expected_count is not None and len(record.messages) != expected_count:
            raise SessionConflict(session_id, expected_count, len(record.messages))
        now = self._clock.now()
        updated = _Record(
            id=record.id,
            agent=record.agent,
            title=record.title,
            messages=record.messages + tuple(messages),
            created_at=record.created_at,
            updated_at=now,
        )
        self._sessions[session_id] = updated

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
    ) -> Page[SessionSummary]:
        records = [
            record
            for record in self._sessions.values()
            if agent_id is None or (record.agent is not None and record.agent.id == agent_id)
        ]
        records.sort(key=lambda record: (record.updated_at, record.id), reverse=True)

        start = 0
        if cursor is not None:
            try:
                cursor_updated, cursor_id = cursor.split("|", 1)
                cursor_dt = datetime.fromisoformat(cursor_updated)
            except (ValueError, IndexError) as exc:
                raise StorageError(f"invalid cursor: {cursor}") from exc
            # Records are sorted newest-first, so skip every record that is
            # newer than or equal to the cursor (already returned on a previous
            # page) and start at the first older record.
            while start < len(records):
                record = records[start]
                if (record.updated_at, record.id) >= (cursor_dt, cursor_id):
                    start += 1
                else:
                    break

        page = records[start : start + limit]
        has_more = start + limit < len(records)
        next_cursor: str | None = None
        if page:
            last = page[-1]
            next_cursor = f"{last.updated_at.isoformat()}|{last.id}"
            if not has_more:
                next_cursor = None

        return Page(
            items=tuple(
                SessionSummary(
                    id=record.id,
                    agent_id=record.agent.id if record.agent is not None else "",
                    title=record.title,
                    created_at=record.created_at.isoformat(),
                    updated_at=record.updated_at.isoformat(),
                    message_count=len(record.messages),
                )
                for record in page
            ),
            cursor=next_cursor,
        )

    async def set_title(self, session_id: str, title: str) -> None:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        now = self._clock.now()
        updated = _Record(
            id=record.id,
            agent=record.agent,
            title=title,
            messages=record.messages,
            created_at=record.created_at,
            updated_at=now,
        )
        self._sessions[session_id] = updated

    async def delete(self, session_id: str) -> None:
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        del self._sessions[session_id]

    async def resolve_id(self, prefix: str) -> str:
        matches = [session_id for session_id in self._sessions if session_id.startswith(prefix)]
        if not matches:
            raise SessionNotFound(prefix)
        if len(matches) > 1:
            raise AmbiguousSessionId(prefix, len(matches))
        return matches[0]

    async def aclose(self) -> None:
        self._closed = True
