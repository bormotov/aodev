"""OpenSpec calendar metadata at the filesystem read boundary."""

from datetime import date
from pathlib import Path

import pytest
from aodev_server.openspec import OpenSpecReader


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
