"""Read-only OpenSpec project support for the HTTP API.

OpenSpec data is files in a project directory plus a globally installed CLI.
This module keeps reads strictly inside the project's own ``openspec``
directory and provides the single bounded process launch used to check the CLI.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import stat
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml
from aodev_core.domain import Project, Session
from aodev_core.openspec import (
    SUPPORTED_OPENSPEC_VERSIONS,
    OpenSpecProbe,
    OpenSpecProbeResult,
    is_supported_openspec_version,
)
from aodev_core.openspec import is_openspec_reference_name as is_openspec_reference_name
from aodev_core.protocols import ProjectManagementStore, ProjectStore, SessionStore
from markdown_it import MarkdownIt

MAX_OPENSPEC_TEXT_BYTES = 1024 * 1024
DEFAULT_PROBE_TIMEOUT_SECONDS = 5.0
DEFAULT_PROBE_CACHE_SECONDS = 30.0
PROBE_OUTPUT_CAP_BYTES = 64 * 1024
FINGERPRINT_MAX_DEPTH = 6
FINGERPRINT_MAX_ENTRIES = 2000
_SAFE_ENVIRONMENT = frozenset(
    {"PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "USER", "SHELL"}
)
_TASK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[([^\]]*)\]\s*(.*?)\s*$")
_CALENDAR_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NUMBERED_SECTION = re.compile(r"([0-9]*[1-9][0-9]*)\.\s")
_KNOWN_SCHEMA = "spec-driven"
_ARTIFACT_FILES = {"proposal": "proposal.md", "design": "design.md", "tasks": "tasks.md"}
_TASK_MARKDOWN = MarkdownIt("commonmark")

# The OpenSpec action catalog exposed by the state read. The command names match
# the project's OpenCode command templates.
OPENSPEC_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("propose", "Propose", "opsx-propose"),
    ("explore", "Explore", "opsx-explore"),
    ("continue", "Continue", "opsx-continue"),
    ("apply", "Apply", "opsx-apply"),
    ("archive", "Archive", "opsx-archive"),
)


class OpenSpecError(Exception):
    """Base class for OpenSpec read and enable failures."""


class OpenSpecUnavailable(OpenSpecError):
    """The project has not enabled OpenSpec support or its root is gone."""


class OpenSpecChangeNotFound(OpenSpecError):
    """The requested change does not exist below the project's root."""


class OpenSpecFileNotFound(OpenSpecError):
    """The requested artifact or delta spec does not exist."""


class OpenSpecArchiveAmbiguous(OpenSpecError):
    """Several archive entries match the former name and date evidence."""

    def __init__(self, candidates: list[dict[str, Any]]) -> None:
        self.candidates = candidates
        super().__init__("Several archive entries match this reference.")


class OpenSpecSectionNotFound(OpenSpecError):
    """The Tasks document has no matching heading."""


class OpenSpecSectionAmbiguous(OpenSpecError):
    """Several Tasks headings have the same section key."""

    def __init__(self, candidates: list[dict[str, Any]]) -> None:
        self.candidates = candidates
        super().__init__("Several Tasks headings match this reference.")


class OpenSpecCliUnavailable(OpenSpecError):
    """The CLI could not be launched or its version could not be read."""


class OpenSpecVersionUnsupported(OpenSpecError):
    """The reported CLI version is outside the supported range."""

    def __init__(self, version: str, supported_range: str) -> None:
        self.version = version
        self.supported_range = supported_range
        super().__init__(
            f"OpenSpec CLI version {version} is outside the supported range {supported_range}."
        )


def _single_line(value: object, limit: int = 500) -> str:
    text = " ".join(str(value).split())
    return text[:limit]


