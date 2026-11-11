"""SQLite session storage for the single-host MVP."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import aiosqlite
from aodev_core.domain import (
    AgentConfig,
    Message,
    Page,
    Session,
    SessionSummary,
    ToolCall,
)
from aodev_core.errors import (
    AmbiguousSessionId,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_core.protocols import Clock, IdGenerator
from aodev_core.runtime import SystemClock, Uuid4IdGenerator

SCHEMA_VERSION = 1

# Ordered migrations, one entry per schema version. A migration is applied when
# the database's PRAGMA user_version is below its version. Migrations run inside
# a single transaction at open.
MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS messages (
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            tool_calls TEXT NOT NULL,
            tool_call_id TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (session_id, seq),
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        """,
    ),
)


def _agent_to_json(agent: AgentConfig | None) -> str:
    if agent is None:
        return "{}"
    return json.dumps(
        {
            "id": agent.id,
            "name": agent.name,
            "system_prompt": agent.system_prompt,
            "max_steps": agent.max_steps,
            "backend_id": agent.backend_id,
        },
        ensure_ascii=False,
    )


def _agent_from_json(text: str) -> AgentConfig | None:
    if not text:
        return None
    data = json.loads(text)
    return AgentConfig(
        id=data["id"],
        name=data.get("name", ""),
        system_prompt=data.get("system_prompt", ""),
        max_steps=int(data.get("max_steps", 8)),
        backend_id=data.get("backend_id", "stub"),
    )


def _tool_calls_to_json(tool_calls: tuple[ToolCall, ...]) -> str:
    return json.dumps(
        [
            {"id": call.id, "name": call.name, "arguments": dict(call.arguments)}
            for call in tool_calls
        ],
        ensure_ascii=False,
    )


def _tool_calls_from_json(text: str | None) -> tuple[ToolCall, ...]:
    if not text:
        return ()
    data = json.loads(text)
    return tuple(
        ToolCall(id=item["id"], name=item["name"], arguments=item.get("arguments", {}))
        for item in data
    )


def _parse_cursor(cursor: str) -> tuple[str, str]:
    """Parse an opaque cursor into (updated_at_iso, id)."""
    try:
        cursor_updated, cursor_id = cursor.split("|", 1)
    except ValueError as exc:
        raise StorageError(f"invalid cursor: {cursor}") from exc
    # Validate the timestamp portion is parseable ISO 8601.
    datetime.fromisoformat(cursor_updated)
    return cursor_updated, cursor_id


