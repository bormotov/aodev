from __future__ import annotations

import json
from pathlib import Path

import aodev_devtools
import pytest
from aodev_devtools import versioning
from aodev_devtools.versioning import (
    archive_change,
    increment_version,
    version_errors,
)


def _make_repository(root: Path, *, version: str = "1.2.3") -> None:
    (root / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    for name in ("core", "inference", "server", "store"):
        python_package = root / "py" / "packages" / name
        python_package.mkdir(parents=True)
        (python_package / "pyproject.toml").write_text(
            f'[project]\nname = "{name}"\nversion = "{version}"\n', encoding="utf-8"
        )
        rust_crate = root / "rs" / "crates" / name
        rust_crate.mkdir(parents=True)
        (rust_crate / "Cargo.toml").write_text(
            f'[package]\nname = "{name}"\nversion = "{version}"\n', encoding="utf-8"
        )
    (root / "web").mkdir()
    (root / "web" / "package.json").write_text(
        json.dumps({"name": "web", "version": version}), encoding="utf-8"
    )
    (root / "openspec" / "changes" / "sample-change").mkdir(parents=True)
    (root / "openspec" / "changes" / "sample-change" / "proposal.md").write_text(
        "# Sample change\n", encoding="utf-8"
    )


def test_version_errors_accept_aligned_semver(tmp_path: Path) -> None:
    _make_repository(tmp_path)

    assert version_errors(tmp_path) == []


def test_version_errors_reject_invalid_canonical_version(tmp_path: Path) -> None:
    _make_repository(tmp_path, version="01.2.3")

    assert version_errors(tmp_path) == ["VERSION must be MAJOR.MINOR.PATCH SemVer, found '01.2.3'"]


def test_version_errors_reject_manifest_drift(tmp_path: Path) -> None:
    _make_repository(tmp_path)
    manifest = tmp_path / "web" / "package.json"
    manifest.write_text('{"name":"web","version":"1.2.4"}', encoding="utf-8")

    assert version_errors(tmp_path) == [
        "web/package.json: version 1.2.4 differs from VERSION 1.2.3"
    ]


def test_version_errors_reject_missing_product_manifest(tmp_path: Path) -> None:
    _make_repository(tmp_path)
    (tmp_path / "web" / "package.json").unlink()

    assert version_errors(tmp_path) == ["web/package.json: required product manifest is missing"]


@pytest.mark.parametrize(
    ("level", "expected"),
    [("major", "2.0.0"), ("minor", "1.3.0"), ("patch", "1.2.4")],
)
def test_increment_version(level: str, expected: str) -> None:
    assert increment_version("1.2.3", level) == expected


def test_archive_change_updates_versions_and_writes_receipt(tmp_path: Path) -> None:
    _make_repository(tmp_path)

    receipt, created = archive_change(
        tmp_path, "sample-change", "patch", "Fix a regression", today="2026-12-10"
    )

    assert created is True
    assert receipt["from"] == "1.2.3"
    assert receipt["to"] == "1.2.4"
    assert receipt["level"] == "patch"
    archived = tmp_path / "openspec" / "changes" / "archive" / "2026-12-10-sample-change"
    assert not (tmp_path / "openspec" / "changes" / "sample-change").exists()
    assert (
        json.loads((archived / "release.json").read_text(encoding="utf-8"))["rationale"]
        == "Fix a regression"
    )
    assert version_errors(tmp_path) == []
    assert (tmp_path / "VERSION").read_text(encoding="utf-8").strip() == "1.2.4"


def test_archive_change_writes_utf8_receipt(tmp_path: Path) -> None:
    _make_repository(tmp_path)
    rationale = "Исправление отклонения 🌟"
    receipt, created = archive_change(
        tmp_path, "sample-change", "patch", rationale, today="2026-12-10"
    )
    assert created and receipt["rationale"] == rationale
    archived = tmp_path / "openspec" / "changes" / "archive" / "2026-12-10-sample-change"
    raw = (archived / "release.json").read_bytes()
    assert rationale.encode("utf-8") in raw
    assert b"\\u0418" not in raw


def test_archive_change_rolls_back_versions_when_commit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_repository(tmp_path)
    original_write = versioning._atomic_write
    calls = 0

    def fail_second_write(path: Path, content: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated manifest write failure")
        original_write(path, content)

    monkeypatch.setattr(versioning, "_atomic_write", fail_second_write)

    with pytest.raises(OSError, match="simulated manifest write failure"):
        archive_change(
            tmp_path,
            "sample-change",
            "minor",
            "Add an optional capability",
            today="2026-12-10",
        )

    assert (tmp_path / "openspec" / "changes" / "sample-change").is_dir()
    archive_dir = tmp_path / "openspec" / "changes" / "archive"
    assert not (archive_dir / "2026-12-10-sample-change").exists()
    assert (tmp_path / "VERSION").read_text(encoding="utf-8").strip() == "1.2.3"
    assert version_errors(tmp_path) == []


def test_archive_change_retry_does_not_increment_twice(tmp_path: Path) -> None:
    _make_repository(tmp_path)
    first, first_created = archive_change(
        tmp_path,
        "sample-change",
        "minor",
        "Add an optional capability",
        today="2026-12-10",
    )

    retry, retry_created = archive_change(
        tmp_path,
        "sample-change",
        "major",
        "Retry with a different request",
        today="2026-12-11",
    )

    assert first_created is True
    assert retry_created is False
    assert retry["to"] == first["to"] == "1.3.0"
    assert retry["archive_path"] == first["archive_path"]
    assert (tmp_path / "VERSION").read_text(encoding="utf-8").strip() == "1.3.0"


def test_version_archive_command_reports_release_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_repository(tmp_path)
    monkeypatch.setattr(aodev_devtools, "ROOT", tmp_path)

    result = aodev_devtools.main(
        [
            "version",
            "archive",
            "sample-change",
            "--level",
            "patch",
            "--rationale",
            "Fix a regression",
        ]
    )

    output = capsys.readouterr().out
    assert result == 0
    assert "Version: 1.2.3 -> 1.2.4 (patch)" in output
    assert "Rationale: Fix a regression" in output
    assert "Archived to:" in output