def parse_version_output(stdout: str) -> OpenSpecProbeResult:
    """Interpret ``openspec version --json`` output."""
    try:
        payload = json.loads(stdout)
    except (TypeError, ValueError):
        return OpenSpecProbeResult(
            available=False,
            supported=False,
            detail="OpenSpec CLI output was not valid JSON.",
        )
    if not isinstance(payload, dict):
        return OpenSpecProbeResult(
            available=False,
            supported=False,
            detail="OpenSpec CLI output was not a JSON object.",
        )
    version = payload.get("version")
    if not isinstance(version, str) or not version.strip():
        return OpenSpecProbeResult(
            available=False,
            supported=False,
            detail="OpenSpec CLI did not report a version.",
        )
    install = payload.get("install")
    scope = install.get("scope") if isinstance(install, dict) else None
    if not isinstance(scope, str):
        scope = None
    supported = is_supported_openspec_version(version)
    detail = (
        ""
        if supported
        else f"OpenSpec CLI version {version} is outside the supported range "
        f"{SUPPORTED_OPENSPEC_VERSIONS}."
    )
    return OpenSpecProbeResult(
        available=True,
        supported=supported,
        version=version,
        install_scope=scope,
        detail=detail,
    )


async def _run_version_command(
    project_directory: Path, time_limit: float, output_cap: int
) -> tuple[int, bytes, bytes]:
    environment = {key: value for key, value in os.environ.items() if key in _SAFE_ENVIRONMENT}
    environment.update(
        {
            "CI": "1",
            "NO_COLOR": "1",
            "OPENSPEC_NO_UPDATE_CHECK": "1",
            "OPENSPEC_TELEMETRY_DISABLED": "1",
            "DO_NOT_TRACK": "1",
        }
    )
    process = await asyncio.create_subprocess_exec(
        "openspec",
        "version",
        "--json",
        cwd=str(project_directory),
        env=environment,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=time_limit)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise
    return process.returncode or 0, stdout[: output_cap + 1], stderr[: output_cap + 1]


class OpenSpecCliProbe:
    """Checks ``openspec version --json`` with a bounded launch and short cache."""

    def __init__(
        self,
        *,
        timeout: float = DEFAULT_PROBE_TIMEOUT_SECONDS,
        cache_seconds: float = DEFAULT_PROBE_CACHE_SECONDS,
        output_cap: int = PROBE_OUTPUT_CAP_BYTES,
        runner: Any = None,
    ) -> None:
        self._timeout = timeout
        self._cache_seconds = cache_seconds
        self._output_cap = output_cap
        self._runner = runner or _run_version_command
        self._cache: dict[str, tuple[float, OpenSpecProbeResult]] = {}

    async def check(self, project_directory: str, *, refresh: bool = False) -> OpenSpecProbeResult:
        key = await asyncio.to_thread(os.path.realpath, project_directory)
        now = time.monotonic()
        cached = self._cache.get(key)
        if not refresh and cached is not None and cached[0] > now:
            return cached[1]
        result = await self._probe(Path(key))
        self._cache[key] = (now + self._cache_seconds, result)
        return result

    async def _probe(self, directory: Path) -> OpenSpecProbeResult:
        try:
            returncode, stdout, stderr = await self._runner(
                directory, self._timeout, self._output_cap
            )
        except TimeoutError:
            return OpenSpecProbeResult(
                available=False,
                supported=False,
                detail="OpenSpec CLI did not respond before the timeout.",
            )
        except (OSError, ValueError):
            return OpenSpecProbeResult(
                available=False,
                supported=False,
                detail="OpenSpec CLI could not be launched.",
            )
        if len(stdout) > self._output_cap or len(stderr) > self._output_cap:
            return OpenSpecProbeResult(
                available=False,
                supported=False,
                detail="OpenSpec CLI output exceeded the size limit.",
            )
        if returncode != 0:
            detail = _single_line(stderr.decode("utf-8", "replace")) or (
                f"OpenSpec CLI exited with status {returncode}."
            )
            return OpenSpecProbeResult(available=False, supported=False, detail=detail)
        return parse_version_output(stdout.decode("utf-8", "replace"))