class SqliteSessionStore:
    """Durable session storage backed by SQLite.

    Each operation opens its own connection, so no background worker thread is
    kept alive for the lifetime of the store.
    """

    def __init__(
        self,
        path: str | Path,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
    ) -> None:
        self._path = Path(path)
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        self._ensure_permissions()
        conn = await aiosqlite.connect(str(self._path))
        conn.row_factory = aiosqlite.Row
        try:
            await self._apply_settings(conn)
            await self._apply_migrations(conn)
            yield conn
        finally:
            await conn.close()

    def _ensure_permissions(self) -> None:
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True)
        os.chmod(parent, 0o700)
        created = not self._path.exists()
        if created:
            # Create the empty file with restrictive permissions before SQLite
            # opens it with the default umask.
            self._path.touch(mode=0o600)
        os.chmod(self._path, 0o600)

    async def _apply_settings(self, conn: aiosqlite.Connection) -> None:
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.execute("PRAGMA busy_timeout=5000")
        await conn.commit()

    async def _apply_migrations(self, conn: aiosqlite.Connection) -> None:
        cursor = await conn.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        user_version = int(row[0]) if row is not None else 0

        if user_version > SCHEMA_VERSION:
            raise StorageError(
                f"database schema version {user_version} is newer than this code understands "
                f"(max {SCHEMA_VERSION})"
            )

        for version, sql in MIGRATIONS:
            if version > user_version:
                # A migration may contain multiple statements; executescript runs
                # them all in one call.
                await conn.executescript(sql)
                await conn.execute(f"PRAGMA user_version = {version}")
                user_version = version

        await conn.commit()

    async def create(self, agent: AgentConfig, title: str | None = None) -> Session:
        async with self._connect() as conn:
            session_id = self._ids.new_id()
            now = self._clock.now().isoformat()
            agent_json = _agent_to_json(agent)
            agent_id = agent.id if agent is not None else ""
            title_value = title or ""
            await conn.execute(
                """
                INSERT INTO sessions (id, agent_id, agent, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, agent_id, agent_json, title_value, now, now),
            )
            await conn.commit()
            return Session(
                id=session_id,
                agent=agent,
                title=title_value,
                messages=(),
            )

    async def get(self, session_id: str) -> Session:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT id, agent, title FROM sessions WHERE id = ?", (session_id,)
            )
            row = await cursor.fetchone()
            if row is None:
                raise SessionNotFound(session_id)
            agent = _agent_from_json(row["agent"])
            cursor = await conn.execute(
                """
                SELECT seq, role, content, tool_calls, tool_call_id, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY seq
                """,
                (session_id,),
            )
            message_rows = await cursor.fetchall()
            messages = tuple(
                Message(
                    id=f"{session_id}-{row['seq']}",
                    role=row["role"],  # type: ignore[arg-type]
                    content=row["content"],
                    tool_calls=_tool_calls_from_json(row["tool_calls"]),
                    tool_call_id=row["tool_call_id"],
                )
                for row in message_rows
            )
            return Session(
                id=row["id"],
                agent=agent,
                title=row["title"],
                messages=messages,
            )

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> None:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    "SELECT COUNT(*) AS n FROM messages WHERE session_id = ?",
                    (session_id,),
                )
                row = await cursor.fetchone()
                current_count = int(row["n"]) if row is not None else 0
                if expected_count is not None and current_count != expected_count:
                    await conn.rollback()
                    raise SessionConflict(session_id, expected_count, current_count)
                # Verify the session exists.
                cursor = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
                if await cursor.fetchone() is None:
                    await conn.rollback()
                    raise SessionNotFound(session_id)
                now = self._clock.now().isoformat()
                cursor = await conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) AS m FROM messages WHERE session_id = ?",
                    (session_id,),
                )
                row = await cursor.fetchone()
                next_seq = int(row["m"]) if row is not None else 0
                for index, message in enumerate(messages, start=1):
                    await conn.execute(
                        """
                        INSERT INTO messages
                            (session_id, seq, role, content, tool_calls, tool_call_id, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            session_id,
                            next_seq + index,
                            message.role,
                            message.content,
                            _tool_calls_to_json(message.tool_calls),
                            message.tool_call_id,
                            now,
                        ),
                    )
                await conn.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
                )
                await conn.commit()
            except BaseException:
                await conn.rollback()
                raise

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
    ) -> Page[SessionSummary]:
        async with self._connect() as conn:
            conditions: list[str] = []
            params: list[str | int] = []
            if agent_id is not None:
                conditions.append("agent_id = ?")
                params.append(agent_id)
            if cursor is not None:
                cursor_updated, cursor_id = _parse_cursor(cursor)
                conditions.append("(updated_at < ? OR (updated_at = ? AND id < ?))")
                params.extend([cursor_updated, cursor_updated, cursor_id])
            query = """
                SELECT
                    s.id,
                    s.agent_id,
                    s.title,
                    s.created_at,
                    s.updated_at,
                    (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count
                FROM sessions s
            """
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY s.updated_at DESC, s.id DESC LIMIT ?"
            params.append(limit + 1)

            cursor_obj = await conn.execute(query, params)
            rows = await cursor_obj.fetchall()

            has_more = len(rows) > limit
            page_rows = rows[:limit]
            next_cursor: str | None = None
            if page_rows and has_more:
                last = page_rows[-1]
                next_cursor = f"{last['updated_at']}|{last['id']}"

            return Page(
                items=tuple(
                    SessionSummary(
                        id=row["id"],
                        agent_id=row["agent_id"],
                        title=row["title"],
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        message_count=int(row["message_count"]),
                    )
                    for row in page_rows
                ),
                cursor=next_cursor,
            )

    async def set_title(self, session_id: str, title: str) -> None:
        async with self._connect() as conn:
            cursor = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await cursor.fetchone() is None:
                raise SessionNotFound(session_id)
            now = self._clock.now().isoformat()
            await conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, session_id),
            )
            await conn.commit()

    async def delete(self, session_id: str) -> None:
        async with self._connect() as conn:
            cursor = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await cursor.fetchone() is None:
                raise SessionNotFound(session_id)
            await conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            await conn.commit()

    async def resolve_id(self, prefix: str) -> str:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT id FROM sessions WHERE id LIKE ? ORDER BY id",
                (prefix + "%",),
            )
            rows = await cursor.fetchall()
            matches = [row["id"] for row in rows if row["id"].startswith(prefix)]
            if not matches:
                raise SessionNotFound(prefix)
            if len(matches) > 1:
                raise AmbiguousSessionId(prefix, len(matches))
            return matches[0]

    async def schema_version(self) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute("PRAGMA user_version")
            row = await cursor.fetchone()
            return int(row[0]) if row is not None else 0

    async def count_sessions(self) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute("SELECT COUNT(*) AS n FROM sessions")
            row = await cursor.fetchone()
            return int(row["n"]) if row is not None else 0

    async def count_messages(self) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute("SELECT COUNT(*) AS n FROM messages")
            row = await cursor.fetchone()
            return int(row["n"]) if row is not None else 0

    async def aclose(self) -> None:
        # No persistent connection is held, so closing is a no-op. Kept idempotent
        # to satisfy the SessionStore protocol.
        return None
