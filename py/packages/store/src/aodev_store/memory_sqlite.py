"""SQLite and FTS5 implementation of the shared memory contract."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import normalize

import aiosqlite
from aodev_core.authors import memory_author
from aodev_core.domain import (
    DEFAULT_MEMORY_QUERY,
    MemoryAddResult,
    MemoryContext,
    MemoryInput,
    MemoryMode,
    MemoryPatch,
    MemoryQuery,
    MemoryRecord,
    MemoryScope,
    MemoryScopeKind,
    MemorySource,
    Page,
    SaveCoverage,
)
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import MemoryNotFound, StorageError
from aodev_core.memory import ContextualMemoryCounts
from aodev_core.protocols import Clock, IdGenerator
from aodev_core.runtime import SystemClock, Uuid4IdGenerator

SCHEMA_VERSION = 4
_INITIAL_SCHEMA = (
    """
    CREATE TABLE memory_entries (
        rowid INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        text TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope_kind TEXT NOT NULL CHECK (
            scope_kind IN ('system', 'workspace', 'project', 'agent', 'user')
        ),
        binding_id TEXT CHECK (
            (scope_kind = 'system' AND binding_id IS NULL)
            OR (scope_kind <> 'system' AND binding_id IS NOT NULL AND binding_id <> '')
        ),
        source_agent_id TEXT,
        source_session_id TEXT,
        metadata TEXT NOT NULL,
        deleted_at TEXT
    )
    """,
    "CREATE INDEX memory_entry_order ON memory_entries(updated_at DESC, id)",
    "CREATE VIRTUAL TABLE memory_fts USING fts5(text, content='memory_entries')",
    """
    CREATE TRIGGER memory_fts_insert AFTER INSERT ON memory_entries BEGIN
        INSERT INTO memory_fts(rowid, text) VALUES (new.rowid, new.text);
    END
    """,
    """
    CREATE TRIGGER memory_fts_update AFTER UPDATE OF text ON memory_entries
    WHEN old.text IS NOT new.text BEGIN
        INSERT INTO memory_fts(memory_fts, rowid, text) VALUES ('delete', old.rowid, old.text);
        INSERT INTO memory_fts(rowid, text) VALUES (new.rowid, new.text);
    END
    """,
)
_ADD_PROVENANCE = (
    "ALTER TABLE memory_entries ADD COLUMN source_workspace_id TEXT",
    "ALTER TABLE memory_entries ADD COLUMN source_project_id TEXT",
    "ALTER TABLE memory_entries ADD COLUMN source_user_id TEXT",
)
_ADD_SAVE_COVERAGE = (
    """
    CREATE TABLE memory_save_receipts (
        receipt_key TEXT PRIMARY KEY NOT NULL,
        session_id TEXT NOT NULL,
        operation_id TEXT,
        from_position INTEGER NOT NULL CHECK (from_position >= 0),
        through_position INTEGER NOT NULL CHECK (through_position >= from_position),
        recorded_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX memory_save_receipts_session ON memory_save_receipts(session_id, from_position)",
)
_ADD_CREATION_SOURCE = (
    "ALTER TABLE memory_entries ADD COLUMN source_turn_id TEXT",
    "ALTER TABLE memory_entries ADD COLUMN source_backend_id TEXT",
    "ALTER TABLE memory_entries ADD COLUMN source_model TEXT",
    "ALTER TABLE memory_entries ADD COLUMN source_method TEXT",
)

_CONTEXT_GROUP = """
    CASE
        WHEN m.scope_kind = 'project' AND m.binding_id = ? THEN 0
        WHEN (m.scope_kind = 'workspace' AND m.binding_id = ?)
          OR (m.scope_kind = 'agent' AND m.binding_id = ?)
          OR (m.scope_kind = 'user' AND m.binding_id = ?) THEN 1
        ELSE 2
    END
"""
_TERMS = re.compile(r"[^\W_]+")


def _context_ids(context: MemoryContext) -> tuple[str | None, ...]:
    return context.project_id, context.workspace_id, context.agent_id, context.user_id


def _visibility(query: MemoryQuery) -> tuple[str, tuple[str | None, ...]]:
    conditions = ["1"]
    params = ()
    if not query.include_deleted:
        conditions.append("m.deleted_at IS NULL")
    if query.exact_scope is not None:
        conditions.append("m.scope_kind = ? AND m.binding_id = ?")
        params = (query.exact_scope.kind.value, query.exact_scope.binding_id)
    elif query.mode == MemoryMode.relevant:
        conditions.append(f"(m.scope_kind = 'system' OR ({_CONTEXT_GROUP}) < 2)")
        params = _context_ids(query.context)
    return " AND ".join(conditions), params


