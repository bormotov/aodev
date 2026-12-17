from __future__ import annotations

from pathlib import Path

import pytest
from aodev_devtools.docs_memory import (
    DocsBuildError,
    artifact_is_current,
    build_artifact,
    write_artifact,
)


def _manifest(root: Path, body: str) -> Path:
    path = root / "docs-memory.toml"
    path.write_text(body, encoding="utf-8")
    return path


def _write(root: Path, relative: str, text: str | bytes) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _build(root: Path, body: str):
    manifest = _manifest(root, body)
    return build_artifact(root, manifest)


def test_manifest_selects_curated_markdown_and_excludes_generated_and_changes(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "README.md", "# App\n\nUser setup.\n")
    _write(tmp_path, "docs/guide.md", "# Guide\n\nRead this.\n")
    _write(tmp_path, "docs/nested/deep.md", "# Deep\n\nNested.\n")
    _write(tmp_path, "docs/ignored.toml", "not markdown")
    _write(tmp_path, "workspace/README.md", "# Workspace\n\nExcluded.\n")
    _write(tmp_path, "openspec/changes/x/proposal.md", "# Change\n\nExcluded.\n")
    _write(tmp_path, "openspec/archive/old/proposal.md", "# Archived\n\nExcluded.\n")
    _write(tmp_path, "py/packages/server/src/aodev_server/built_in_documentation/x.md", "# X")
    _write(tmp_path, "docs/empty.md", "")
    result = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "README.md"
default_audience = "user"
[[documents]]
path = "docs/**"
default_audience = "developer"
""",
    )
    assert {chunk.document for chunk in result.entries} == {
        "README.md",
        "docs/guide.md",
        "docs/nested/deep.md",
    }
    assert result.manifest["document_count"] == 3
    assert result.manifest["chunk_counts"] == {"developer": 2, "user": 1}


def test_nested_headings_duplicate_headings_and_code_fences(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "doc.md",
        """# Title

Intro.

## Section

Body.

```python
## not a heading
```

### Child

Child body.

## Repeat

First repeat.

## Repeat

Second repeat.
""",
    )
    result = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "doc.md"
default_audience = "developer"
""",
    )
    headings = [chunk.heading for chunk in result.entries]
    assert headings == [
        "Title",
        "Title > Section",
        "Title > Section > Child",
        "Title > Repeat",
        "Title > Repeat",
    ]
    section = result.entries[1]
    assert "## not a heading" in section.text
    assert "```python" in section.text
    assert "## Section" in section.text
    repeated = result.entries[3:5]
    assert repeated[0].order != repeated[1].order
    assert repeated[0].id != repeated[1].id
    assert repeated[0].text == "## Repeat\n\nFirst repeat."
    assert repeated[1].text == "## Repeat\n\nSecond repeat."


def test_headingless_document_uses_its_document_title(tmp_path: Path) -> None:
    _write(tmp_path, "notes/plain.md", "Just a paragraph.\n\nAnd another.\n")
    result = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "notes/plain.md"
default_audience = "user"
""",
    )
    assert len(result.entries) == 1
    chunk = result.entries[0]
    assert chunk.title == "plain"
    assert chunk.heading == "plain"
    assert chunk.text == "Just a paragraph.\n\nAnd another."


def test_empty_document_contributes_no_chunks(tmp_path: Path) -> None:
    _write(tmp_path, "empty.md", " \n\t\n")
    result = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "empty.md"
default_audience = "user"
""",
    )
    assert result.entries == ()


def test_identities_follow_structure_not_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AODEV_DOCS_SOURCE_REVISION", "rev")
    monkeypatch.setenv("AODEV_DOCS_SOURCE_TIMESTAMP", "2026-01-01T00:00:00Z")
    manifest_body = """
version = 1
[[documents]]
path = "doc.md"
default_audience = "developer"
"""
    _write(tmp_path, "doc.md", "# Title\n\n## Alpha\n\nFirst text.\n")
    first = _build(tmp_path, manifest_body)
    first_ids = {chunk.heading: chunk.id for chunk in first.entries}

    _write(tmp_path, "doc.md", "# Title\n\n## Alpha\n\nChanged text.\n")
    edited = _build(tmp_path, manifest_body)
    assert {chunk.heading: chunk.id for chunk in edited.entries} == first_ids
    assert edited.entries[1].text != first.entries[1].text

    _write(tmp_path, "doc.md", "# Title\n\n## Renamed\n\nChanged text.\n")
    renamed = _build(tmp_path, manifest_body)
    assert renamed.entries[1].id != first_ids["Title > Alpha"]

    _write(tmp_path, "other.md", "# Title\n\n## Alpha\n\nChanged text.\n")
    (tmp_path / "doc.md").unlink()
    moved = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "other.md"