class StubOpenSpecProbe:
    """Deterministic probe for tests and process-free conformance."""

    def __init__(
        self,
        results: Mapping[str, OpenSpecProbeResult] | None = None,
        default: OpenSpecProbeResult | None = None,
    ) -> None:
        self._results = dict(results or {})
        self._default = default or OpenSpecProbeResult(
            available=True,
            supported=True,
            version="2.5.0",
            install_scope="standalone",
        )

    def set(self, directory: str, result: OpenSpecProbeResult) -> None:
        self._results[directory] = result

    async def check(self, project_directory: str, *, refresh: bool = False) -> OpenSpecProbeResult:
        return self._results.get(Path(project_directory).name, self._default)


class ConformanceOpenSpecProbe:
    """Fixture probe keyed by the documented conformance directory names."""

    async def check(self, project_directory: str, *, refresh: bool = False) -> OpenSpecProbeResult:
        name = Path(project_directory).name
        if name.endswith("-no-cli"):
            return OpenSpecProbeResult(
                available=False,
                supported=False,
                detail="OpenSpec CLI could not be launched.",
            )
        if name.endswith("-unsupported"):
            return OpenSpecProbeResult(
                available=True,
                supported=False,
                version="1.16.1",
                install_scope="standalone",
                detail=(
                    "OpenSpec CLI version 1.16.1 is outside the supported range "
                    f"{SUPPORTED_OPENSPEC_VERSIONS}."
                ),
            )
        return OpenSpecProbeResult(
            available=True,
            supported=True,
            version="2.5.0",
            install_scope="standalone",
        )


@dataclass(frozen=True, slots=True)
class OpenSpecActionCandidate:
    id: str
    label: str
    command: str
    available: bool
    reason: str | None = None


def action_payloads(templates: Mapping[str, object], *, exec_enabled: bool) -> list[dict[str, Any]]:
    """Report each known action with availability and an unavailable reason."""
    actions: list[dict[str, Any]] = []
    for action_id, label, template_name in OPENSPEC_ACTIONS:
        command = f"/{template_name}"
        if template_name not in templates:
            actions.append(
                {
                    "id": action_id,
                    "label": label,
                    "command": command,
                    "available": False,
                    "reason": f"No command template named {template_name}.",
                }
            )
            continue
        if not exec_enabled:
            actions.append(
                {
                    "id": action_id,
                    "label": label,
                    "command": command,
                    "available": False,
                    "reason": "Workspace execution is disabled.",
                }
            )
            continue
        actions.append(
            {
                "id": action_id,
                "label": label,
                "command": command,
                "available": True,
            }
        )
    return actions


def _is_safe_entry(parent: Path, name: str) -> Path | None:
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        return None
    path = parent / name
    try:
        info = path.lstat()
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode):
        return None
    return path


def _safe_directory(parent: Path, name: str) -> Path | None:
    path = _is_safe_entry(parent, name)
    if path is None:
        return None
    try:
        if not stat.S_ISDIR(path.lstat().st_mode):
            return None
    except OSError:
        return None
    return path


def _safe_file(parent: Path, name: str) -> Path | None:
    path = _is_safe_entry(parent, name)
    if path is None:
        return None
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
    except OSError:
        return None
    return path


def _read_text(path: Path) -> str:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise OpenSpecFileNotFound(path.name) from exc
    try:
        data = os.read(descriptor, MAX_OPENSPEC_TEXT_BYTES + 1)
    finally:
        os.close(descriptor)
    truncated = len(data) > MAX_OPENSPEC_TEXT_BYTES
    text = data[:MAX_OPENSPEC_TEXT_BYTES].decode("utf-8", "replace")
    return f"{text}\n[truncated]\n" if truncated else text


def _modified_at(path: Path) -> str | None:
    try:
        latest = path.stat().st_mtime
        for entry in path.iterdir():
            try:
                if not entry.is_symlink():
                    latest = max(latest, entry.stat().st_mtime)
            except OSError:
                continue
    except OSError:
        return None
    return datetime.fromtimestamp(latest, tz=UTC).isoformat().replace("+00:00", "Z")


