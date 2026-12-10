from __future__ import annotations

from dataclasses import replace

import pytest
from aodev_core.domain import (
    MemoryAddResult,
    MemoryAudience,
    MemoryContext,
    MemoryInput,
    MemoryOrigin,
    MemoryPatch,
    MemoryQuery,
    MemoryRecord,
    MemoryScope,
    MemorySource,
    MemoryToolName,
    Session,
    ToolCall,
)
from aodev_core.errors import MemoryNotFound, MemoryReadOnly, ToolArgumentError
from aodev_core.memory import MemoryService, documentation_catalog, render_memory
from aodev_core.memory_tools import MemoryTool
from helpers import FakeDocumentation, FakeMemory


def builtin(
    memory_id: str = "doc_abc",
    *,
    audiences: tuple[MemoryAudience, ...] = (MemoryAudience.user,),
    document: str = "README.md",
    heading: str = "README",
    text: str = "Built-in documentation body.",
) -> MemoryRecord:
    return MemoryRecord(
        id=memory_id,
        text=text,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
        origin=MemoryOrigin.built_in,
        audiences=audiences,
        document=document,
        heading=heading,
    )


def test_stored_and_built_in_record_invariants() -> None:
    stored = MemoryRecord("stored", "text", "created", "updated")
    assert stored.origin is MemoryOrigin.stored
    assert stored.audiences == ()
    assert stored.document is None and stored.heading is None

    record = builtin()
    assert record.scope == MemoryScope()
    assert record.source == MemorySource()
    assert record.document == "README.md"

    with pytest.raises(ValueError, match="documentation fields"):
        replace(stored, audiences=(MemoryAudience.user,))
    with pytest.raises(ValueError, match="requires an audience"):
        replace(record, audiences=())
    with pytest.raises(ValueError, match="document and heading"):
        replace(record, document=None)
    with pytest.raises(ValueError, match="system scope"):
        replace(record, scope=MemoryScope("agent", "agent"))
    with pytest.raises(ValueError, match="provenance"):
        replace(record, source=MemorySource(agent_id="agent"))
    with pytest.raises(ValueError, match="never deleted"):
        replace(record, deleted_at="2026-01-02T00:00:00+00:00")


def test_query_audience_requires_built_in_origin_and_catalog_is_counts_only() -> None:
    with pytest.raises(ValueError, match="audience selects built-in"):
        MemoryQuery(audience=MemoryAudience.user)
    query = MemoryQuery(origin=MemoryOrigin.built_in, audience=MemoryAudience.user)
    assert query.origin is MemoryOrigin.built_in
    catalog = documentation_catalog({"user": 12, "developer": 3400})
    assert catalog.splitlines() == [
        "Built-in documentation is available through memory search:",
        "- user: 12 chunks",
        "- developer: 3,400 chunks",
        "Use the audience argument to select one collection.",
    ]
    assert "Built-in documentation body" not in catalog


async def test_default_reads_stay_stored_and_audience_selects_documentation() -> None:
    stored = MemoryRecord("stored", "stored text", "created", "updated")
    docs = FakeDocumentation(
        (
            builtin("doc_user", audiences=(MemoryAudience.user,), text="user doc"),
            builtin(
                "doc_dev",
                audiences=(MemoryAudience.developer,),
                document="AGENTS.md",
                text="developer doc",
            ),
        )
    )
    service = MemoryService(FakeMemory([stored]), documentation=docs)

    assert [record.id for record in await service.search("text", 10)] == ["stored"]
    stored_page = await service.list(10)
    assert [record.id for record in stored_page.items] == ["stored"]
    assert [
        record.id
        for record in await service.search(
            "doc", 10, query=MemoryQuery(origin=MemoryOrigin.built_in, audience=MemoryAudience.user)
        )
    ] == ["doc_user"]
    assert [
        record.id
        for record in await service.search(
            "doc", 10, query=MemoryQuery(origin=MemoryOrigin.built_in)
        )
    ] == ["doc_user", "doc_dev"]
    page = await service.list(10, query=MemoryQuery(origin=MemoryOrigin.built_in))
    assert [record.id for record in page.items] == ["doc_user", "doc_dev"]


async def test_documentation_id_reads_and_mutations_are_read_only() -> None:
    docs = FakeDocumentation((builtin("doc_one", text="read me"),))
    service = MemoryService(FakeMemory(), documentation=docs)

    record = await service.get("doc_one")
    assert record.text == "read me"
    assert docs.get_calls == ["doc_one"]
    with pytest.raises(MemoryReadOnly):
        await service.update("doc_one", text="changed")
    with pytest.raises(MemoryReadOnly):
        await service.delete("doc_one")
    with pytest.raises(MemoryNotFound):
        await service.get("doc_missing")
    with pytest.raises(MemoryNotFound):
        await service.delete("doc_missing")