default_audience = "developer"
""",
    )
    assert moved.entries[1].id != first_ids["Title > Alpha"]


def test_one_dual_audience_chunk_reuses_one_identity(tmp_path: Path) -> None:
    _write(tmp_path, "doc.md", "# Title\n\n## Shared\n\nBoth audiences.\n\n## Dev only\n\nDev.\n")
    result = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "doc.md"
default_audience = "developer"
[[documents.sections]]
heading = "Shared"
audiences = ["user", "developer"]
""",
    )
    shared = [chunk for chunk in result.entries if chunk.heading == "Title > Shared"]
    assert len(shared) == 1
    assert shared[0].audiences == ("developer", "user")
    assert [chunk.audiences for chunk in result.entries[2:]] == [("developer",)]


def test_rebuild_is_identical(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AODEV_DOCS_SOURCE_REVISION", "rev")
    monkeypatch.setenv("AODEV_DOCS_SOURCE_TIMESTAMP", "2026-01-01T00:00:00Z")
    _write(tmp_path, "doc.md", "# Title\n\nBody.\n")
    body = """
version = 1
[[documents]]
path = "doc.md"
default_audience = "user"
"""
    first = _build(tmp_path, body)
    second = _build(tmp_path, body)
    assert first.entries_bytes == second.entries_bytes
    assert first.manifest_bytes == second.manifest_bytes
    assert first.manifest["source_revision"] == "rev"
    assert first.manifest["source_timestamp"] == "2026-01-01T00:00:00Z"
    assert first.manifest["chunk_counts"] == {"developer": 0, "user": 1}


def test_artifact_is_current_detects_stale_output(tmp_path: Path) -> None:
    _write(tmp_path, "doc.md", "# Title\n\nBody.\n")
    body = """
version = 1
[[documents]]
path = "doc.md"
default_audience = "user"
"""
    result = _build(tmp_path, body)
    output = tmp_path / "out"
    write_artifact(result, output)
    assert artifact_is_current(_build(tmp_path, body), output)
    _write(tmp_path, "doc.md", "# Title\n\nNew body.\n")
    assert not artifact_is_current(_build(tmp_path, body), output)


def test_docs_artifact_writes_utf8_json_without_ascii_escapes(tmp_path: Path) -> None:
    _write(tmp_path, "doc.md", "# Заголовок\n\nПривет, мир 🌟\n")
    result = _build(
        tmp_path,
        """
version = 1
[[documents]]
path = "doc.md"
default_audience = "user"
""",
    )
    assert "Привет, мир 🌟".encode() in result.entries_bytes
    assert "Заголовок".encode() in result.entries_bytes
    assert b"\\u041f" not in result.entries_bytes


def test_unclassified_document_fails_and_names_the_source(tmp_path: Path) -> None:
    _write(tmp_path, "doc.md", "# Title\n\nBody.\n")
    with pytest.raises(DocsBuildError) as error:
        _build(
            tmp_path,
            """
version = 1
[[documents]]
path = "doc.md"
""",
        )
    assert "doc.md" in str(error.value)


def test_unclassified_section_fails_and_names_the_source(tmp_path: Path) -> None:
    _write(tmp_path, "doc.md", "# Title\n\n## Classified\n\nBody.\n\n## Unclassified\n\nBody.\n")
    with pytest.raises(DocsBuildError) as error:
        _build(
            tmp_path,
            """
version = 1
[[documents]]
path = "doc.md"
[[documents.sections]]
heading = "Classified"
audiences = ["user"]
""",
        )
    assert "doc.md" in str(error.value)


def test_invalid_utf8_and_size_limits_fail(tmp_path: Path) -> None:
    _write(tmp_path, "bad.md", b"# Title\n\n\xff\n")
    with pytest.raises(DocsBuildError, match="not valid UTF-8"):
        _build(
            tmp_path,
            """
version = 1
[[documents]]
path = "bad.md"
default_audience = "user"
""",
        )

    _write(tmp_path, "big.md", "# Title\n\n" + "x" * 200 + "\n")
    with pytest.raises(DocsBuildError, match="max_chunk_bytes|size limit"):
        _build(
            tmp_path,
            """
version = 1
max_chunk_bytes = 100
[[documents]]
path = "big.md"
default_audience = "user"
""",
        )

    with pytest.raises(DocsBuildError, match="size limit"):
        _build(
            tmp_path,
            """
version = 1
max_document_bytes = 10
[[documents]]
path = "big.md"
default_audience = "user"
""",
        )


def test_recognized_secret_fails_without_echoing_it(tmp_path: Path) -> None:
    secret = "sk-" + "a" * 40
    _write(tmp_path, "doc.md", f"# Title\n\ntoken {secret}\n")
    with pytest.raises(DocsBuildError) as error:
        _build(
            tmp_path,
            """
version = 1
[[documents]]
path = "doc.md"
default_audience = "user"
""",
        )
    message = str(error.value)
    assert "doc.md" in message
    assert secret not in message
    assert "api-key" in message
