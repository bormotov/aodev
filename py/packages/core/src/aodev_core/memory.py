"""Project context for shared memory."""

from collections.abc import Sequence
from dataclasses import replace

from aodev_core.domain import MemoryRecord, MemoryScope, Session
from aodev_core.protocols import Memory


async def remember_for_session(
    memory: Memory, record: MemoryRecord, *, session: Session | None = None
) -> None:
    """Store an entry with the project ID from the originating stored session."""
    project_id = session.project_id if session is not None else None
    await memory.remember(replace(record, project_id=project_id))


def scope_memory_matches(
    matches: Sequence[MemoryRecord],
    limit: int,
    *,
    project_id: str | None,
    scope: MemoryScope,
) -> Sequence[MemoryRecord]:
    """Apply project scope to matches in the adapter's existing order."""
    if project_id is None:
        return matches[:limit]
    if scope == MemoryScope.project:
        eligible = [record for record in matches if record.project_id in (project_id, None)]
        return eligible[:limit]

    project_matches = []
    other_matches = []
    for record in matches:
        if record.project_id == project_id:
            project_matches.append(record)
        else:
            other_matches.append(record)
    return (project_matches + other_matches)[:limit]
