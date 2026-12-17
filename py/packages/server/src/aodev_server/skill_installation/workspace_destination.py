"""Workspace target inventory and recoverable Skill package publication."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from aodev_core.domain import Skill, SkillFile, SkillProvenance
from aodev_core.error_reporting import report_server_error

from aodev_server.skill_discovery import _SOURCES, _parse
from aodev_server.skill_installation.bundle import SkillBundle
from aodev_server.skill_installation.previews import (
    DestinationChanged,
    DestinationReview,
    InstallAction,
    InstallPreview,
    NameMatch,
)

_locks: dict[str, asyncio.Lock] = {}
_NAME_PART = re.compile(r"[^a-z0-9]+")
_META = ".aodev-skill-install.json"


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@dataclass(frozen=True, slots=True)
class _Entry:
    skill: Skill
    path: Path
    source: str
    package: bool
    affected: tuple[str, ...]


def workspace_install_eligible(root: Path | None, workspace_id: str | None) -> bool:
    """Only the active, existing workspace root is an install target."""
    if root is None or workspace_id is None:
        return False
    try:
        return root.resolve(strict=True).is_dir() and os.access(root, os.W_OK)
    except (OSError, RuntimeError):
        return False


def _contained(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _aliases(path: Path) -> bool:
    parent = path.parent
    if not parent.is_dir():
        return False
    expected = unicodedata.normalize("NFC", path.name).casefold()
    return any(
        child.name != path.name and unicodedata.normalize("NFC", child.name).casefold() == expected
        for child in parent.iterdir()
    )


def _safe_tree(path: Path, root: Path) -> tuple[str, ...]:
    resolved = path.resolve(strict=True)
    if not _contained(resolved, root) or path.is_symlink():
        raise DestinationChanged("A Skill destination contains an unsafe path.")
    found: list[str] = []
    if path.is_file():
        return (path.relative_to(root).as_posix(),)
    for current, dirs, files in os.walk(path, followlinks=False):
        current_path = Path(current)
        for name in (*dirs, *files):
            child = current_path / name
            if (
                (name.startswith(".") and name != _META)
                or child.is_symlink()
                or not _contained(child.resolve(), root)
            ):
                raise DestinationChanged("A Skill destination contains an unsafe path.")
            if child.is_file():
                found.append(child.relative_to(root).as_posix())
            elif not child.is_dir():
                raise DestinationChanged("A Skill destination contains a non-regular file.")
    return tuple(sorted(found))


def _inventory(root: Path) -> tuple[_Entry, ...]:
    entries: list[_Entry] = []
    for source in _SOURCES:
        source_root = root / source
        if not source_root.exists():
            continue
        if source_root.is_symlink() or not source_root.resolve().is_relative_to(root):
            raise DestinationChanged("A Skill source directory is unsafe.")
        for current, dirs, files in os.walk(source_root, followlinks=False):
            current_path = Path(current)
            unsafe_dirs = [name for name in dirs if (current_path / name).is_symlink()]
            if unsafe_dirs:
                raise DestinationChanged("A Skill source directory contains a symbolic link.")
            dirs[:] = sorted(
                name for name in dirs if not name.startswith(".") and name != "node_modules"
            )
            candidates = [
                current_path / name
                for name in files
                if name.endswith(".md") and not name.startswith(".")
            ]
            if current_path != source_root and "SKILL.md" in files:
                candidates = [current_path / "SKILL.md"]
                dirs.clear()
            for path in candidates:
                try:
                    if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root):
                        continue
                    relative = path.relative_to(source_root)
                    fallback = (
                        relative.stem if relative.name != "SKILL.md" else relative.parent.name
                    )
                    identity = (
                        "disk-"
                        + hashlib.sha256(
                            f"workspace\0{root}\0{source}\0{relative.as_posix()}".encode()
                        ).hexdigest()[:24]
                    )
                    skill, _ = _parse(path, fallback, identity)
                    if skill is None:
                        continue
                    package = path.name == "SKILL.md"
                    owned = path.parent if package else path
                    affected = _safe_tree(owned, root)
                    entries.append(_Entry(skill, owned, source, package, affected))
                except (OSError, RuntimeError, ValueError):
                    continue
    return tuple(entries)


def _revision(entries: tuple[_Entry, ...], root: Path) -> str:
    digest = hashlib.sha256()
    for entry in sorted(entries, key=lambda item: (item.source, str(item.path))):
        digest.update(entry.source.encode())
        digest.update(str(entry.path).encode())
        digest.update(entry.skill.name.strip().encode())
        for relative in entry.affected:
            path = root / relative
            try:
                digest.update(relative.encode())
                digest.update(path.read_bytes())
            except OSError:
                raise DestinationChanged("The workspace Skill inventory changed.") from None
    return digest.hexdigest()


def _component(name: str, commit: str) -> str:
    slug = _NAME_PART.sub("-", name.strip().lower()).strip("-")[:48] or "skill"
    return f"{slug}-{commit[:10]}"


def _entry_text(bundle: SkillBundle) -> bytes:
    # JSON quoting is valid YAML and avoids hand-built frontmatter escaping.
    name = json.dumps(bundle.name, ensure_ascii=False)
    description = json.dumps(bundle.description, ensure_ascii=False)
    header = f"---\nname: {name}\ndescription: {description}\n---\n"
    return (header + bundle.body).encode("utf-8")


def _files(bundle: SkillBundle) -> dict[str, bytes]:
    files = {"SKILL.md": _entry_text(bundle)}
    aliases: set[str] = {unicodedata.normalize("NFC", "SKILL.md").casefold()}
    for item in bundle.files:
        if item.path == "SKILL.md":
            continue
        alias = unicodedata.normalize("NFC", item.path).casefold()
        if (
            item.path in files
            or item.path == _META
            or item.path.startswith("/")
            or ".." in Path(item.path).parts
            or any(part.startswith(".") for part in Path(item.path).parts)
            or alias in aliases
        ):
            raise DestinationChanged("The reviewed Skill manifest contains an unsafe path.")
        aliases.add(alias)
        files[item.path] = item.content
    files[_META] = json.dumps(
        {"source_url": bundle.source_url, "commit": bundle.commit},
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")
    return files


class WorkspaceSkillDestination:
    """Review and publish Skills below the configured active workspace."""

    def __init__(self, root: Path, workspace_id: str) -> None:
        if not workspace_install_eligible(root, workspace_id):
            raise ValueError("workspace is not eligible for Skill installation")
        self.root = root.resolve(strict=True)
        self.workspace_id = workspace_id
        self._lock = _locks.setdefault(str(self.root), asyncio.Lock())

    async def review(self, bundle: SkillBundle) -> DestinationReview:
        async with self._lock:
            entries = _inventory(self.root)
            matches = tuple(
                item for item in entries if item.skill.name.strip() == bundle.name.strip()
            )
            if len(matches) == 1:
                match = matches[0]
                component = (
                    match.path.name if match.package else _component(bundle.name, bundle.commit)
                )
                target = (
                    Path(match.source) / match.path.relative_to(self.root / match.source)
                    if match.package
                    else Path(match.source) / component
                )
                write_paths = tuple((target / name).as_posix() for name in _files(bundle))
                affected = match.affected
                replaceable = True
                name_matches = (
                    NameMatch(
                        match.skill.id,
                        match.skill.name,
                        match.path.relative_to(self.root).as_posix(),
                    ),
                )
            else:
                source = ".agents/skills"
                target = Path(source) / _component(bundle.name, bundle.commit)
                write_paths = tuple((target / name).as_posix() for name in _files(bundle))
                affected = ()
                replaceable = False
                name_matches = tuple(
                    NameMatch(
                        item.skill.id, item.skill.name, item.path.relative_to(self.root).as_posix()
                    )
                    for item in matches
                )
            revision = _revision(entries, self.root)
            return DestinationReview(revision, write_paths, name_matches, affected, replaceable)

    async def publish(self, preview: InstallPreview, action: InstallAction) -> _Entry:
        async with self._lock:
            entries = _inventory(self.root)
            if _revision(entries, self.root) != preview.destination.revision:
                raise DestinationChanged("The workspace Skill inventory changed. Review again.")
            matches = tuple(
                item for item in entries if item.skill.name.strip() == preview.bundle.name.strip()
            )
            existing = matches[0] if len(matches) == 1 else None
            if action == "replace" and (existing is None or not preview.destination.replaceable):
                raise DestinationChanged("The workspace replacement is no longer available.")
            if action == "create" and matches:
                raise DestinationChanged("A Skill with this name appeared in the workspace.")
            if action not in ("create", "replace"):
                raise DestinationChanged("The requested workspace action is invalid.")
            if existing is None:
                destination = (
                    self.root
                    / ".agents/skills"
                    / _component(preview.bundle.name, preview.bundle.commit)
                )
                source = ".agents/skills"
            else:
                source = existing.source
                if existing.package:
                    destination = existing.path
                else:
                    destination = existing.path.parent / _component(
                        preview.bundle.name, preview.bundle.commit
                    )
            source_root = self.root / source
            source_root.mkdir(parents=True, exist_ok=True)
            if source_root.is_symlink() or not source_root.resolve().is_relative_to(self.root):
                raise DestinationChanged("The workspace Skill source directory is unsafe.")
            if destination.exists() and destination != (existing.path if existing else None):
                raise DestinationChanged("The reviewed workspace package path is occupied.")
            if _aliases(destination) and destination != (existing.path if existing else None):
                raise DestinationChanged(
                    "The reviewed workspace package path has a filesystem alias."
                )
            stage = Path(tempfile.mkdtemp(prefix=".aodev-install-stage-", dir=source_root))
            backup = (
                source_root / f".aodev-install-backup-{os.getpid()}-"
                f"{hashlib.sha256(str(destination).encode()).hexdigest()[:12]}"
            )
            journal = (
                source_root / f".aodev-install-journal-{os.getpid()}-"
                f"{hashlib.sha256(str(destination).encode()).hexdigest()[:12]}.json"
            )
            if backup.exists() or journal.exists():
                shutil.rmtree(stage, ignore_errors=True)
                raise DestinationChanged("An interrupted workspace publication needs recovery.")
            try:
                for relative, content in _files(preview.bundle).items():
                    target = stage / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.is_symlink() or not target.resolve().is_relative_to(stage):
                        raise DestinationChanged("The reviewed manifest contains an unsafe path.")
                    with target.open("xb") as stream:
                        stream.write(content)
                        stream.flush()
                        os.fsync(stream.fileno())
                journal.write_text(
                    json.dumps(
                        {
                            "stage": str(stage),
                            "destination": str(destination),
                            "backup": str(backup),
                            "original": str(existing.path) if existing is not None else None,
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                with journal.open("rb") as stream:
                    os.fsync(stream.fileno())
                _fsync_directory(source_root)
                if existing is not None:
                    await asyncio.to_thread(existing.path.rename, backup)
                await asyncio.to_thread(stage.rename, destination)
                _fsync_directory(destination.parent)
                if existing is not None:
                    _fsync_directory(backup.parent)
                if existing is not None:
                    if backup.is_dir():
                        shutil.rmtree(backup)
                    else:
                        backup.unlink()
                journal.unlink(missing_ok=True)
                _fsync_directory(source_root)
            except BaseException:
                if destination.exists():
                    if destination.is_dir():
                        shutil.rmtree(destination, ignore_errors=True)
                    else:
                        destination.unlink(missing_ok=True)
                if backup.exists() and existing is not None:
                    if existing.path.exists() and existing.path.is_dir():
                        shutil.rmtree(existing.path, ignore_errors=True)
                    elif existing.path.exists():
                        existing.path.unlink(missing_ok=True)
                    backup.rename(existing.path)
                    _fsync_directory(existing.path.parent)
                shutil.rmtree(stage, ignore_errors=True)
                journal.unlink(missing_ok=True)
                raise
            relative = (destination / "SKILL.md").relative_to(self.root / source).as_posix()
            identity = (
                "disk-"
                + hashlib.sha256(
                    f"workspace\0{self.root}\0{source}\0{relative}".encode()
                ).hexdigest()[:24]
            )
            skill = Skill(
                identity,
                preview.bundle.name,
                preview.bundle.description,
                preview.bundle.body,
                files=tuple(
                    SkillFile(item.path, item.content.decode("utf-8"))
                    for item in preview.bundle.files
                    if item.path != "SKILL.md"
                ),
                provenance=SkillProvenance(preview.bundle.source_url, preview.bundle.commit),
            )
            return _Entry(
                skill,
                destination,
                source,
                True,
                tuple(
                    (destination / path).relative_to(self.root).as_posix()
                    for path in _files(preview.bundle)
                ),
            )


def recover_workspace_publications(root: Path) -> None:
    """Restore any interrupted package replacement before disk Skill discovery."""
    try:
        canonical = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return
    for source in _SOURCES:
        base = canonical / source
        if not base.is_dir() or base.is_symlink():
            continue
        for journal in base.glob(".aodev-install-journal-*.json"):
            try:
                record = json.loads(journal.read_text(encoding="utf-8"))
                stage, destination, backup = (
                    Path(record[key]) for key in ("stage", "destination", "backup")
                )
                original = Path(record["original"]) if record.get("original") else None
                if not all(
                    _contained(item.resolve(), canonical) for item in (stage, destination, backup)
                ):
                    continue
                if original is not None and not _contained(original.resolve(), canonical):
                    continue
                if backup.exists():
                    if destination.is_dir():
                        shutil.rmtree(destination)
                    elif destination.exists():
                        destination.unlink()
                    backup.rename(original or destination)
                elif destination.exists():
                    if destination.is_dir():
                        shutil.rmtree(destination)
                    else:
                        destination.unlink()
                shutil.rmtree(stage, ignore_errors=True)
                journal.unlink(missing_ok=True)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                report_server_error("skills", "installation_recovery", error=exc)
                continue
