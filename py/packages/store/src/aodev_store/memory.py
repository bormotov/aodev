"""Deterministic memory stub for tests and non-persistent runtimes."""

from collections.abc import Sequence

from aodev_core.authors import memory_author
from aodev_core.domain import (
    DEFAULT_MEMORY_QUERY,
    MemoryContext,
    MemoryInput,
    MemoryPatch,
    MemoryQuery,
    MemoryRecord,
    MemoryScopeKind,
    Page,
)
from aodev_core.errors import MemoryNotFound
from aodev_core.memory import ContextualMemoryCounts
from aodev_core.runtime import SystemClock, Uuid4IdGenerator

STUB_TIMESTAMP = "1970-01-01T00:00:00+00:00"


class StubMemory:
    """Echo searches and discard writes without doing I/O."""

    author = memory_author("stub-memory")

    async def add(self, entry: MemoryInput) -> MemoryRecord:
        now = SystemClock().now().isoformat()
        return MemoryRecord(
            Uuid4IdGenerator().new_id(),
            entry.text,
            now,
            now,
            scope=entry.scope,
            source=entry.source,
            metadata=entry.metadata,
        )

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord:
        raise MemoryNotFound(memory_id)

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Sequence[MemoryRecord]:
        return (
            MemoryRecord(
                id="stub-memory-1",
                text=f"[stub-memory] recalled query={text!r} with limit={limit}",
                created_at=STUB_TIMESTAMP,
                updated_at=STUB_TIMESTAMP,
            ),
        )

    async def update(self, memory_id: str, patch: MemoryPatch) -> MemoryRecord:
        raise MemoryNotFound(memory_id)

    async def delete(self, memory_id: str, *, query: MemoryQuery | None = None) -> None:
        raise MemoryNotFound(memory_id)

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]:
        return Page(items=())

    async def contextual_counts(self, context: MemoryContext) -> ContextualMemoryCounts:
        return ContextualMemoryCounts(
            total=0,
            by_scope={kind.value: 0 for kind in MemoryScopeKind},
        )