async def test_statistics_report_documentation_without_changing_stored_totals() -> None:
    class Stats(FakeMemory):
        async def statistics(self) -> dict[str, object]:
            return {
                "total_entries": 3,
                "deleted_entries": 1,
                "by_scope": {"system": 3},
                "by_project": {},
            }

    store = Stats()
    stats_store = MemoryService(store)
    documentation = FakeDocumentation(
        (
            builtin("doc_user", audiences=(MemoryAudience.user,)),
            builtin(
                "doc_both",
                audiences=(MemoryAudience.user, MemoryAudience.developer),
            ),
        )
    )
    service = MemoryService(store, documentation=documentation)

    stored_stats = await stats_store.statistics()
    stats = await service.statistics()
    assert stats["documentation"] == {
        "available": True,
        "total_chunks": 2,
        "by_audience": {"user": 2, "developer": 1},
    }
    for key in ("total_entries", "deleted_entries", "by_scope", "by_project"):
        assert stats[key] == stored_stats[key]


async def test_statistics_report_unavailable_documentation() -> None:
    class Stats(FakeMemory):
        async def statistics(self) -> dict[str, object]:
            return {"total_entries": 0}

    service = MemoryService(Stats())
    assert (await service.statistics())["documentation"] == {
        "available": False,
        "total_chunks": 0,
        "by_audience": {"user": 0, "developer": 0},
    }


def test_built_in_records_render_origin_audiences_document_and_heading() -> None:
    import json

    rendered = render_memory((builtin("doc_render"),))
    payload = rendered.splitlines()[2]
    entry = json.loads(payload)[0]
    assert entry["origin"] == "built-in"
    assert entry["audiences"] == ["user"]
    assert entry["document"] == "README.md"
    assert entry["heading"] == "README"


class WritableFakeMemory(FakeMemory):
    """A fake that advertises agent-tool support without writing."""

    async def add_if_absent(self, entry: MemoryInput, *, timestamp: str) -> MemoryAddResult:
        raise AssertionError("unexpected memory write")

    async def update(
        self,
        memory_id: str,
        patch: MemoryPatch,
        *,
        timestamp: str | None = None,
        query: MemoryQuery | None = None,
    ) -> MemoryRecord:
        raise AssertionError("unexpected memory update")


async def test_search_tool_defaults_to_stored_and_audience_selects_documentation() -> None:
    stored = MemoryRecord("stored", "stored text", "created", "updated")
    store = WritableFakeMemory([stored])
    docs = FakeDocumentation(
        (
            builtin("doc_user", audiences=(MemoryAudience.user,), text="user doc"),
            builtin(
                "doc_dev",
                audiences=(MemoryAudience.developer,),
                document="AGENTS.md",
                text="developer doc",
            ),
        )
    )
    service = MemoryService(store, documentation=docs)
    tool = MemoryTool(MemoryToolName.search, service, Session(id="session"), MemoryContext())

    default = await tool.invoke(ToolCall("call", "memory_search", {"query": "text"}))
    assert "stored text" in default.content
    assert docs.search_calls == []

    user = await tool.invoke(
        ToolCall("call", "memory_search", {"query": "doc", "audience": "user"})
    )
    assert "user doc" in user.content
    assert "developer doc" not in user.content
    assert docs.search_calls[-1][2].origin is MemoryOrigin.built_in
    assert docs.search_calls[-1][2].audience is MemoryAudience.user

    all_docs = await tool.invoke(
        ToolCall("call", "memory_search", {"query": "doc", "audience": "all"})
    )
    assert "user doc" in all_docs.content and "developer doc" in all_docs.content
    assert docs.search_calls[-1][2].audience is None


async def test_read_tool_resolves_built_in_id_and_mutations_are_rejected() -> None:
    docs = FakeDocumentation((builtin("doc_one", text="read me"),))
    service = MemoryService(WritableFakeMemory(), documentation=docs)
    read = MemoryTool(MemoryToolName.read, service, Session(id="session"), MemoryContext())
    result = await read.invoke(ToolCall("call", "memory_read", {"entry_id": "doc_one"}))
    assert "read me" in result.content

    for name in (MemoryToolName.update, MemoryToolName.delete):
        tool = MemoryTool(name, service, Session(id="session"), MemoryContext())
        arguments = {"entry_id": "doc_one"}
        if name is MemoryToolName.update:
            arguments["text"] = "changed"
        with pytest.raises(ToolArgumentError, match="read-only"):
            await tool.invoke(ToolCall("call", name.value, arguments))
    assert docs.records[0].text == "read me"
