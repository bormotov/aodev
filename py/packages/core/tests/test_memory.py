import pytest
from aodev_core.domain import (
    MemoryContext,
    MemoryInput,
    MemoryMode,
    MemoryQuery,
    MemoryScope,
    MemoryScopeKind,
    MemorySource,
    Session,
)
from aodev_core.memory import add_for_session
from helpers import FakeMemory


async def test_memory_writes_derive_scope_and_source_from_the_session() -> None:
    memory = FakeMemory()
    project = Session(id="project-session", project_id="project-a", agent_id="agent-a")
    projectless = Session(id="projectless-session", agent_id="agent-b")
    entry = MemoryInput("a fact", metadata={"labels": ["first"]})
    user_scope = MemoryScope(MemoryScopeKind.user, "user-a")

    saved = await add_for_session(memory, entry, project)
    await add_for_session(memory, entry, projectless)
    await add_for_session(memory, entry, project, scope=user_scope)

    assert saved.id
    assert saved.created_at == saved.updated_at
    assert saved.metadata == entry.metadata
    assert memory.remembered == [
        MemoryInput(
            entry.text,
            MemoryScope(MemoryScopeKind.project, "project-a"),
            MemorySource("agent-a", "project-session"),
            entry.metadata,
        ),
        MemoryInput(
            entry.text,
            MemoryScope(),
            MemorySource("agent-b", "projectless-session"),
            entry.metadata,
        ),
        MemoryInput(
            entry.text,
            user_scope,
            MemorySource("agent-a", "project-session"),
            entry.metadata,
        ),
    ]


def test_memory_query_defaults_and_scope_validation() -> None:
    assert MemoryQuery() == MemoryQuery(MemoryContext(), MemoryMode.relevant, False)
    with pytest.raises(ValueError, match="requires a binding"):
        MemoryScope(MemoryScopeKind.agent)
    with pytest.raises(ValueError, match="no binding"):
        MemoryScope(binding_id="unexpected")