def _record(row: aiosqlite.Row) -> MemoryRecord:
    return MemoryRecord(
        id=row["id"],
        text=row["text"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        scope=MemoryScope(MemoryScopeKind(row["scope_kind"]), row["binding_id"]),
        source=MemorySource(
            agent_id=row["source_agent_id"],
            session_id=row["source_session_id"],
            workspace_id=row["source_workspace_id"],
            project_id=row["source_project_id"],
            user_id=row["source_user_id"],
            turn_id=row["source_turn_id"],
            backend_id=row["source_backend_id"],
            model=row["source_model"],
            method=row["source_method"],
        ),
        metadata=json.loads(row["metadata"]),
        deleted_at=row["deleted_at"],
    )


def _parse_cursor(cursor: str) -> tuple[int, str, str]:
    value = json.loads(cursor)
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("invalid memory cursor")
    group, timestamp, memory_id = value
    if (
        type(group) is not int
        or group not in (0, 1, 2)
        or not isinstance(timestamp, str)
        or not isinstance(memory_id, str)
        or not memory_id
    ):
        raise ValueError("invalid memory cursor")
    datetime.fromisoformat(timestamp)
    return group, timestamp, memory_id


class SqliteMemoryStore:
    """Keep records and their index in one database, with per-operation connections."""

    author = memory_author("sqlite-memory")
    supports_exact_scope_filter = True

    def __init__(
        self,
        path: Path,
        *,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
    ) -> None:
        self._path = path
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()
        self._initialized = False
        self._setup_lock = asyncio.Lock()

    async def initialize(self) -> None:
        async with self._connect():
            pass

    def _timestamp(self) -> str:
        return self._clock.now().astimezone(UTC).isoformat(timespec="microseconds")

    def _prepare_file(self) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return
        os.close(fd)

    async def _initialize(self, conn: aiosqlite.Connection) -> None:
        await conn.execute("BEGIN IMMEDIATE")
        async with conn.execute("PRAGMA user_version") as cursor:
            row = await cursor.fetchone()
        original_version = row[0] if row is not None else 0
        version = original_version
        if version > SCHEMA_VERSION:
            raise StorageError(f"unsupported memory database schema version {version}")
        if version == 0:
            async with conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1") as cursor:
                if await cursor.fetchone() is not None:
                    raise StorageError("unrecognized memory database schema")
            for statement in _INITIAL_SCHEMA:
                await conn.execute(statement)
        if version == 1:
            await self._backup_v1(conn)
        if version < 2:
            for statement in _ADD_PROVENANCE:
                await conn.execute(statement)
            await conn.execute("PRAGMA user_version = 2")
            version = 2
        if original_version == 2:
            await self._backup_version(conn, 2)
        if version < 3:
            for statement in _ADD_SAVE_COVERAGE:
                await conn.execute(statement)
            await conn.execute("PRAGMA user_version = 3")
            version = 3
        if original_version == 3:
            await self._backup_version(conn, 3)
        if version < 4:
            for statement in _ADD_CREATION_SOURCE:
                await conn.execute(statement)
            await conn.execute("PRAGMA user_version = 4")
        # Access the virtual table on every adapter's first open to detect
        # missing FTS5 support even when the file was initialized elsewhere.
        await conn.execute("SELECT rowid FROM memory_fts LIMIT 0")
        await conn.commit()

    async def _backup_v1(self, conn: aiosqlite.Connection) -> None:
        backup = self._path.with_name(f"{self._path.name}.bak-1")
        if backup.exists():
            async with aiosqlite.connect(backup.resolve().as_uri() + "?mode=ro", uri=True) as copy:
                await self._verify_v1_backup(copy)
                # An existing backup can be reused after an interrupted migration
                # only while it still describes the database about to be upgraded.
                sql = "SELECT * FROM memory_entries ORDER BY rowid"
                async with conn.execute(sql) as live, copy.execute(sql) as saved:
                    while rows := await live.fetchmany(128):
                        if list(map(tuple, rows)) != await saved.fetchmany(128):
                            raise StorageError("pre-migration memory backup differs from the store")
                    if await saved.fetchone() is not None:
                        raise StorageError("pre-migration memory backup differs from the store")
            return

        # The writer lock on conn keeps the committed source stable throughout
        # the backup. A second connection can read that snapshot under WAL.
        with NamedTemporaryFile(dir=backup.parent, prefix=f".{backup.name}.") as temp:
            async with (
                aiosqlite.connect(self._path) as source,
                aiosqlite.connect(temp.name) as copy,
            ):
                await source.backup(copy)
                await self._verify_v1_backup(copy)
            os.link(temp.name, backup)

    async def _backup_version(self, conn: aiosqlite.Connection, version: int) -> None:
        backup = self._path.with_name(f"{self._path.name}.bak-{version}")
        if backup.exists():
            async with aiosqlite.connect(backup.resolve().as_uri() + "?mode=ro", uri=True) as copy:
                await self._verify_backup(copy, version)
            return
        # The writer lock on conn keeps the committed source stable while a
        # second connection copies that snapshot under WAL.
        with NamedTemporaryFile(dir=backup.parent, prefix=f".{backup.name}.") as temp:
            async with (
                aiosqlite.connect(self._path) as source,
                aiosqlite.connect(temp.name) as copy,
            ):
                await source.backup(copy)
                await self._verify_backup(copy, version)
            os.link(temp.name, backup)

    @staticmethod
    async def _verify_v1_backup(conn: aiosqlite.Connection) -> None:
        await SqliteMemoryStore._verify_backup(conn, 1)

    @staticmethod
    async def _verify_backup(conn: aiosqlite.Connection, version: int) -> None:
        integrity = await conn.execute_fetchall("PRAGMA integrity_check")
        current = await conn.execute_fetchall("PRAGMA user_version")
        if list(integrity) != [("ok",)] or list(current) != [(version,)]:
            raise StorageError("pre-migration memory backup verification failed")

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        try:
            if not self._initialized:
                await asyncio.to_thread(self._prepare_file)
            async with aiosqlite.connect(self._path, timeout=5.0) as conn:
                conn.row_factory = aiosqlite.Row
                if not self._initialized:
                    async with self._setup_lock:
                        if not self._initialized:
                            await self._initialize(conn)
                            self._initialized = True
                yield conn
        except StorageError as exc:
            report_server_error("storage", "memory_database", error=exc)
            raise
        except (OSError, sqlite3.Error) as exc:
            error = StorageError(f"could not access memory database: {exc}")
            report_server_error("storage", "memory_database", error=error)
            raise error from exc

    @asynccontextmanager
    async def _write(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            yield conn
            await conn.commit()

    async def add(self, entry: MemoryInput) -> MemoryRecord:
        """Compatibility insert for the v1 transport until the API cutover."""
        async with self._write() as conn:
            return await self._insert(conn, entry, self._timestamp())

    async def add_if_absent(self, entry: MemoryInput, *, timestamp: str) -> MemoryAddResult:
        async with self._write() as conn:
            async with conn.execute(
                """
                SELECT * FROM memory_entries
                WHERE deleted_at IS NULL AND scope_kind = ? AND binding_id IS ?
                    AND text COLLATE BINARY = ?
                ORDER BY created_at, id LIMIT 1
                """,
                (entry.scope.kind, entry.scope.binding_id, entry.text),
            ) as cursor:
                row = await cursor.fetchone()
            if row is not None:
                return MemoryAddResult(_record(row), created=False)
            return MemoryAddResult(await self._insert(conn, entry, timestamp), created=True)

    async def add_if_absent_with_coverage(
        self,
        entry: MemoryInput,
        *,
        timestamp: str,
        coverage: Sequence[SaveCoverage],
    ) -> MemoryAddResult:
        """Insert an entry and its receipts in the same transaction."""
        async with self._write() as conn:
            async with conn.execute(
                """
                SELECT * FROM memory_entries
                WHERE deleted_at IS NULL AND scope_kind = ? AND binding_id IS ?
                    AND text COLLATE BINARY = ?
                ORDER BY created_at, id LIMIT 1
                """,
                (entry.scope.kind, entry.scope.binding_id, entry.text),
            ) as cursor:
                row = await cursor.fetchone()
            result = (
                MemoryAddResult(_record(row), created=False)
                if row is not None
                else MemoryAddResult(await self._insert(conn, entry, timestamp), created=True)
            )
            for item in coverage:
                await self._insert_receipt(conn, item)
            return result

    async def record_save_coverage(self, coverage: SaveCoverage) -> None:
        async with self._write() as conn:
            await self._insert_receipt(conn, coverage)

    async def list_save_coverage(self, session_id: str) -> tuple[SaveCoverage, ...]:
        async with self._connect() as conn:
            async with conn.execute(
                """
                SELECT session_id, from_position, through_position, operation_id, recorded_at
                FROM memory_save_receipts
                WHERE session_id = ?
                ORDER BY from_position, through_position, recorded_at, receipt_key
                """,
                (session_id,),
            ) as cursor:
                rows = await cursor.fetchall()
        return tuple(
            SaveCoverage(
                row["session_id"],
                row["from_position"],
                row["through_position"],
                row["operation_id"],
                row["recorded_at"],
            )
            for row in rows
        )

    @staticmethod
    async def _insert_receipt(conn: aiosqlite.Connection, coverage: SaveCoverage) -> None:
        prefix = "compaction" if coverage.operation_id else "lifecycle"
        operation = coverage.operation_id or coverage.session_id
        key = f"{prefix}:{operation}:{coverage.from_position}:{coverage.through_position}"
        await conn.execute(
            """
            INSERT OR IGNORE INTO memory_save_receipts
                (receipt_key, session_id, operation_id, from_position, through_position,
                 recorded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                key,
                coverage.session_id,
                coverage.operation_id,
                coverage.from_position,
                coverage.through_position,
                coverage.recorded_at or SqliteMemoryStore._timestamp_for_receipt(),
            ),
        )

    @staticmethod
    def _timestamp_for_receipt() -> str:
        return datetime.now(UTC).isoformat(timespec="microseconds")

    async def _insert(
        self, conn: aiosqlite.Connection, entry: MemoryInput, timestamp: str
    ) -> MemoryRecord:
        async with conn.execute(
            """
            INSERT INTO memory_entries (
                id, text, created_at, updated_at, scope_kind, binding_id,
                source_agent_id, source_session_id, source_workspace_id, source_project_id,
                source_user_id, source_turn_id, source_backend_id, source_model,
                source_method, metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING *
            """,
            (
                self._ids.new_id(),
                entry.text,
                timestamp,
                timestamp,
                entry.scope.kind,
                entry.scope.binding_id,
                entry.source.agent_id,
                entry.source.session_id,
                entry.source.workspace_id,
                entry.source.project_id,
                entry.source.user_id,
                entry.source.turn_id,
                entry.source.backend_id,
                entry.source.model,
                entry.source.method.value if entry.source.method is not None else None,
                json.dumps(dict(entry.metadata), allow_nan=False, ensure_ascii=False),
            ),
        ) as cursor:
            row = await cursor.fetchone()
        assert row is not None
        return _record(row)

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord:
        predicate, params = _visibility(query)
        async with self._connect() as conn:
            async with conn.execute(
                f"SELECT m.* FROM memory_entries m WHERE m.id = ? AND {predicate}",
                (memory_id, *params),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            raise MemoryNotFound(memory_id)
        return _record(row)

    async def update(
        self,
        memory_id: str,
        patch: MemoryPatch,
        *,
        timestamp: str | None = None,
        query: MemoryQuery | None = None,
    ) -> MemoryRecord:
        predicate, params = _visibility(query) if query is not None else ("1", ())
        async with self._write() as conn:
            async with conn.execute(
                f"SELECT m.* FROM memory_entries m "
                f"WHERE m.id = ? AND m.deleted_at IS NULL AND {predicate}",
                (memory_id, *params),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise MemoryNotFound(memory_id)
            record = _record(row)
            updated = replace(
                record,
                text=record.text if patch.text is None else patch.text,
                scope=record.scope if patch.scope is None else patch.scope,
                metadata=record.metadata if patch.metadata is None else patch.metadata,
                updated_at=self._timestamp() if timestamp is None else timestamp,
            )
            async with conn.execute(
                """
                UPDATE memory_entries
                SET text = ?, scope_kind = ?, binding_id = ?, metadata = ?, updated_at = ?
                WHERE id = ?
                RETURNING *
                """,
                (
                    updated.text,
                    updated.scope.kind,
                    updated.scope.binding_id,
                    json.dumps(dict(updated.metadata), allow_nan=False, ensure_ascii=False),
                    updated.updated_at,
                    memory_id,
                ),
            ) as cursor:
                result = await cursor.fetchone()
            assert result is not None
            return _record(result)

    async def delete(self, memory_id: str, *, query: MemoryQuery | None = None) -> None:
        predicate, params = _visibility(query) if query is not None else ("1", ())
        async with self._write() as conn:
            async with conn.execute(
                f"""
                UPDATE memory_entries AS m SET deleted_at = COALESCE(deleted_at, ?)
                WHERE m.id = ? AND {predicate}
                RETURNING id
                """,
                (self._timestamp(), memory_id, *params),
            ) as cursor:
                if await cursor.fetchone() is None:
                    raise MemoryNotFound(memory_id)

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> tuple[MemoryRecord, ...]:
        if limit < 0:
            raise ValueError("memory search limit cannot be negative")
        terms = dict.fromkeys(_TERMS.findall(normalize("NFC", text)))
        if not terms or limit == 0:
            return ()
        # Terms contain only word characters, excluding underscores. Binding the
        # expression separately keeps operator syntax and raw input out of SQL.
        expression = " OR ".join(f'"{term}"' for term in terms)
        predicate, params = _visibility(query)
        priority = f"{_CONTEXT_GROUP}, " if query.mode == MemoryMode.all else ""
        ordering_params = _context_ids(query.context) if query.mode == MemoryMode.all else ()
        async with self._connect() as conn:
            async with conn.execute(
                f"""
                SELECT m.* FROM memory_fts
                JOIN memory_entries m ON m.rowid = memory_fts.rowid
                WHERE memory_fts MATCH ? AND {predicate}
                ORDER BY {priority} memory_fts.rank, m.id LIMIT ?
                """,
                (expression, *params, *ordering_params, limit),
            ) as cursor:
                return tuple(_record(row) for row in await cursor.fetchall())

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]:
        if limit < 1:
            raise ValueError("memory list limit must be positive")
        predicate, params = _visibility(query)
        priority = _CONTEXT_GROUP if query.mode == MemoryMode.all else "0"
        ordering_params = _context_ids(query.context) if query.mode == MemoryMode.all else ()
        boundary = ""
        boundary_params = ()
        if cursor is not None:
            group, timestamp, memory_id = _parse_cursor(cursor)
            boundary = """
                WHERE priority > ? OR (priority = ? AND (
                    updated_at < ? OR (updated_at = ? AND id > ?)
                ))
            """
            boundary_params = (group, group, timestamp, timestamp, memory_id)

        async with self._connect() as conn:
            async with conn.execute(
                f"""
                WITH eligible AS (
                    SELECT m.*, {priority} AS priority FROM memory_entries m WHERE {predicate}
                )
                SELECT * FROM eligible {boundary}
                ORDER BY priority, updated_at DESC, id LIMIT ?
                """,
                (*ordering_params, *params, *boundary_params, limit + 1),
            ) as rows_cursor:
                rows = await rows_cursor.fetchall()
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = json.dumps(
                [last["priority"], last["updated_at"], last["id"]], ensure_ascii=False
            )
        return Page(tuple(_record(row) for row in rows[:limit]), next_cursor)

    async def statistics(self) -> dict[str, object]:
        """Return entry aggregates from one SQLite read snapshot."""
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            async with conn.execute(
                """
                SELECT scope_kind,
                       COUNT(*) AS scope_count,
                       COALESCE(SUM(deleted_at IS NOT NULL), 0) AS deleted_count,
                       binding_id,
                       MAX(
                           MAX(created_at, updated_at, COALESCE(deleted_at, created_at))
                       ) AS last_write_at
                FROM memory_entries
                GROUP BY scope_kind, binding_id
                """
            ) as cursor:
                rows = await cursor.fetchall()
            await conn.commit()

        by_scope = {kind.value: 0 for kind in MemoryScopeKind}
        by_project: dict[str, int] = {}
        total_entries = deleted_entries = 0
        last_write_at = None
        for row in rows:
            by_scope[row["scope_kind"]] += row["scope_count"]
            total_entries += row["scope_count"]
            deleted_entries += row["deleted_count"]
            if row["last_write_at"] is not None and (
                last_write_at is None or row["last_write_at"] > last_write_at
            ):
                last_write_at = row["last_write_at"]
            if row["scope_kind"] == MemoryScopeKind.project and row["binding_id"] is not None:
                by_project[row["binding_id"]] = row["scope_count"]
        try:
            location = str(self._path.resolve())
            size = self._path.stat().st_size
        except OSError:
            location = None
            size = None
        return {
            "total_entries": total_entries,
            "deleted_entries": deleted_entries,
            "by_scope": by_scope,
            "by_project": by_project,
            "last_write_at": last_write_at,
            "storage_location": location,
            "storage_size_bytes": size,
        }

    async def contextual_counts(self, context: MemoryContext) -> ContextualMemoryCounts:
        """Count active entries visible under the contextual recall predicate."""
        query = MemoryQuery(context=context, mode=MemoryMode.relevant)
        predicate, params = _visibility(query)
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            async with conn.execute(
                f"""
                SELECT m.scope_kind, COUNT(*) AS scope_count
                FROM memory_entries m
                WHERE {predicate}
                GROUP BY m.scope_kind
                """,
                params,
            ) as cursor:
                rows = await cursor.fetchall()
            await conn.commit()
        counts = {kind.value: 0 for kind in MemoryScopeKind}
        for row in rows:
            counts[row["scope_kind"]] = row["scope_count"]
        return ContextualMemoryCounts(total=sum(counts.values()), by_scope=counts)
