"""In-memory memory stub for development and tests."""

from __future__ import annotations

from collections.abc import Sequence

from aodev_core.authors import memory_author
from aodev_core.domain import DEFAULT_MEMORY_SCOPE, MemoryRecord, MemoryScope


class StubMemory:
    """Recalls a single deterministic record describing the query and limit."""

    author = memory_author("stub-memory")

    async def recall(
        self,
        query: str,
        limit: int,
        *,
        project_id: str | None = None,
        scope: MemoryScope = DEFAULT_MEMORY_SCOPE,
    ) -> Sequence[MemoryRecord]:
        return (
            MemoryRecord(
                id="stub-memory-1",
                text=f"[stub-memory] recalled query={query!r} with limit={limit}",
            ),
        )

    async def remember(self, record: MemoryRecord) -> None:
        return None
