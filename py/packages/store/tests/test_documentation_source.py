from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from aodev_core.domain import MemoryAudience, MemoryOrigin, MemoryQuery, MemoryRecord
from aodev_core.errors import MemoryNotFound
from aodev_store import DocumentationSource, load_documentation

TIMESTAMP = "2026-01-01T00:00:00+00:00"


def _chunk(
    chunk_id: str,
    *,
    document: str = "README.md",
    heading: str = "README",
    order: int = 0,
    audiences: list[str] | None = None,
    text: str = "Built-in documentation body.",
) -> dict:
    return {
        "id": chunk_id,
        "document": document,
        "title": "README",
        "heading": heading,
        "order": order,
        "audiences": audiences or ["user"],
        "text": text,
        "content_hash": hashlib.sha256(text.encode()).hexdigest(),
    }


def _write_artifact(directory: Path, chunks: list[dict]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    entries = "".join(
        json.dumps(chunk, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for chunk in chunks
    )
    (directory / "entries.jsonl").write_text(entries, encoding="utf-8")
    counts = {
        audience: sum(1 for chunk in chunks if audience in chunk["audiences"])
        for audience in ("user", "developer")
    }
    manifest = {
        "format_version": 1,
        "source_revision": "rev",
        "source_timestamp": TIMESTAMP,
        "content_hash": hashlib.sha256(entries.encode()).hexdigest(),
        "chunk_count": len(chunks),
        "chunk_counts": counts,
        "document_count": len({chunk["document"] for chunk in chunks}),
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _source(directory: Path, chunks: list[dict]) -> DocumentationSource:
    _write_artifact(directory, chunks)
    return DocumentationSource.from_artifact(directory)


async def test_valid_artifact_lists_searches_and_reads_chunks(tmp_path: Path) -> None:
    source = _source(
        tmp_path / "docs",
        [
            _chunk("doc_a", heading="README > Intro", order=0, text="alpha user guide"),
            _chunk(
                "doc_b",
                document="AGENTS.md",
                heading="AGENTS > Layout",
                order=1,
                audiences=["developer"],
                text="beta developer layout",
            ),
            _chunk(
                "doc_c",
                document="docs/apple-fm.md",
                heading="Apple > Behavior",
                order=2,
                audiences=["developer"],
                text="gamma developer behavior",
            ),
        ],
    )

    assert source.counts_by_audience() == {"user": 1, "developer": 2}
    assert source.statistics() == {
        "available": True,
        "total_chunks": 3,
        "by_audience": {"user": 1, "developer": 2},
    }

    user_query = MemoryQuery(origin=MemoryOrigin.built_in, audience=MemoryAudience.user)
    user_records = await source.list(10, query=user_query)
    assert [record.id for record in user_records.items] == ["doc_a"]
    assert user_records.items[0].created_at == TIMESTAMP
    assert user_records.items[0].origin is MemoryOrigin.built_in

    all_page = await source.list(10, query=MemoryQuery(origin=MemoryOrigin.built_in))
    assert [record.id for record in all_page.items] == ["doc_b", "doc_a", "doc_c"]

    first = await source.list(1, query=MemoryQuery(origin=MemoryOrigin.built_in))
    second = await source.list(1, first.cursor, query=MemoryQuery(origin=MemoryOrigin.built_in))
    assert [record.id for record in first.items] == ["doc_b"]
    assert [record.id for record in second.items] == ["doc_a"]
    assert first.cursor and second.cursor and second.cursor != first.cursor

    assert {
        record.id
        for record in await source.search(
            "developer", 10, query=MemoryQuery(origin=MemoryOrigin.built_in)
        )
    } == {"doc_b", "doc_c"}
    assert [record.id for record in await source.search("user", 10, query=user_query)] == ["doc_a"]

    record = await source.get("doc_b")
    assert isinstance(record, MemoryRecord)
    assert record.origin is MemoryOrigin.built_in
    assert record.audiences == (MemoryAudience.developer,)
    assert record.document == "AGENTS.md"
    assert record.heading == "AGENTS > Layout"
    assert record.scope.kind.value == "system"
    assert record.source.agent_id is None
    with pytest.raises(MemoryNotFound):
        await source.get("doc_missing")


async def test_source_is_read_only(tmp_path: Path) -> None:
    source = _source(tmp_path, [_chunk("doc_a")])
    for name in ("add", "update", "delete", "add_if_absent"):
        assert not hasattr(source, name)


def test_missing_or_corrupt_artifact_degrades_to_none(tmp_path: Path) -> None:
    assert load_documentation(tmp_path / "missing") is None

    directory = tmp_path / "corrupt"
    _write_artifact(directory, [_chunk("doc_a")])
    (directory / "entries.jsonl").write_text("not json\n", encoding="utf-8")
    assert load_documentation(directory) is None

    directory = tmp_path / "tampered"
    _write_artifact(directory, [_chunk("doc_a")])
    (directory / "entries.jsonl").write_text("a different body\n", encoding="utf-8")
    assert load_documentation(directory) is None


async def test_empty_artifact_loads_with_zero_counts(tmp_path: Path) -> None:
    source = _source(tmp_path / "empty", [])
    assert source.statistics() == {
        "available": True,
        "total_chunks": 0,
        "by_audience": {"user": 0, "developer": 0},
    }
    page = await source.list(10, query=MemoryQuery(origin=MemoryOrigin.built_in))
    assert page.items == ()
