"""OpenSpec calendar metadata at the filesystem read boundary."""

from datetime import date
from pathlib import Path

import pytest
from aodev_server.openspec import (
    OpenSpecArchiveAmbiguous,
    OpenSpecChangeNotFound,
    OpenSpecFileNotFound,
    OpenSpecReader,
    OpenSpecSectionAmbiguous,
    OpenSpecSectionNotFound,
)


@pytest.mark.parametrize(
    ("created", "expected"),
    [
        ("2024-02-29", date(2024, 2, 29)),
        ('"2024-02-29"', date(2024, 2, 29)),
        (None, None),
        ("null", None),
        ("2025-02-29", None),
        ('"2025-02-29"', None),
        ("2024-02-29T00:00:00Z", None),
        ('"2024-02-29T00:00:00Z"', None),
        ("20240229", None),
        ("!!timestamp invalid", None),
    ],
)
def test_creation_dates_are_shared_across_reads(
    tmp_path: Path, created: str | None, expected: date | None
) -> None:
    changes = tmp_path / "openspec" / "changes"
    metadata = "schema: spec-driven\nskip_specs: true\n"
    if created is not None:
        metadata += f"created: {created}\n"
    for path in (changes / "change", changes / "archive" / "2026-12-20-change"):
        path.mkdir(parents=True)
        (path / ".openspec.yaml").write_text(metadata)
    unaffected = changes / "unaffected"
    unaffected.mkdir()
    (unaffected / ".openspec.yaml").write_text("created: 2026-12-09\n")

    reader = OpenSpecReader(tmp_path)
    active = {item["name"]: item for item in reader.state([])["changes"]}
    archived = reader.list_archive()[0]
    for summary, is_archived in ((active["change"], False), (archived, True)):
        detail = reader.detail(summary["name"], archived=is_archived)
        assert summary["created"] == detail["created"] == expected
        assert summary["schema"] == detail["schema"] == "spec-driven"
        assert detail["skip_specs"] is True
        assert detail["modified_at"].endswith("Z")
    assert active["unaffected"]["created"] == date(2026, 12, 9)


def test_resolve_exact_targets_without_mutating_files(tmp_path: Path) -> None:
    changes = tmp_path / "openspec" / "changes"
    current = changes / "greeting"
    archived = changes / "archive" / "2026-12-20-greeting"
    for directory in (current, archived):
        directory.mkdir(parents=True)
        (directory / "proposal.md").write_text("# Proposal\n")
    (current / ".openspec.yaml").write_text("schema: spec-driven\nskip_specs: true\n")
    for capability in ("hello", "welcome"):
        delta = archived / "specs" / capability / "spec.md"
        delta.parent.mkdir(parents=True)
        delta.write_text(f"# {capability}\n")
    before = {
        file: (file.read_bytes(), file.stat().st_mtime_ns)
        for file in changes.rglob("*")
        if file.is_file()
    }

    reader = OpenSpecReader(tmp_path)
    assert reader.resolve_reference("greeting", artifact="proposal")["reference"] == {
        "change": "greeting",
        "archived": False,
        "artifact": "proposal",
    }
    assert reader.resolve_reference(
        archived.name, archived=True, artifact="specs", capability="welcome"
    )["reference"] == {
        "change": archived.name,
        "archived": True,
        "artifact": "specs",
        "capability": "welcome",
    }
    assert reader.resolve_reference("greeting", artifact="specs")["reference"] == {
        "change": "greeting",
        "archived": False,
        "artifact": "specs",
    }
    assert reader.detail("greeting")["skip_specs"] is True
    for name, is_archived in (
        (archived.name, False),
        ("greeting", True),
        ("GREETING", False),
        ("archive", False),
    ):
        with pytest.raises(OpenSpecChangeNotFound):
            reader.resolve_reference(name, archived=is_archived)
    with pytest.raises(OpenSpecFileNotFound):
        reader.resolve_reference("greeting", artifact="design")
    for directory, is_archived, capability in (
        (current, False, "hello"),
        (archived, True, "missing"),
        (archived, True, "WELCOME"),
    ):
        with pytest.raises(OpenSpecFileNotFound):
            reader.resolve_reference(
                directory.name, archived=is_archived, artifact="specs", capability=capability
            )
    assert {
        file: (file.read_bytes(), file.stat().st_mtime_ns)
        for file in changes.rglob("*")
        if file.is_file()
    } == before


