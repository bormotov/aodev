"""SQLite session storage for the single-host MVP."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import aiosqlite
from aodev_core.authors import (
    agent_author,
    builtin_tool_author,
    local_human_author,
    unknown_author,
)
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Author,
    Message,
    Page,
    Session,
    SessionSummary,
    SystemMessage,
    ToolCall,
    Turn,
)
from aodev_core.errors import (
    AmbiguousSessionId,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_core.protocols import Clock, IdGenerator
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from loguru import logger

from aodev_store.message_codec import (
    author_to_json,
    generation_to_json,
    parts_to_json,
    row_to_message,
    stored_message,
)

SCHEMA_VERSION = 5

# The schema version that added message authors. Databases below it are
# backfilled with an author identity when they are upgraded.
AUTHOR_SCHEMA_VERSION = 4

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
    (
        2,
        """
        ALTER TABLE messages ADD COLUMN id TEXT;
        UPDATE messages SET id = session_id || '-' || seq WHERE id IS NULL;
        CREATE TABLE IF NOT EXISTS turns (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            error_kind TEXT,
            detail TEXT,
            backend_id TEXT,
            input_message_id TEXT,
            started_at TEXT,
            finished_at TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS turns_one_running
            ON turns(session_id) WHERE status = 'running';
        """,
    ),
    (
        3,
        """
        CREATE TABLE messages_new (
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            role TEXT NOT NULL,
            content_json TEXT NOT NULL,
            tool_calls TEXT NOT NULL,
            tool_call_id TEXT,
            created_at TEXT NOT NULL,
            id TEXT,
            generation_json TEXT,
            PRIMARY KEY (session_id, seq),
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        INSERT INTO messages_new
            (session_id, seq, role, content_json, tool_calls, tool_call_id, created_at, id)
        SELECT session_id, seq,
            CASE WHEN role NOT IN ('user', 'assistant', 'tool') OR
                (role = 'tool' AND (tool_call_id IS NULL OR tool_call_id = ''))
                THEN 'user' ELSE role END,
            json_array(json_object('type', 'text', 'text', content)),
            CASE WHEN role = 'assistant' THEN tool_calls ELSE '[]' END,
            CASE WHEN role = 'tool' AND tool_call_id IS NOT NULL AND tool_call_id != ''
                THEN tool_call_id ELSE NULL END,
            created_at, id
        FROM messages;
        DROP TABLE messages;
        ALTER TABLE messages_new RENAME TO messages;
        """,
    ),
    (
        4,
        """
        ALTER TABLE messages ADD COLUMN author_json TEXT;
        """,
    ),
    (
        5,
        """
        ALTER TABLE turns ADD COLUMN source_kind TEXT;
        ALTER TABLE turns ADD COLUMN source_id TEXT;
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


def _agent_from_json(text: str | None) -> AgentConfig | None:
    if not text:
        return None
    data = json.loads(text)
    agent_id = data.get("id")
    if not isinstance(agent_id, str) or not agent_id:
        # A snapshot without a usable id identifies no agent, so legacy history
        # that carries one cannot name an author.
        return None
    try:
        max_steps = int(data.get("max_steps", 8))
    except (TypeError, ValueError):
        max_steps = 8
    return AgentConfig(
        id=agent_id,
        name=data.get("name", ""),
        system_prompt=data.get("system_prompt", ""),
        max_steps=max_steps,
        backend_id=data.get("backend_id", "stub"),
    )


def _stored_agent_id(text: str | None) -> str | None:
    """Read the agent id from a stored agent snapshot, if it is recoverable."""
    agent = _agent_from_json(text)
    return agent.id if agent is not None else None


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

    @property
    def db_path(self) -> Path:
        """The session database file path."""
        return self._path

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
        await conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = await conn.execute("PRAGMA user_version")
            row = await cursor.fetchone()
            user_version = int(row[0]) if row is not None else 0
            if user_version > SCHEMA_VERSION:
                raise StorageError(
                    f"database schema version {user_version} is newer than this code understands "
                    f"(max {SCHEMA_VERSION})"
                )
            starting_version = user_version
            if 0 < user_version < SCHEMA_VERSION:
                await self._backup_before_migration(user_version)
            for version, sql in MIGRATIONS:
                if version > user_version:
                    if version == 3:
                        count_cursor = await conn.execute(
                            "SELECT COUNT(*) FROM messages "
                            "WHERE role NOT IN ('user', 'assistant', 'tool') "
                            "OR (role = 'tool' AND (tool_call_id IS NULL OR tool_call_id = '')) "
                            "OR (role != 'assistant' AND json_array_length(tool_calls) > 0) "
                            "OR (role != 'tool' AND tool_call_id IS NOT NULL)"
                        )
                        count = (await count_cursor.fetchone())[0]
                        if count:
                            logger.warning(
                                "legacy message migration converts {} incompatible rows", count
                            )
                    for statement in sql.split(";"):
                        if statement.strip():
                            await conn.execute(statement)
                    await conn.execute(f"PRAGMA user_version = {version}")
                    user_version = version
            if starting_version < AUTHOR_SCHEMA_VERSION <= user_version:
                # The author backfill runs in the same transaction as the
                # migration that added the column, after the typed content
                # conversion, so a failure leaves the original schema intact.
                await self._backfill_authors(conn)
            await conn.commit()
        except BaseException:
            await conn.rollback()
            raise

    async def _backfill_authors(self, conn: aiosqlite.Connection) -> None:
        """Assign an author to every message stored before the author schema.

        User messages identify the implicit local human. Assistant messages
        identify the session's stored agent when it is recoverable. A tool
        result identifies the tool named in the nearest preceding matching
        assistant call. Anything that cannot be recovered keeps its data and
        carries a reserved identity marking its original author as unknown.
        """

        agent_ids: dict[str, str | None] = {}
        sessions = await conn.execute("SELECT id, agent FROM sessions")
        for row in await sessions.fetchall():
            agent_ids[row["id"]] = _stored_agent_id(row["agent"])

        cursor = await conn.execute(
            "SELECT session_id, seq, role, tool_calls, tool_call_id FROM messages "
            "ORDER BY session_id, seq"
        )
        rows = await cursor.fetchall()

        # Call names seen so far in the current session, so a tool result
        # resolves against the nearest preceding matching assistant call.
        calls: dict[str, str] = {}
        current_session: str | None = None
        backfilled = 0
        for row in rows:
            if row["session_id"] != current_session:
                current_session = row["session_id"]
                calls = {}
            role = row["role"]
            if role == "assistant":
                for call in json.loads(row["tool_calls"] or "[]"):
                    calls[call["id"]] = call["name"]
            author = self._legacy_author(
                role=role,
                agent_id=agent_ids.get(row["session_id"]),
                call_name=calls.get(row["tool_call_id"]) if role == "tool" else None,
            )
            await conn.execute(
                "UPDATE messages SET author_json = ? WHERE session_id = ? AND seq = ?",
                (author_to_json(author), row["session_id"], row["seq"]),
            )
            backfilled += 1
        if backfilled:
            logger.info("backfilled authors for {} legacy messages", backfilled)

    @staticmethod
    def _legacy_author(
        *,
        role: str,
        agent_id: str | None,
        call_name: str | None,
    ) -> Author:
        """Resolve the author of a legacy message from what history supports."""
        if role == "user":
            return local_human_author()
        if role == "assistant":
            if agent_id:
                return agent_author(agent_id)
            return unknown_author("assistant")
        if role == "tool":
            if call_name:
                return builtin_tool_author(call_name)
            return unknown_author("tool")
        return unknown_author(role)

    async def _backup_before_migration(self, version: int) -> None:
        backup = self._path.with_name(f"{self._path.name}.bak-{version}")
        created = False
        try:
            fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            created = True
            os.close(fd)
            async with aiosqlite.connect(str(self._path)) as source:
                async with aiosqlite.connect(str(backup)) as destination:
                    await source.backup(destination)
                    row = await (await destination.execute("PRAGMA integrity_check")).fetchone()
                    current = await (await destination.execute("PRAGMA user_version")).fetchone()
                    if row is None or row[0] != "ok" or current is None or current[0] != version:
                        raise StorageError("pre-migration backup verification failed")
        except Exception as exc:
            if created:
                backup.unlink(missing_ok=True)
            raise StorageError(f"cannot create pre-migration backup: {exc}") from exc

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
                created_at=now,
                updated_at=now,
            )

    async def get(self, session_id: str) -> Session:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT id, agent, title, created_at, updated_at FROM sessions WHERE id = ?",
                (session_id,),
            )
            row = await cursor.fetchone()
            if row is None:
                raise SessionNotFound(session_id)
            agent = _agent_from_json(row["agent"])
            cursor = await conn.execute(
                """
                SELECT id, seq, role, content_json, generation_json, tool_calls,
                       tool_call_id, created_at, author_json
                FROM messages
                WHERE session_id = ?
                ORDER BY seq
                """,
                (session_id,),
            )
            message_rows = await cursor.fetchall()
            messages = tuple(row_to_message(row) for row in message_rows)
            return Session(
                id=row["id"],
                agent=agent,
                title=row["title"],
                messages=messages,
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> Sequence[Message]:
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
                stored: list[Message] = []
                for index, message in enumerate(messages, start=1):
                    if isinstance(message, SystemMessage):
                        raise ValueError("system messages cannot be stored in sessions")
                    seq = next_seq + index
                    await conn.execute(
                        """
                        INSERT INTO messages
                            (session_id, seq, id, role, content_json, tool_calls,
                             tool_call_id, created_at, generation_json, author_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            session_id,
                            seq,
                            message.id,
                            message.role,
                            parts_to_json(message),
                            _tool_calls_to_json(
                                message.tool_calls if isinstance(message, AssistantMessage) else ()
                            ),
                            message.tool_call_id if message.role == "tool" else None,
                            message.created_at or now,
                            generation_to_json(message),
                            author_to_json(message.author),
                        ),
                    )
                    stored.append(stored_message(message, now))
                await conn.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
                )
                await conn.commit()
                return stored
            except BaseException:
                await conn.rollback()
                raise

    async def list_messages(
        self,
        session_id: str,
        limit: int,
        cursor: str | None = None,
    ) -> Page[Message]:
        async with self._connect() as conn:
            # Verify the session exists.
            check = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await check.fetchone() is None:
                raise SessionNotFound(session_id)
            params: list = [session_id]
            sql = (
                "SELECT id, seq, role, content_json, generation_json, tool_calls, "
                "tool_call_id, created_at, author_json "
                "FROM messages WHERE session_id = ?"
            )
            if cursor is not None:
                sql += " AND seq > ?"
                params.append(int(cursor))
            sql += " ORDER BY seq LIMIT ?"
            params.append(limit + 1)
            cur = await conn.execute(sql, params)
            rows = await cur.fetchall()
        messages = tuple(row_to_message(row) for row in rows[:limit])
        next_cursor: str | None = None
        if len(rows) > limit and rows:
            next_cursor = str(rows[limit - 1]["seq"])
        return Page(items=messages, cursor=next_cursor)

    # -- TurnStore ---------------------------------------------------------

    async def create_turn(self, turn: Turn) -> None:
        source = turn.source if turn.status == "failed" else None
        async with self._connect() as conn:
            try:
                await conn.execute(
                    """
                    INSERT INTO turns
                        (id, session_id, status, reason, error_kind, detail,
                         backend_id, input_message_id, started_at, finished_at,
                         source_kind, source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        turn.id,
                        turn.session_id,
                        turn.status,
                        turn.reason,
                        turn.error_kind,
                        turn.detail,
                        turn.backend_id,
                        turn.input_message_id,
                        turn.started_at,
                        turn.finished_at,
                        source.kind if source else None,
                        source.id if source else None,
                    ),
                )
                await conn.commit()
            except aiosqlite.IntegrityError as exc:
                await conn.rollback()
                # The partial unique index turns_one_running rejects a second
                # running turn for the same session.
                raise SessionConflict(turn.session_id, 1, 1) from exc

    async def finish_turn(
        self,
        turn_id: str,
        *,
        status: str,
        reason: str | None = None,
        error_kind: str | None = None,
        detail: str | None = None,
        finished_at: str | None = None,
        source: Author | None = None,
    ) -> bool:
        source = source if status == "failed" else None
        async with self._connect() as conn:
            cursor = await conn.execute(
                """
                UPDATE turns
                SET status = ?, reason = ?, error_kind = ?, detail = ?,
                    finished_at = ?, source_kind = ?, source_id = ?
                WHERE id = ? AND status = 'running'
                """,
                (
                    status,
                    reason,
                    error_kind,
                    detail,
                    finished_at,
                    source.kind if source else None,
                    source.id if source else None,
                    turn_id,
                ),
            )
            await conn.commit()
            return cursor.rowcount > 0

    async def get_turn(self, turn_id: str) -> Turn | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                """
                SELECT id, session_id, status, reason, error_kind, detail,
                       backend_id, input_message_id, started_at, finished_at, source_kind, source_id
                FROM turns WHERE id = ?
                """,
                (turn_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_turn(row)

    async def active_turn_for_session(self, session_id: str) -> Turn | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                """
                SELECT id, session_id, status, reason, error_kind, detail,
                       backend_id, input_message_id, started_at, finished_at, source_kind, source_id
                FROM turns WHERE session_id = ? AND status = 'running'
                """,
                (session_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_turn(row)

    async def mark_orphans(
        self,
        *,
        reason: str,
        detail: str,
        finished_at: str,
        source: Author,
    ) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute(
                """
                UPDATE turns
                SET status = 'failed', reason = ?, detail = ?, finished_at = ?,
                    source_kind = ?, source_id = ?
                WHERE status = 'running'
                """,
                (reason, detail, finished_at, source.kind, source.id),
            )
            await conn.commit()
            return cursor.rowcount or 0

    @staticmethod
    def _row_to_turn(row) -> Turn:
        kind, producer_id = row["source_kind"], row["source_id"]
        return Turn(
            id=row["id"],
            session_id=row["session_id"],
            status=row["status"],  # type: ignore[arg-type]
            reason=row["reason"],
            error_kind=row["error_kind"],
            detail=row["detail"],
            backend_id=row["backend_id"],
            input_message_id=row["input_message_id"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            source=Author(kind=kind, id=producer_id)
            if row["status"] == "failed" and kind is not None and producer_id is not None
            else None,
        )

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
