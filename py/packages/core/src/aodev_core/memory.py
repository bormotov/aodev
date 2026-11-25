"""Session defaults for writes to shared memory."""

from dataclasses import replace

from aodev_core.domain import (
    MemoryInput,
    MemoryRecord,
    MemoryScope,
    MemoryScopeKind,
    MemorySource,
    Session,
)
from aodev_core.protocols import Memory


async def add_for_session(
    memory: Memory, entry: MemoryInput, session: Session, *, scope: MemoryScope | None = None
) -> MemoryRecord:
    """Derive provenance and the default scope from the stored session."""
    if scope is None:
        scope = (
            MemoryScope(MemoryScopeKind.project, session.project_id)
            if session.project_id is not None
            else MemoryScope()
        )
    agent_id = session.agent_id if session.agent is None else session.agent_id or session.agent.id
    return await memory.add(
        replace(entry, scope=scope, source=MemorySource(agent_id=agent_id, session_id=session.id))
    )