def test_reference_path_components_and_symlinks_stay_inside_project(tmp_path: Path) -> None:
    project = tmp_path / "project"
    changes = project / "openspec" / "changes"
    change = changes / "greeting"
    delta_root = change / "specs"
    delta_root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    for filename in ("proposal.md", "spec.md"):
        (outside / filename).write_text("private\n")
    (changes / "linked").symlink_to(outside, target_is_directory=True)
    (changes / "archive").symlink_to(outside, target_is_directory=True)
    (change / "proposal.md").symlink_to(outside / "proposal.md")
    (delta_root / "linked").symlink_to(outside, target_is_directory=True)
    (delta_root / "delta").mkdir()
    (delta_root / "delta" / "spec.md").symlink_to(outside / "spec.md")

    reader = OpenSpecReader(project)
    for name in ("linked", ".", "..", "../../outside", "greeting\\linked", "greeting\x00"):
        with pytest.raises(OpenSpecChangeNotFound):
            reader.resolve_reference(name)
    with pytest.raises(OpenSpecChangeNotFound):
        reader.resolve_reference("outside", archived=True)
    with pytest.raises(OpenSpecFileNotFound):
        reader.resolve_reference("greeting", artifact="proposal")
    for capability in ("linked", "delta", "../../../outside"):
        with pytest.raises(OpenSpecFileNotFound):
            reader.resolve_reference("greeting", artifact="specs", capability=capability)


def test_archive_lookup_uses_only_name_and_declared_dates(tmp_path: Path) -> None:
    changes = tmp_path / "openspec" / "changes"
    archive = changes / "archive"
    (changes / "greeting").mkdir(parents=True)
    first, later = "2026-12-20-greeting", "2026-12-25-greeting"
    for name, created in (
        (later, "2026-12-07"),
        (first, "2026-12-05"),
        ("2026-02-30-greeting", "2026-12-09"),
    ):
        directory = archive / name
        directory.mkdir(parents=True)
        (directory / ".openspec.yaml").write_text(f"created: {created}\n")
    (archive / later / "design.md").write_text("# Later design\n")
    reader = OpenSpecReader(tmp_path)

    with pytest.raises(OpenSpecArchiveAmbiguous) as ambiguity:
        reader.resolve_reference("greeting", lookup_archive=True, artifact="design")
    assert ambiguity.value.candidates == [
        {"name": first, "created": date(2026, 12, 5)},
        {"name": later, "created": date(2026, 12, 7)},
    ]
    assert reader.resolve_reference(
        "greeting", lookup_archive=True, created=date(2026, 12, 7), artifact="design"
    ) == {
        "reference": {"change": later, "archived": True, "artifact": "design"},
        "created": date(2026, 12, 7),
    }
    assert reader.resolve_reference(first, lookup_archive=True)["reference"] == {
        "change": first,
        "archived": True,
    }
    with pytest.raises(OpenSpecChangeNotFound):
        reader.resolve_reference("greeting", lookup_archive=True, created=date(2026, 12, 20))
    with pytest.raises(OpenSpecChangeNotFound):
        reader.resolve_reference(first, lookup_archive=True, created=date(2026, 12, 7))
    with pytest.raises(OpenSpecFileNotFound):
        reader.resolve_reference(
            "greeting", lookup_archive=True, created=date(2026, 12, 5), artifact="design"
        )


