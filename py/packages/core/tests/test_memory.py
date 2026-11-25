import pytest
from aodev_core.domain import MemoryRecord, MemoryScope, Session
from aodev_core.memory import remember_for_session
from helpers import FakeMemory


async def test_memory_writes_take_the_project_from_the_session() -> None:
    memory = FakeMemory()
    project_session = Session(id="project-session", project_id="project-a")
    projectless_session = Session(id="projectless-session")
    supplied = MemoryRecord(id="fact", text="a fact", project_id="supplied-label")

    await remember_for_session(memory, supplied, session=project_session)
    await remember_for_session(memory, supplied, session=projectless_session)
    await remember_for_session(memory, supplied)

    legacy_record = MemoryRecord(id="fact", text="a fact")
    assert memory.remembered == [
        MemoryRecord(id="fact", text="a fact", project_id="project-a"),
        legacy_record,
        legacy_record,
    ]


@pytest.mark.parametrize(
    ("project_id", "scope", "expected"),
    [
        ("project-a", MemoryScope.project, ["global-1", "own-1", "global-2", "own-2"]),
        ("project-a", MemoryScope.all, ["own-1", "own-2", "other-1", "global-1"]),
        (None, MemoryScope.project, ["other-1", "global-1", "own-1", "other-2"]),
        (None, MemoryScope.all, ["other-1", "global-1", "own-1", "other-2"]),
    ],
)
async def test_memory_scopes_order_and_filter_before_limiting(
    project_id: str | None, scope: MemoryScope, expected: list[str]
) -> None:
    memory = FakeMemory(
        records=(
            MemoryRecord("other-1", "fact", "project-b"),
            MemoryRecord("global-1", "fact"),
            MemoryRecord("own-1", "fact", "project-a"),
            MemoryRecord("other-2", "fact", "project-b"),
            MemoryRecord("global-2", "fact"),
            MemoryRecord("own-2", "fact", "project-a"),
        )
    )
    result = await memory.recall("fact", 4, project_id=project_id, scope=scope)
    assert [record.id for record in result] == expected
