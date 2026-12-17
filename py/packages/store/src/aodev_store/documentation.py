"""Read-only built-in documentation source backed by an in-memory FTS5 index.

The compiled artifact is language-neutral: ``manifest.json`` plus
``entries.jsonl``. This module loads it once at startup and never touches the
user memory database.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from unicodedata import normalize

from aodev_core.authors import memory_author
from aodev_core.domain import (
    DEFAULT_MEMORY_QUERY,
    DocumentationChunk,
    DocumentationManifest,
    MemoryAudience,
    MemoryOrigin,
    MemoryQuery,
    MemoryRecord,
    Page,
)
from aodev_core.errors import MemoryNotFound
from loguru import logger

SUPPORTED_FORMAT_VERSION = 1
_TERMS = re.compile(r"[^\W_]+")


class DocumentationArtifactError(RuntimeError):
    """The packaged documentation artifact is missing or malformed."""


def _parse_manifest(data: object) -> DocumentationManifest:
    if not isinstance(data, dict):
        raise DocumentationArtifactError("manifest is not an object")
    try:
        format_version = data["format_version"]
        source_revision = data["source_revision"]
        source_timestamp = data["source_timestamp"]
        content_hash = data["content_hash"]
        chunk_count = data["chunk_count"]
        chunk_counts = data["chunk_counts"]
        document_count = data["document_count"]
    except KeyError as exc:
        raise DocumentationArtifactError(f"manifest is missing {exc.args[0]}") from None
    if format_version != SUPPORTED_FORMAT_VERSION:
        raise DocumentationArtifactError("unsupported documentation format version")
    if not all(
        isinstance(value, str) and value
        for value in (source_revision, source_timestamp, content_hash)
    ):
        raise DocumentationArtifactError("manifest source metadata is invalid")
    if type(chunk_count) is not int or chunk_count < 0:
        raise DocumentationArtifactError("manifest chunk count is invalid")
    if type(document_count) is not int or document_count < 0:
        raise DocumentationArtifactError("manifest document count is invalid")
    if not isinstance(chunk_counts, dict):
        raise DocumentationArtifactError("manifest audience counts are invalid")
    normalized_counts: dict[str, int] = {}
    for key, value in chunk_counts.items():
        if not isinstance(key, str) or type(value) is not int or value < 0:
            raise DocumentationArtifactError("manifest audience counts are invalid")
        normalized_counts[key] = value
    return DocumentationManifest(
        format_version=format_version,
        source_revision=source_revision,
        source_timestamp=source_timestamp,
        content_hash=content_hash,
        chunk_count=chunk_count,
        chunk_counts=normalized_counts,
        document_count=document_count,
    )


def _parse_chunk(data: object) -> DocumentationChunk:
    if not isinstance(data, dict):
        raise DocumentationArtifactError("entry is not an object")
    try:
        audiences = tuple(MemoryAudience(item) for item in data["audiences"])
        return DocumentationChunk(
            id=data["id"],
            document=data["document"],
            title=data["title"],
            heading=data["heading"],
            order=data["order"],
            audiences=audiences,
            text=data["text"],
            content_hash=data["content_hash"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise DocumentationArtifactError(f"entry is invalid: {type(exc).__name__}") from None


class DocumentationSource:
    """Serve compiled documentation chunks from one in-memory FTS5 table."""

    author = memory_author("built-in-documentation")

    def __init__(
        self, chunks: Sequence[DocumentationChunk], manifest: DocumentationManifest
    ) -> None:
        self._chunks = tuple(chunks)
        self.manifest = manifest
        self._lock = threading.Lock()
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute(
            """
            CREATE TABLE docs (
                rowid INTEGER PRIMARY KEY,
                id TEXT NOT NULL UNIQUE,
                document TEXT NOT NULL,
                title TEXT NOT NULL,
                heading TEXT NOT NULL,
                ord INTEGER NOT NULL,
                audiences TEXT NOT NULL,
                text TEXT NOT NULL
            )
            """
        )
        self._db.execute("CREATE VIRTUAL TABLE docs_fts USING fts5(text)")
        rows = [
            (
                chunk.id,
                chunk.document,
                chunk.title,
                chunk.heading,
                chunk.order,
                f",{','.join(audience.value for audience in chunk.audiences)},",
                chunk.text,
            )
            for chunk in self._chunks
        ]
        self._db.executemany(
            "INSERT INTO docs (id, document, title, heading, ord, audiences, text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        self._db.executemany(
            "INSERT INTO docs_fts (rowid, text) VALUES (?, ?)",
            [(index + 1, chunk.text) for index, chunk in enumerate(self._chunks)],
        )
        self._db.commit()
        self._counts = {
            audience.value: sum(1 for chunk in self._chunks if audience in chunk.audiences)
            for audience in MemoryAudience
        }

    @property
    def available(self) -> bool:
        return True

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def counts_by_audience(self) -> Mapping[str, int]:
        return dict(self._counts)

    def statistics(self) -> dict[str, object]:
        return {
            "available": True,
            "total_chunks": len(self._chunks),
            "by_audience": dict(self._counts),
        }

    @classmethod
    def from_artifact(cls, directory: Path) -> DocumentationSource:
        manifest_path = directory / "manifest.json"
        entries_path = directory / "entries.jsonl"
        try:
            manifest_bytes = manifest_path.read_bytes()
            entries_bytes = entries_path.read_bytes()
        except OSError as exc:
            raise DocumentationArtifactError(
                f"artifact is unreadable: {type(exc).__name__}"
            ) from None
        try:
            manifest_data = json.loads(manifest_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DocumentationArtifactError(
                f"manifest is unreadable: {type(exc).__name__}"
            ) from None
        manifest = _parse_manifest(manifest_data)
        if hashlib.sha256(entries_bytes).hexdigest() != manifest.content_hash:
            raise DocumentationArtifactError("artifact content hash does not match")
        chunks: list[DocumentationChunk] = []
        try:
            text = entries_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentationArtifactError(
                f"entries are not valid UTF-8: {type(exc).__name__}"
            ) from None
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                chunks.append(_parse_chunk(json.loads(line)))
            except json.JSONDecodeError as exc:
                raise DocumentationArtifactError(
                    f"entry is unreadable: {type(exc).__name__}"
                ) from None
        if len(chunks) != manifest.chunk_count:
            raise DocumentationArtifactError("artifact chunk count does not match")
        return cls(chunks, manifest)

    def _record(self, row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=row["id"],
            text=row["text"],
            created_at=self.manifest.source_timestamp,
            updated_at=self.manifest.source_timestamp,
            origin=MemoryOrigin.built_in,
            audiences=tuple(
                MemoryAudience(item) for item in row["audiences"].strip(",").split(",") if item
            ),
            document=row["document"],
            heading=row["heading"],
        )

    @staticmethod
    def _audience_filter(query: MemoryQuery, alias: str) -> tuple[str, tuple[object, ...]]:
        if query.audience is None:
            return "", ()
        return f" AND instr({alias}.audiences, ?) > 0", (f",{query.audience.value},",)

    def _get(self, memory_id: str) -> MemoryRecord:
        with self._lock:
            row = self._db.execute("SELECT * FROM docs WHERE id = ?", (memory_id,)).fetchone()
        if row is None:
            raise MemoryNotFound(memory_id)
        return self._record(row)

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord:
        return await asyncio.to_thread(self._get, memory_id)

    def _list(self, limit: int, cursor: str | None, query: MemoryQuery) -> Page[MemoryRecord]:
        if limit < 1:
            raise ValueError("documentation list limit must be positive")
        filter_sql, params = self._audience_filter(query, "docs")
        boundary = ""
        boundary_params: tuple[object, ...] = ()
        if cursor is not None:
            try:
                document, order, memory_id = json.loads(cursor)
            except (ValueError, TypeError):
                raise ValueError("invalid documentation cursor") from None
            if (
                not isinstance(document, str)
                or type(order) is not int
                or not isinstance(memory_id, str)
                or not memory_id
            ):
                raise ValueError("invalid documentation cursor")
            boundary = " AND (document > ? OR (document = ? AND (ord > ? OR (ord = ? AND id > ?))))"
            boundary_params = (document, document, order, order, memory_id)
        try:
            with self._lock:
                rows = self._db.execute(
                    f"SELECT * FROM docs WHERE 1{filter_sql}{boundary} "
                    "ORDER BY document, ord, id LIMIT ?",
                    (*params, *boundary_params, limit + 1),
                ).fetchall()
        except sqlite3.Error as exc:
            raise ValueError("invalid documentation query") from exc
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = json.dumps(
                [last["document"], last["ord"], last["id"]], ensure_ascii=False
            )
        return Page(tuple(self._record(row) for row in rows[:limit]), next_cursor)

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]:
        return await asyncio.to_thread(self._list, limit, cursor, query)

    def _search(self, text: str, limit: int, query: MemoryQuery) -> Sequence[MemoryRecord]:
        if limit < 0:
            raise ValueError("documentation search limit cannot be negative")
        terms = dict.fromkeys(_TERMS.findall(normalize("NFC", text)))
        if not terms or limit == 0:
            return ()
        expression = " OR ".join(f'"{term}"' for term in terms)
        filter_sql, params = self._audience_filter(query, "docs")
        try:
            with self._lock:
                rows = self._db.execute(
                    f"""
                    SELECT docs.* FROM docs_fts
                    JOIN docs ON docs.rowid = docs_fts.rowid
                    WHERE docs_fts MATCH ?{filter_sql}
                    ORDER BY docs_fts.rank, docs.id LIMIT ?
                    """,
                    (expression, *params, limit),
                ).fetchall()
        except sqlite3.Error as exc:
            raise ValueError("invalid documentation query") from exc
        return tuple(self._record(row) for row in rows)

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Sequence[MemoryRecord]:
        return await asyncio.to_thread(self._search, text, limit, query)


def load_documentation(directory: Path) -> DocumentationSource | None:
    """Load the packaged artifact, degrading safely when it is unavailable."""
    try:
        return DocumentationSource.from_artifact(directory)
    except DocumentationArtifactError as exc:
        logger.warning(
            "built-in documentation unavailable reason={} detail={}",
            "artifact",
            str(exc),
        )
    except Exception as exc:  # noqa: BLE001 - startup must survive a broken artifact
        logger.warning(
            "built-in documentation unavailable reason={} detail={}",
            type(exc).__name__,
            type(exc).__name__,
        )
    return None
