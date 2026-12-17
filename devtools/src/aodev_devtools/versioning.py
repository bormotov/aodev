"""Validate the canonical product version against shipped component manifests."""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

_SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")
_DATE_PREFIX = re.compile(r"\d{4}-\d{2}-\d{2}-")
_REQUIRED_COMPONENTS = (
    "py/packages/core/pyproject.toml",
    "py/packages/inference/pyproject.toml",
    "py/packages/server/pyproject.toml",
    "py/packages/store/pyproject.toml",
    "rs/crates/core/Cargo.toml",
    "rs/crates/inference/Cargo.toml",
    "rs/crates/server/Cargo.toml",
    "rs/crates/store/Cargo.toml",
    "web/package.json",
)


def increment_version(version: str, level: Literal["major", "minor", "patch"]) -> str:
    """Return the next product version for one selected SemVer level."""
    match = _SEMVER.fullmatch(version)
    if match is None:
        raise ValueError(f"invalid product version: {version!r}")
    major, minor, patch = (int(part) for part in match.groups())
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    if level == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"unknown version level: {level!r}")


def _component_manifests(root: Path) -> list[Path]:
    manifests = [
        path / "pyproject.toml"
        for path in sorted((root / "py" / "packages").glob("*"))
        if (path / "pyproject.toml").is_file()
    ]
    manifests.extend(sorted((root / "rs" / "crates").glob("*/Cargo.toml")))
    web_manifest = root / "web" / "package.json"
    if web_manifest.is_file():
        manifests.append(web_manifest)
    return manifests


def _read_manifest_version(path: Path) -> str | None:
    if path.name == "package.json":
        return json.loads(path.read_text(encoding="utf-8")).get("version")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    section = "package" if path.name == "Cargo.toml" else "project"
    return data.get(section, {}).get("version")


def _replace_manifest_version(path: Path, version: str) -> str:
    text = path.read_text(encoding="utf-8")
    if path.name == "package.json":
        data = json.loads(text)
        data["version"] = version
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    section = "package" if path.name == "Cargo.toml" else "project"
    pattern = rf"(?ms)^(\[{section}\]\s*\n(?:(?!^\[).)*?^version\s*=\s*)\"[^\"]*\""
    updated, count = re.subn(pattern, rf'\g<1>"{version}"', text, count=1)
    if count != 1:
        raise ValueError(f"cannot update version in {path}")
    return updated


def _atomic_write(path: Path, content: str) -> None:
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _find_release_receipt(changes_dir: Path, change_name: str) -> dict | None:
    archive_dir = changes_dir / "archive"
    if not archive_dir.is_dir():
        return None
    for receipt_path in archive_dir.glob("*/release.json"):
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if receipt.get("change") == change_name:
            receipt["archive_path"] = str(receipt_path.parent)
            return receipt
    return None


def archive_change(
    root: Path,
    change_name: str,
    level: Literal["major", "minor", "patch"],
    rationale: str,
    *,
    today: str | None = None,
) -> tuple[dict, bool]:
    """Archive a change and apply one recoverable, receipt-backed version bump."""
    if level not in {"major", "minor", "patch"}:
        raise ValueError(f"unknown version level: {level!r}")
    rationale = rationale.strip()
    if not rationale:
        raise ValueError("a release rationale is required")

    root = root.resolve()
    changes_dir = root / "openspec" / "changes"
    if Path(change_name).name != change_name or change_name in {"", ".", ".."}:
        raise ValueError("change must be a direct child name of openspec/changes")
    change_root = changes_dir / change_name
    if not change_root.is_dir() or change_root.is_symlink():
        existing = _find_release_receipt(changes_dir, change_name)
        if existing is not None:
            return existing, False
        raise FileNotFoundError(f"active OpenSpec change not found: {change_name}")

    errors = version_errors(root)
    if errors:
        raise ValueError("version metadata is inconsistent: " + "; ".join(errors))

    version_path = root / "VERSION"
    previous = version_path.read_text(encoding="utf-8").strip()
    resulting = increment_version(previous, level)
    date = today or datetime.now().date().isoformat()
    target_name = change_name if _DATE_PREFIX.match(change_name) else f"{date}-{change_name}"
    archive_dir = changes_dir / "archive"
    target = archive_dir / target_name
    archive_dir.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"archive target already exists: {target_name}")

    manifests = [version_path, *_component_manifests(root)]
    originals = {path: path.read_text(encoding="utf-8") for path in manifests}
    staged = {
        version_path: resulting + "\n",
        **{
            path: _replace_manifest_version(path, resulting)
            for path in manifests
            if path != version_path
        },
    }
    receipt = {
        "schema_version": 1,
        "change": change_name,
        "from": previous,
        "to": resulting,
        "level": level,
        "rationale": rationale,
        "archived_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }

    replaced: list[Path] = []
    moved = False
    receipt_path = target / "release.json"
    receipt_written = False
    try:
        change_root.rename(target)
        moved = True
        for path, content in staged.items():
            _atomic_write(path, content)
            replaced.append(path)
        _atomic_write(receipt_path, json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
        receipt_written = True
    except Exception:
        if receipt_written:
            receipt_path.unlink(missing_ok=True)
        for path in reversed(replaced):
            _atomic_write(path, originals[path])
        if moved:
            target.rename(change_root)
        raise

    receipt["archive_path"] = str(target)
    return receipt, True


def version_errors(root: Path) -> list[str]:
    """Return version format and component drift errors for a repository root."""
    version_path = root / "VERSION"
    if not version_path.is_file():
        return ["VERSION is missing"]
    canonical = version_path.read_text(encoding="utf-8").strip()
    if not _SEMVER.fullmatch(canonical):
        return [f"VERSION must be MAJOR.MINOR.PATCH SemVer, found {canonical!r}"]

    errors: list[str] = []
    for relative in _REQUIRED_COMPONENTS:
        if not (root / relative).is_file():
            errors.append(f"{relative}: required product manifest is missing")
    manifests = [(path, _read_manifest_version(path)) for path in _component_manifests(root)]
    if not manifests:
        errors.append("no product component manifests found")
    for manifest, version in manifests:
        relative = manifest.relative_to(root)
        if not isinstance(version, str) or not _SEMVER.fullmatch(version):
            errors.append(f"{relative}: version must be MAJOR.MINOR.PATCH SemVer")
        elif version != canonical:
            errors.append(f"{relative}: version {version} differs from VERSION {canonical}")
    return errors