class _MetadataLoader(yaml.SafeLoader):
    """Keep other metadata readable when a YAML timestamp is invalid."""

    def construct_timestamp(self, node: yaml.Node) -> date | None:
        value = self.construct_scalar(node)
        if not self.timestamp_regexp.fullmatch(value):
            return None
        try:
            return self.construct_yaml_timestamp(node)
        except ValueError:
            return None


_MetadataLoader.add_constructor("tag:yaml.org,2002:timestamp", _MetadataLoader.construct_timestamp)


def _creation_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _CALENDAR_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def _metadata(change_dir: Path) -> dict[str, Any]:
    path = _safe_file(change_dir, ".openspec.yaml")
    if path is None:
        return {}
    try:
        data = yaml.load(_read_text(path), Loader=_MetadataLoader)
    except (OSError, yaml.YAMLError, OpenSpecFileNotFound):
        return {}
    return data if isinstance(data, dict) else {}


def _task_items(change_dir: Path) -> tuple[list[dict[str, Any]], int, int]:
    path = _safe_file(change_dir, "tasks.md")
    if path is None:
        return [], 0, 0
    try:
        text = _read_text(path)
    except OpenSpecFileNotFound:
        return [], 0, 0
    tasks: list[dict[str, Any]] = []
    completed = 0
    for number, line in enumerate(text.splitlines(), start=1):
        match = _TASK.match(line)
        if match is None:
            continue
        marker = match.group(1).strip()
        task_text = match.group(2)
        if len(marker) > 1:
            continue
        is_complete = marker in {"x", "X"}
        completed += int(is_complete)
        tasks.append(
            {
                "text": task_text,
                "completed": is_complete,
                "line": number,
            }
        )
    return tasks, completed, len(tasks)