def test_archive_lookup_preserves_equal_and_unknown_candidates(tmp_path: Path) -> None:
    archive = tmp_path / "openspec" / "changes" / "archive"
    names = ["2026-12-10-change", "2026-12-11-change", "2026-12-12-change"]
    for index, name in enumerate(names):
        directory = archive / name
        directory.mkdir(parents=True)
        if index != 2:
            (directory / ".openspec.yaml").write_text("created: 2026-12-01\n")
    reader = OpenSpecReader(tmp_path)
    known_date = date(2026, 12, 1)
    with pytest.raises(OpenSpecArchiveAmbiguous) as ambiguity:
        reader.resolve_reference("change", lookup_archive=True, created=known_date)
    assert ambiguity.value.candidates == [
        {"name": names[0], "created": known_date},
        {"name": names[1], "created": known_date},
        {"name": names[2], "created": None},
    ]
    assert reader.resolve_reference("change", lookup_archive=True, created=date(2026, 12, 2)) == {
        "reference": {"change": names[2], "archived": True},
        "created": None,
    }


def test_tasks_read_and_resolution_share_source_positions(tmp_path: Path) -> None:
    change = tmp_path / "openspec" / "changes" / "change"
    change.mkdir(parents=True)
    tasks = change / "tasks.md"
    text = (
        "# Tasks\n\n"
        "   ## 12. Install ###\n"
        "- [x] Install\n"
        "  - [ ] Check\n\n"
        "~~~markdown\n## 12. Example\n~~~\n\n"
        "````md\n```\n## Example\n````\n\n"
        "- Nested example\n  ## Nested\n\n"
        "## Vérifier / Проверка ##\n"
        "### Subheading\n"
        "## 0. Unnumbered\n"
    )
    tasks.write_text(text)
    reader = OpenSpecReader(tmp_path)
    sections = [
        {"key": "12", "heading": "12. Install", "line": 3},
        {"key": "Vérifier / Проверка", "heading": "Vérifier / Проверка", "line": 19},
        {"key": "0. Unnumbered", "heading": "0. Unnumbered", "line": 21},
    ]
    assert reader.read_artifact("change", "tasks") == {
        "path": "tasks.md",
        "text": text,
        "sections": sections,
    }
    before = reader.detail("change")
    assert (before["completed_tasks"], before["total_tasks"]) == (1, 2)

    tasks.write_text("Preamble\n\n" + text)
    for item in sections:
        updated = {**item, "line": item["line"] + 2}
        result = reader.resolve_reference("change", artifact="tasks", section=item["key"])
        assert result["reference"]["section"] == item["key"]
        assert result["section"] == updated
    assert reader.read_artifact("change", "tasks")["sections"] == [
        {**item, "line": item["line"] + 2} for item in sections
    ]
    after = reader.detail("change")
    assert (after["completed_tasks"], after["total_tasks"]) == (1, 2)
    assert after["tasks"] == [{**item, "line": item["line"] + 2} for item in before["tasks"]]
    with pytest.raises(OpenSpecSectionNotFound):
        reader.resolve_reference("change", artifact="tasks", section="Example")


def test_archived_tasks_text_keeps_duplicate_section_keys(tmp_path: Path) -> None:
    archive = tmp_path / "openspec" / "changes" / "archive" / "2026-12-20-change"
    archive.mkdir(parents=True)
    (archive / "tasks.md").write_text("## 1. First\n- [x] Done\n\n## 1. Second\n")
    reader = OpenSpecReader(tmp_path)
    with pytest.raises(OpenSpecSectionAmbiguous) as ambiguity:
        reader.resolve_reference(archive.name, archived=True, artifact="tasks", section="1")
    assert ambiguity.value.candidates == [
        {"key": "1", "heading": "1. First", "line": 1},
        {"key": "1", "heading": "1. Second", "line": 4},
    ]
    assert reader.read_artifact(archive.name, "tasks", archived=True)["sections"] == (
        ambiguity.value.candidates
    )