def _task_sections(text: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    tokens = _TASK_MARKDOWN.parse(text)
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.markup != "##" or token.level != 0:
            continue
        heading = tokens[index + 1].content.strip()
        if not heading or token.map is None:
            continue
        number = _NUMBERED_SECTION.match(heading)
        sections.append(
            {
                "key": number[1] if number is not None else heading,
                "heading": heading,
                "line": token.map[0] + 1,
            }
        )
    return sections


def _delta_capabilities(change_dir: Path) -> list[str]:
    specs = _safe_directory(change_dir, "specs")
    if specs is None:
        return []
    capabilities: list[str] = []
    try:
        entries = sorted(specs.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    for entry in entries:
        capability = _safe_directory(specs, entry.name)
        if capability is None or _safe_file(capability, "spec.md") is None:
            continue
        capabilities.append(entry.name)
    return capabilities


def _artifact_path(change_dir: Path, artifact: str) -> Path:
    filename = _ARTIFACT_FILES.get(artifact)
    path = _safe_file(change_dir, filename) if filename is not None else None
    if path is None:
        raise OpenSpecFileNotFound(artifact)
    return path


def _delta_path(change_dir: Path, capability: str, *, exact: bool = False) -> Path:
    specs = _safe_directory(change_dir, "specs")
    directory = _safe_directory(specs, capability) if specs is not None else None
    if directory is not None and exact and not _has_exact_name(directory):
        raise OpenSpecFileNotFound(capability)
    path = _safe_file(directory, "spec.md") if directory is not None else None
    if path is None:
        raise OpenSpecFileNotFound(capability)
    return path


def _has_exact_name(path: Path) -> bool:
    # A case-insensitive filesystem can find a differently spelled directory.
    try:
        with os.scandir(path.parent) as entries:
            return any(entry.name == path.name for entry in entries)
    except OSError:
        return False


def _artifact_payloads(
    change_dir: Path, *, schema: str | None, skip_specs: bool, capabilities: list[str]
) -> list[dict[str, Any]]:
    known = schema == _KNOWN_SCHEMA
    present = {
        "proposal": _safe_file(change_dir, "proposal.md") is not None,
        "specs": bool(capabilities),
        "design": _safe_file(change_dir, "design.md") is not None,
        "tasks": _safe_file(change_dir, "tasks.md") is not None,
    }
    artifacts: list[dict[str, Any]] = []
    for artifact_id in ("proposal", "specs", "design", "tasks"):
        if not known:
            status = "unknown"
        elif artifact_id == "specs" and skip_specs:
            status = "skipped"
        else:
            status = "done" if present[artifact_id] else "pending"
        artifacts.append({"id": artifact_id, "present": present[artifact_id], "status": status})
    return artifacts


def _change_names(base: Path) -> list[str]:
    if base is None:
        return []
    names: list[str] = []
    try:
        entries = sorted(base.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    for entry in entries:
        if entry.name == "archive":
            continue
        if _safe_directory(base, entry.name) is not None:
            names.append(entry.name)
    return names


async def eligible_openspec(
    project: Project, probe: OpenSpecProbe
) -> tuple[Path, OpenSpecProbeResult]:
    if not project.openspec_enabled or project.directory is None:
        raise OpenSpecUnavailable("OpenSpec support is not enabled for this project.")
    root = Path(project.directory)
    if not await asyncio.to_thread(root.is_dir):
        raise OpenSpecUnavailable("Project directory is not available.")
    compatibility = await probe.check(str(root))
    if not compatibility.available:
        raise OpenSpecCliUnavailable(compatibility.detail)
    if not compatibility.supported:
        raise OpenSpecVersionUnsupported(
            compatibility.version or "unknown", compatibility.supported_range
        )
    return root, compatibility


@dataclass(frozen=True, slots=True)
class OpenSpecArchiveOccurrence:
    name: str
    created: date | None
    archived_on: date | None


class OpenSpecReader:
    """Reads a project's OpenSpec tree without leaving its own directory."""

    def __init__(self, project_root: Path) -> None:
        self._project_root = project_root
        self._root = _safe_directory(project_root, "openspec")

    def _require_root(self) -> Path:
        if self._root is None:
            raise OpenSpecUnavailable("project has no accessible openspec directory")
        return self._root

    def _changes_base(self) -> Path | None:
        return _safe_directory(self._require_root(), "changes")

    def _archive_base(self) -> Path | None:
        changes = self._changes_base()
        return _safe_directory(changes, "archive") if changes is not None else None

    def _change_dir(self, name: str, *, archived: bool) -> Path:
        base = self._archive_base() if archived else self._changes_base()
        change = _safe_directory(base, name) if base is not None else None
        if change is None:
            raise OpenSpecChangeNotFound(name)
        return change

    def _archive_occurrences(
        self, name: str, *, strict: bool = False
    ) -> Iterator[tuple[Path, OpenSpecArchiveOccurrence]]:
        archive = self._archive_base()
        if archive is None:
            if strict and (changes := self._changes_base()) is not None:
                try:
                    (changes / "archive").lstat()
                except FileNotFoundError:
                    return
                except OSError as exc:
                    raise OpenSpecUnavailable("OpenSpec archive is not accessible.") from exc
                raise OpenSpecUnavailable("OpenSpec archive is not an accessible directory.")
            return
        try:
            entries = sorted(archive.iterdir())
        except OSError as exc:
            if strict:
                raise OpenSpecUnavailable("OpenSpec archive is not accessible.") from exc
            return
        for entry in entries:
            candidate = entry.name
            if candidate == "archive" or not is_openspec_reference_name(candidate):
                continue
            archived_on = _creation_date(candidate[:10])
            if candidate != name and (candidate[10:] != f"-{name}" or archived_on is None):
                continue
            change_dir = _safe_directory(archive, candidate)
            if change_dir is None:
                continue
            declared = _creation_date(_metadata(change_dir).get("created"))
            yield (
                change_dir,
                OpenSpecArchiveOccurrence(
                    candidate, declared, None if candidate == name else archived_on
                ),
            )

    def archive_occurrences(self, name: str) -> tuple[OpenSpecArchiveOccurrence, ...]:
        """Find same-name entries, including archives with no board references."""
        return tuple(item for _, item in self._archive_occurrences(name, strict=True))

    def _lookup_archive(self, name: str, created: date | None) -> tuple[Path, date | None]:
        matches = [
            (path, item.created)
            for path, item in self._archive_occurrences(name)
            if created is None or item.created is None or item.created == created
        ]
        if len(matches) > 1:
            raise OpenSpecArchiveAmbiguous(
                [{"name": directory.name, "created": declared} for directory, declared in matches]
            )
        if not matches:
            raise OpenSpecChangeNotFound(name)
        return matches[0]

    def summary(self, change_dir: Path) -> dict[str, Any]:
        metadata = _metadata(change_dir)
        schema = metadata.get("schema")
        schema = schema if isinstance(schema, str) else None
        skip_specs = metadata.get("skip_specs") is True
        capabilities = _delta_capabilities(change_dir)
        _, completed, total = _task_items(change_dir)
        return {
            "name": change_dir.name,
            "modified_at": _modified_at(change_dir),
            "schema": schema,
            "created": _creation_date(metadata.get("created")),
            "artifacts": _artifact_payloads(
                change_dir, schema=schema, skip_specs=skip_specs, capabilities=capabilities
            ),
            "completed_tasks": completed,
            "total_tasks": total,
        }

    def state(self, actions: list[dict[str, Any]]) -> dict[str, Any]:
        changes_base = self._changes_base()
        names = _change_names(changes_base) if changes_base is not None else []
        changes: list[dict[str, Any]] = []
        for name in names:
            change = _safe_directory(changes_base, name)
            if change is not None:
                changes.append(self.summary(change))
        return {"changes": changes, "actions": actions}

    def list_archive(self) -> list[dict[str, Any]]:
        archive = self._archive_base()
        names = _change_names(archive) if archive is not None else []
        changes: list[dict[str, Any]] = []
        for name in names:
            change = _safe_directory(archive, name)
            if change is not None:
                changes.append(self.summary(change))
        return changes

    def detail(self, name: str, *, archived: bool = False) -> dict[str, Any]:
        change_dir = self._change_dir(name, archived=archived)
        metadata = _metadata(change_dir)
        schema = metadata.get("schema")
        schema = schema if isinstance(schema, str) else None
        goal = metadata.get("goal")
        capabilities = _delta_capabilities(change_dir)
        tasks, completed, total = _task_items(change_dir)
        return {
            "name": change_dir.name,
            "modified_at": _modified_at(change_dir),
            "schema": schema,
            "created": _creation_date(metadata.get("created")),
            "goal": goal if isinstance(goal, str) else None,
            "skip_specs": metadata.get("skip_specs") is True,
            "artifacts": _artifact_payloads(
                change_dir,
                schema=schema,
                skip_specs=metadata.get("skip_specs") is True,
                capabilities=capabilities,
            ),
            "tasks": tasks,
            "completed_tasks": completed,
            "total_tasks": total,
            "delta_capabilities": capabilities,
        }

    def read_artifact(self, name: str, artifact: str, *, archived: bool = False) -> dict[str, Any]:
        change_dir = self._change_dir(name, archived=archived)
        path = _artifact_path(change_dir, artifact)
        text = _read_text(path)
        result: dict[str, Any] = {"path": path.name, "text": text}
        if artifact == "tasks":
            result["sections"] = _task_sections(text)
        return result

    def read_delta_spec(
        self, name: str, capability: str, *, archived: bool = False
    ) -> dict[str, Any]:
        change_dir = self._change_dir(name, archived=archived)
        path = _delta_path(change_dir, capability)
        return {"path": f"specs/{capability}/spec.md", "text": _read_text(path)}

    def resolve_reference(
        self,
        name: str,
        *,
        archived: bool = False,
        artifact: str | None = None,
        capability: str | None = None,
        section: str | None = None,
        lookup_archive: bool = False,
        created: date | None = None,
    ) -> dict[str, Any]:
        """Select a change, then check its target using the bounded artifact reads."""
        if not is_openspec_reference_name(name):
            raise OpenSpecChangeNotFound(name)
        if lookup_archive:
            change_dir, declared = self._lookup_archive(name, created)
            archived = True
        else:
            if not archived and name == "archive":
                raise OpenSpecChangeNotFound(name)
            change_dir = self._change_dir(name, archived=archived)
            if not _has_exact_name(change_dir):
                raise OpenSpecChangeNotFound(name)
            declared = _creation_date(_metadata(change_dir).get("created"))
        reference: dict[str, Any] = {"change": change_dir.name, "archived": archived}
        result = {"reference": reference, "created": declared}
        if artifact is not None:
            reference["artifact"] = artifact
            if artifact != "specs":
                text = _read_text(_artifact_path(change_dir, artifact))
                if section is not None:
                    matches = [item for item in _task_sections(text) if item["key"] == section]
                    if not matches:
                        raise OpenSpecSectionNotFound("No Tasks heading matches this section key.")
                    if len(matches) > 1:
                        raise OpenSpecSectionAmbiguous(matches)
                    reference["section"] = section
                    result["section"] = matches[0]
            elif capability is not None:
                if not is_openspec_reference_name(capability):
                    raise OpenSpecFileNotFound(capability)
                _read_text(_delta_path(change_dir, capability, exact=True))
                reference["capability"] = capability
        return result


def openspec_fingerprint(project_root: Path) -> str | None:
    """Hash a bounded view of the project's OpenSpec tree.

    Relative paths, sizes and nanosecond modification times are enough to see a
    write without reading file contents. Symbolic links are not followed and
    the walk stops at a fixed depth and entry count.
    """
    root = _safe_directory(project_root, "openspec")
    if root is None:
        return None
    digest = hashlib.sha256()
    entries = 0
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack and entries < FINGERPRINT_MAX_ENTRIES:
        directory, depth = stack.pop()
        try:
            children = sorted(directory.iterdir(), key=lambda item: item.name)
        except OSError:
            continue
        for child in children:
            if entries >= FINGERPRINT_MAX_ENTRIES:
                break
            try:
                info = child.lstat()
            except OSError:
                continue
            if stat.S_ISLNK(info.st_mode):
                continue
            entries += 1
            relative = child.relative_to(root).as_posix()
            digest.update(f"{relative}\0{info.st_size}\0{info.st_mtime_ns}\n".encode())
            if stat.S_ISDIR(info.st_mode) and depth < FINGERPRINT_MAX_DEPTH:
                stack.append((child, depth + 1))
    return digest.hexdigest()


class OpenSpecChangeObserver:
    """Records ``openspec.updated`` when a turn's tool calls change the tree."""

    def __init__(
        self, store: SessionStore, reconcile: Callable[[Project], Awaitable[None]] | None = None
    ) -> None:
        self._store = store
        self._reconcile = reconcile
        self._fingerprints: dict[str, str | None] = {}

    async def baseline(self, project_id: str, project_root: Path) -> None:
        self._fingerprints[project_id] = await asyncio.to_thread(openspec_fingerprint, project_root)

    async def observe(self, session: Session) -> None:
        if session.project_id is None or not isinstance(self._store, ProjectStore):
            return
        try:
            project = await self._store.get_project(session.project_id)
        except LookupError:
            return
        if not project.openspec_enabled or project.directory is None:
            return
        if not isinstance(self._store, ProjectManagementStore):
            return
        root = Path(project.directory)
        fingerprint = await asyncio.to_thread(openspec_fingerprint, root)
        previous = self._fingerprints.get(project.id)
        if previous is None:
            self._fingerprints[project.id] = fingerprint
            return
        if fingerprint == previous:
            return
        self._fingerprints[project.id] = fingerprint
        await self._store.record_openspec_event(project.id)
        if self._reconcile is not None:
            await self._reconcile(project)
