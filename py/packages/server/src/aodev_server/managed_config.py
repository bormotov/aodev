"""Layered startup configuration with per-option provenance.

This module deliberately keeps file values separate from process overrides so
the file layer can later be persisted without capturing one-off settings.
"""

from __future__ import annotations

import copy
import fcntl
import os
import stat
import tempfile
import tomllib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, time
from pathlib import Path
from typing import Any

from aodev_core.logging import DEFAULT_LOG_FILE, DEFAULT_LOG_LEVEL, setup_logging
from aodev_core.memory import DEFAULT_MEMORY_DIGEST_BUDGET_BYTES
from aodev_core.repetition import DEFAULT_MIN_FRAGMENT_LENGTH, DEFAULT_REPEAT_COUNT
from loguru import logger

from aodev_server.config import (
    DEFAULT_SERVER_CANCEL_WAIT_SECONDS,
    DEFAULT_SERVER_CORS_ORIGINS,
    DEFAULT_SERVER_EVENT_RETENTION_SECONDS,
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_MAX_EVENTS_PER_TURN,
    DEFAULT_SERVER_MAX_REQUEST_BYTES,
    DEFAULT_SERVER_MAX_RETAINED_TURNS,
    DEFAULT_SERVER_PORT,
    DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS,
    DEFAULT_SERVER_TOKEN_ENV,
    DEFAULT_SERVER_WEB_PALETTE,
    ConfigError,
)
from aodev_server.config_redaction import audit_value
from aodev_server.config_validation import (
    ConfigOptionError,
    validate_backend_options,
    validate_file_options,
)

Source = str


@dataclass(frozen=True, slots=True)
class ResolvedConfiguration:
    """File-layer and effective values captured from one startup resolution."""

    data_dir: Path
    managed_path: Path
    file_values: dict[str, Any]
    values: dict[str, Any]
    sources: dict[tuple[str, ...], Source]
    read_sources: tuple[tuple[str, str], ...]
    file_snapshots: tuple[tuple[str, str], ...]
    changes: tuple[ConfigurationChange, ...]
    startup_sources: tuple[StartupSource, ...]
    default_db_path: Path
    managed_values: dict[str, Any]
    managed_revision: ManagedFileRevision
    explicit_layers: tuple[tuple[str, dict[str, Any]], ...]
    environment_presence: Mapping[str, bool]
    process_overrides: dict[tuple[str, ...], Any]

    def get(self, *path: str, default: Any = None) -> Any:
        value: Any = self.values
        for part in path:
            if not isinstance(value, Mapping) or part not in value:
                return default
            value = value[part]
        return value

    def source(self, *path: str) -> Source:
        return self.sources.get(tuple(path), "built-in default")


@dataclass(frozen=True, slots=True)
class ConfigurationChange:
    path: tuple[str, ...]
    previous: Any
    value: Any
    source: str


@dataclass(frozen=True, slots=True)
class StartupSource:
    """One ordered startup layer, from lowest to highest precedence."""

    kind: str
    """Layer kind: ``defaults``, ``managed``, ``config``, ``env`` or ``cli``."""

    location: str | None
    """Absolute path used at resolution for file layers; ``None`` for defaults, env and CLI."""

    used: bool
    """Whether startup read the file or applied the layer."""


def config_options(value: Mapping[str, Any], prefix: tuple[str, ...] = ()):
    for key, child in value.items():
        path = (*prefix, str(key))
        if isinstance(child, Mapping):
            yield from config_options(child, path)
        elif path and path[0] == "backends" and isinstance(child, list):
            for entry in child:
                if isinstance(entry, Mapping) and "id" in entry:
                    backend_id = str(entry["id"])
                    for name, option in entry.items():
                        if name != "id":
                            yield ("backends", backend_id, str(name)), option
        else:
            yield path, child


def _record_layer(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    source: str,
    records: list[ConfigurationChange],
) -> None:
    previous = dict(config_options(before))
    current = dict(config_options(after))
    for path, value in current.items():
        old = previous.get(path)
        if path in previous and old == value:
            continue
        records.append(ConfigurationChange(path, old, value, source))


def _defaults(data_dir: Path) -> dict[str, Any]:
    return {
        "storage": {},
        "memory": {
            "path": str(data_dir / "memory.db"),
            "digest_budget_bytes": DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
            "save_on_events": False,
        },
        "logging": {"file": str(DEFAULT_LOG_FILE), "level": DEFAULT_LOG_LEVEL},
        "repetition_detection": {
            "min_fragment_length": DEFAULT_MIN_FRAGMENT_LENGTH,
            "repeat_count": DEFAULT_REPEAT_COUNT,
        },
        "server": {
            "host": DEFAULT_SERVER_HOST,
            "port": DEFAULT_SERVER_PORT,
            "token_env": DEFAULT_SERVER_TOKEN_ENV,
            "cors_origins": list(DEFAULT_SERVER_CORS_ORIGINS),
            "event_retention_seconds": DEFAULT_SERVER_EVENT_RETENTION_SECONDS,
            "max_retained_turns": DEFAULT_SERVER_MAX_RETAINED_TURNS,
            "max_events_per_turn": DEFAULT_SERVER_MAX_EVENTS_PER_TURN,
            "max_request_bytes": DEFAULT_SERVER_MAX_REQUEST_BYTES,
            "cancel_wait_seconds": DEFAULT_SERVER_CANCEL_WAIT_SECONDS,
            "shutdown_grace_seconds": DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS,
            "web_palette": DEFAULT_SERVER_WEB_PALETTE,
        },
        "workspace": {"exec_enabled": False, "edit_enabled": False, "write_enabled": False},
        "disk_skills": {
            "built_in_roots": [str(Path(__file__).resolve().with_name("built_in_skills"))],
            "workspace_roots": [],
            "project_roots": [],
        },
        "backends": [
            {"id": "stub", "kind": "stub"},
            {
                "id": "ollama-local",
                "kind": "ollama",
                "base_url": "http://localhost:11434",
                "model": None,
                "connect_timeout": 5.0,
                "read_timeout": 300.0,
            },
            {
                "id": "llamacpp-local",
                "kind": "llamacpp",
                "model_path": None,
                "model": None,
                "n_ctx": 4096,
                "n_gpu_layers": -1,
                "n_batch": 512,
                "n_threads": None,
                "seed": -1,
                "supports_tools": False,
                "verbose": False,
            },
            {
                "id": "apple-fm",
                "kind": "apple-fm",
                "model": None,
                "max_sessions": 16,
            },
        ],
    }


def _leaves(value: Any, prefix: tuple[str, ...] = ()):
    if isinstance(value, Mapping):
        for key, child in value.items():
            yield from _leaves(child, (*prefix, str(key)))
    else:
        yield prefix, value


def _merge(
    target: dict[str, Any],
    layer: Mapping[str, Any],
    source: str,
    sources: dict[tuple[str, ...], Source],
    prefix: tuple[str, ...] = (),
) -> None:
    for key, value in layer.items():
        key = str(key)
        path = (*prefix, key)
        if key == "backends" and not prefix:
            target[key] = _merge_backends(target.get(key, []), value, source, sources)
            continue
        if isinstance(value, Mapping):
            current = target.get(key)
            if not isinstance(current, dict):
                current = {}
                target[key] = current
            _merge(current, value, source, sources, path)
        else:
            target[key] = value
            sources[path] = source


def _merge_backends(
    existing: Any,
    entries: Any,
    source: str,
    sources: dict[tuple[str, ...], Source],
) -> list[dict[str, Any]]:
    """Merge backend array tables by id, rejecting ambiguous source entries."""
    if not isinstance(entries, list):
        raise ConfigError(f"{source}: 'backends' must be an array of tables")
    merged = {
        entry["id"]: dict(entry) for entry in existing if isinstance(entry, dict) and "id" in entry
    }
    kind_defaults = {entry["kind"]: entry for entry in _defaults(Path("data"))["backends"]}
    seen: set[str] = set()
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, Mapping):
            raise ConfigError(f"{source}: backend #{index} must be a table")
        backend_id = entry.get("id")
        kind = entry.get("kind")
        if not isinstance(backend_id, str) or not backend_id:
            raise ConfigError(f"{source}: backend #{index} must have a non-empty string 'id'")
        if backend_id in seen:
            raise ConfigError(f"{source}: duplicate backend id {backend_id!r}")
        seen.add(backend_id)
        previous = merged.get(backend_id)
        if previous is None and (not isinstance(kind, str) or not kind):
            raise ConfigOptionError(("backends", backend_id, "kind"), "required option")
        if kind is not None and (not isinstance(kind, str) or not kind):
            raise ConfigError(f"{source}: backend {backend_id!r} has an invalid 'kind'")
        if previous is not None and (kind is None or kind == previous.get("kind")):
            current = previous
        else:
            # Kind changed (or a new backend with an explicit kind): reset to
            # kind defaults and discard stale per-option provenance from the
            # previous kind so a backend changing kind never inherits the
            # earlier kind's source labels.
            current = copy.deepcopy(kind_defaults.get(kind, {"kind": kind}))
            current["id"] = backend_id
            if previous is not None:
                if "enabled" in previous:
                    current["enabled"] = previous["enabled"]
                for option in previous:
                    if option not in {"id", "kind", "enabled"}:
                        sources.pop(("backends", backend_id, option), None)
                sources.pop(("backends", backend_id, "kind"), None)
                sources.pop(("backends", backend_id, "id"), None)
        for option, option_value in entry.items():
            if option not in {"id", "kind"}:
                current[str(option)] = option_value
                sources[("backends", backend_id, str(option))] = source
        if kind is not None:
            current["kind"] = kind
            sources[("backends", backend_id, "kind")] = source
        sources[("backends", backend_id, "id")] = source
        merged[backend_id] = current
    return list(merged.values())


def _read(path: Path, source: str) -> dict[str, Any]:
    data, _text = _read_with_text(path, source)
    return data


def _read_with_text(path: Path, source: str) -> tuple[dict[str, Any], str]:
    try:
        raw = path.read_text(encoding="utf-8")
        data = tomllib.loads(raw)
    except OSError as exc:
        raise ConfigError(f"cannot read configuration file {path}: {exc}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{source}: configuration must be a TOML table")
    return data, raw


def _parse_env(name: str, value: str, exemplar: Any) -> Any:
    try:
        if isinstance(exemplar, bool):
            lowered = value.lower()
            if lowered not in {"true", "false", "1", "0"}:
                raise ValueError("expected true or false")
            return lowered in {"true", "1"}
        if isinstance(exemplar, int):
            return int(value)
        if isinstance(exemplar, (list, tuple)):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value
    except ValueError as exc:
        raise ConfigError(f"{name}: invalid value: {exc}") from None


def replay_configuration_logs(resolved: ResolvedConfiguration) -> None:
    """Emit captured source and option records after Loguru has been configured."""
    logger.info("read config from built-in defaults")
    for _kind, source in resolved.read_sources:
        logger.info("read config from {}", source)
    for change in resolved.changes:
        option = ".".join(change.path)
        logger.info(
            "config option={} old={} new={} source={}",
            option,
            audit_value(change.path, change.previous),
            audit_value(change.path, change.value),
            change.source,
        )
    for entry in resolved.values.get("backends", []):
        logger.info("backend configured id={} kind={}", entry.get("id"), entry.get("kind"))


def setup_resolved_logging(resolved: ResolvedConfiguration, *, console: bool = False) -> None:
    """Configure the shared sinks from resolved settings, then replay records."""
    logging = resolved.values.get("logging", {})
    setup_logging(
        logging.get("file", DEFAULT_LOG_FILE),
        logging.get("level", DEFAULT_LOG_LEVEL),
        console=console,
    )
    replay_configuration_logs(resolved)


def _toml_key(value: str) -> str:
    if value.isascii() and value.replace("_", "").replace("-", "").isalnum():
        return value
    return _toml_string(value)


def _toml_string(value: str) -> str:
    import json

    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, Mapping):
        fields = (
            f"{_toml_key(str(key))} = {_toml_value(item)}" for key, item in sorted(value.items())
        )
        return "{ " + ", ".join(fields) + " }"
    raise ConfigError(f"unsupported TOML value type: {type(value).__name__}")


def _without_unset(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _without_unset(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_without_unset(item) for item in value if item is not None]
    return value


def render_managed_toml(data: Mapping[str, Any]) -> str:
    """Render validated file-layer values as stable, ordinary TOML."""
    document = _without_unset(data)
    lines = [
        "# Managed by aodev. This file is rewritten automatically; manual edits may be lost.",
        "",
    ]

    def emit_table(table: Mapping[str, Any], prefix: tuple[str, ...] = ()) -> None:
        scalars = [
            (key, value)
            for key, value in sorted(table.items())
            if not isinstance(value, Mapping)
            and not (
                isinstance(value, list)
                and value
                and all(isinstance(item, Mapping) for item in value)
            )
        ]
        nested = [
            (key, value) for key, value in sorted(table.items()) if isinstance(value, Mapping)
        ]
        for key, value in scalars:
            lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
        for key, value in nested:
            child = (*prefix, str(key))
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(f"[{'.'.join(_toml_key(part) for part in child)}]")
            emit_table(value, child)
        for key, value in sorted(table.items()):
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(item, Mapping) for item in value)
            ):
                continue
            for entry in value:
                if lines and lines[-1] != "":
                    lines.append("")
                child = (*prefix, str(key))
                lines.append(f"[[{'.'.join(_toml_key(part) for part in child)}]]")
                emit_table(entry, child)

    emit_table(document)
    return "\n".join(lines).rstrip() + "\n"


@contextmanager
def managed_configuration_lock(path: Path) -> Iterator[None]:
    """Hold an interprocess lock for one managed store path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+b") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True, slots=True)
class ManagedFileRevision:
    """Bytes and publication identity captured from a single file descriptor."""

    content: bytes | None
    identity: tuple[int, ...] = ()

    def parse(self) -> dict[str, Any]:
        if self.content is None:
            return {}
        try:
            return tomllib.loads(self.content.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise ConfigError("invalid managed TOML") from exc


class ManagedRevisionConflict(ConfigError):
    """Another writer changed the managed file."""


def _file_identity(info: os.stat_result) -> tuple[int, ...]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_managed_revision(path: Path) -> ManagedFileRevision:
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ConfigError(f"managed configuration is not a regular file: {path}")
            content = source.read()
            after = os.fstat(source.fileno())
    except FileNotFoundError:
        return ManagedFileRevision(None)
    except OSError as exc:
        raise ConfigError(f"cannot read managed configuration {path}: {exc}") from None
    if _file_identity(before) != _file_identity(after):
        raise ManagedRevisionConflict("managed configuration changed during the read")
    return ManagedFileRevision(content, _file_identity(after))


def _stage_bytes(directory: Path, content: bytes) -> Path:
    path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=".aodev-config-", dir=directory, delete=False
        ) as staged:
            path = Path(staged.name)
            staged.write(content)
            staged.flush()
            os.fsync(staged.fileno())
        return path
    except OSError:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def _numbered_backups(path: Path) -> list[tuple[int, Path]]:
    prefix = path.name + ".bak-"
    backups = []
    for backup in path.parent.glob(prefix + "*"):
        suffix = backup.name.removeprefix(prefix)
        if suffix.isascii() and suffix.isdecimal():
            backups.append((int(suffix), backup))
    return sorted(backups)


def _check_explicit_aliases(path: Path, explicit_paths: tuple[Path, ...]) -> None:
    for candidate in explicit_paths:
        same_inode = False
        try:
            same_inode = candidate.samefile(path)
        except FileNotFoundError:
            pass
        if same_inode or candidate.resolve() == path.resolve():
            raise ConfigError(
                f"explicit config source {candidate} aliases managed destination {path}"
            )


@dataclass(frozen=True, slots=True)
class ManagedPublication:
    revision: ManagedFileRevision
    outcome: str
    backup: str


def publish_managed_configuration(
    path: Path,
    current: ManagedFileRevision,
    content: bytes,
    explicit_paths: tuple[Path, ...],
) -> ManagedPublication:
    """Publish under the caller's lock and return the committed revision."""
    staged: Path | None = None
    backup_stage: Path | None = None
    previous_backup: Path | None = None
    committed = False
    try:
        _check_explicit_aliases(path, explicit_paths)
        if current.content == content:
            return ManagedPublication(current, "skipped", "unchanged")
        backups = _numbered_backups(path)
        to_remove = backups[: max(0, len(backups) + (current.content is not None) - 10)]
        for _, old_backup in to_remove:
            _check_explicit_aliases(old_backup, explicit_paths)
        if current.content is not None:
            number = backups[-1][0] + 1 if backups else 1
            backup_path = path.with_name(f"{path.name}.bak-{number:04d}")
            _check_explicit_aliases(backup_path, explicit_paths)
            backup_stage = _stage_bytes(path.parent, current.content)
            os.replace(backup_stage, backup_path)
            previous_backup = backup_path
        staged = _stage_bytes(path.parent, content)
        with staged.open("rb") as published:
            _check_explicit_aliases(path, explicit_paths)
            if read_managed_revision(path) != current:
                raise ManagedRevisionConflict("managed configuration changed before publication")
            os.replace(staged, path)
            committed = True
            revision = ManagedFileRevision(content, _file_identity(os.fstat(published.fileno())))
    except OSError as exc:
        raise ConfigError(f"cannot save managed configuration {path}: {exc}") from None
    finally:
        if staged is not None and not committed:
            staged.unlink(missing_ok=True)
        if backup_stage is not None:
            backup_stage.unlink(missing_ok=True)
        if not committed and previous_backup is not None:
            previous_backup.unlink(missing_ok=True)

    backup_outcome = "created" if previous_backup is not None else "none"
    for _, old_backup in to_remove:
        try:
            old_backup.unlink(missing_ok=True)
        except OSError:
            backup_outcome = "rotation_failed"
    return ManagedPublication(revision, "committed", backup_outcome)


def _save_locked(
    resolved: ResolvedConfiguration, explicit_paths: tuple[Path, ...]
) -> ManagedPublication:
    path = resolved.managed_path
    content = render_managed_toml(resolved.file_values).encode("utf-8")
    current = read_managed_revision(path)
    if current != resolved.managed_revision and current.content != content:
        raise ManagedRevisionConflict("managed configuration changed since resolution")
    return publish_managed_configuration(path, current, content, explicit_paths)


def save_managed_configuration(
    resolved: ResolvedConfiguration,
    *,
    no_save: bool = False,
    explicit_paths: tuple[str | Path, ...] | list[str | Path] = (),
) -> Path | None:
    """Atomically save changed file-layer settings and keep ten prior versions."""
    if no_save:
        return None
    with managed_configuration_lock(resolved.managed_path):
        # This entry point may be given an earlier resolution. Refuse to
        # overwrite a managed revision that is no longer current.
        _save_locked(resolved, tuple(Path(path) for path in explicit_paths))
        return resolved.managed_path


def resolve_and_save_configuration(
    *,
    no_save: bool = False,
    validate: Callable[[ResolvedConfiguration], None] | None = None,
    **inputs: Any,
) -> ResolvedConfiguration:
    """Resolve under the store lock and publish without a stale-read race."""
    data_dir = inputs.get("data_dir")
    environ = inputs.get("environ")
    env = os.environ if environ is None else environ
    cwd = Path(inputs.get("cwd") or Path.cwd())
    selected = Path(data_dir or env.get("AODEV_DATA_DIR") or "data")
    if not selected.is_absolute():
        selected = cwd / selected
    path = selected / "aodev.toml"
    if no_save:
        resolved = resolve_configuration(**inputs)
        if validate is not None:
            validate(resolved)
        return resolved
    with managed_configuration_lock(path):
        resolved = resolve_configuration(**inputs)
        if validate is not None:
            validate(resolved)
        published = _save_locked(
            resolved, tuple(Path(path) for path, _ in resolved.explicit_layers)
        )
        return replace(
            resolved,
            managed_values=published.revision.parse(),
            managed_revision=published.revision,
        )


def resolve_configuration(
    *,
    data_dir: str | Path | None = None,
    config_paths: tuple[str | Path, ...] | list[str | Path] = (),
    environ: Mapping[str, str] | None = None,
    cli: Mapping[str, Any] | None = None,
    cwd: str | Path | None = None,
) -> ResolvedConfiguration:
    """Resolve defaults, managed file, explicit files, environment, then CLI.

    Environment names use ``AODEV_<SECTION>_<OPTION>`` (for example
    ``AODEV_SERVER_PORT``); CLI keys use dotted option names.
    """
    env = os.environ if environ is None else environ
    base = Path(cwd) if cwd is not None else Path.cwd()
    selected_data_dir = data_dir or env.get("AODEV_DATA_DIR") or "data"
    selected_data_dir = Path(selected_data_dir)
    if not selected_data_dir.is_absolute():
        selected_data_dir = base / selected_data_dir
    managed_path = selected_data_dir / "aodev.toml"
    defaults = _defaults(selected_data_dir)
    values = defaults.copy()
    # Copy nested defaults before merging.

    values = copy.deepcopy(defaults)
    sources = {path: "built-in default" for path, _ in _leaves(defaults)}
    file_values = copy.deepcopy(defaults)
    # Keep installation- and data-relative defaults dynamic across launches.
    del file_values["memory"]
    del file_values["disk_skills"]["built_in_roots"]
    reads: list[tuple[str, str]] = []
    snapshots: list[tuple[str, str]] = []
    changes: list[ConfigurationChange] = []
    startup_sources: list[StartupSource] = [
        StartupSource(kind="defaults", location=None, used=True)
    ]
    managed_values: dict[str, Any] = {}
    explicit_layers: list[tuple[str, dict[str, Any]]] = []
    process_overrides: dict[tuple[str, ...], Any] = {}
    environment_presence = {name: bool(value.strip()) for name, value in env.items()}
    env_used = False
    cli_used = False
    managed_revision = read_managed_revision(managed_path)
    if managed_revision.content is not None:
        try:
            layer = managed_revision.parse()
            captured = managed_revision.content.decode("utf-8")
        except ConfigError as exc:
            raise ConfigError(f"{managed_path}: {exc}") from None
        managed_values = layer
        before = copy.deepcopy(values)
        _merge_validated_file(file_values, layer, str(managed_path), {}, environment_presence)
        _merge(values, layer, str(managed_path), sources)
        _record_layer(before, values, str(managed_path), changes)
        reads.append(("managed", str(managed_path)))
        snapshots.append((str(managed_path), captured))
        startup_sources.append(StartupSource(kind="managed", location=str(managed_path), used=True))
    else:
        # Capture the managed path even when startup found no file, reported
        # as unread so clients can distinguish it from a layer that supplied
        # values.
        startup_sources.append(
            StartupSource(kind="managed", location=str(managed_path), used=False)
        )
    for raw_path in config_paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = base / path
        if not path.is_file():
            raise ConfigError(f"configuration file not found: {path}")
        layer, captured = _read_with_text(path, str(path))
        explicit_layers.append((str(path), layer))
        before = copy.deepcopy(values)
        _merge_validated_file(file_values, layer, str(path), {}, environment_presence)
        _merge(values, layer, str(path), sources)
        _record_layer(before, values, str(path), changes)
        reads.append(("explicit", str(path)))
        snapshots.append((str(path), captured))
        startup_sources.append(StartupSource(kind="config", location=str(path), used=True))

    env_options = [
        *_leaves(defaults),
        (("server", "allowed_hosts"), []),
        (("server", "web_dir"), ""),
    ]
    for key, current in env_options:
        if len(key) < 2:
            continue
        env_name = {
            ("logging", "file"): "AODEV_LOG_FILE",
            ("logging", "level"): "AODEV_LOG_LEVEL",
        }.get(key, "AODEV_" + "_".join(part.upper() for part in key))
        if env_name in env:
            env_used = True
            before = copy.deepcopy(values)
            parent = values
            for part in key[:-1]:
                parent = parent.setdefault(part, {})
            parent[key[-1]] = _parse_env(env_name, env[env_name], current)
            process_overrides[key] = parent[key[-1]]
            sources[key] = env_name
            _record_layer(before, values, env_name, changes)
    if "AODEV_DB" in env:
        env_used = True
        before = copy.deepcopy(values)
        values.setdefault("storage", {})["path"] = env["AODEV_DB"]
        process_overrides[("storage", "path")] = env["AODEV_DB"]
        sources[("storage", "path")] = "AODEV_DB"
        _record_layer(before, values, "AODEV_DB", changes)
    for dotted, value in (cli or {}).items():
        if value is None:
            continue
        cli_used = True
        key = tuple(dotted.split("."))
        before = copy.deepcopy(values)
        parent = values
        for part in key[:-1]:
            parent = parent.setdefault(part, {})
        parent[key[-1]] = value
        process_overrides[key] = value
        sources[key] = {
            "logging.file": "--log-file",
            "logging.level": "--log-level",
            "storage.path": "--db",
            "server.host": "--host",
            "server.port": "--port",
            "server.token_env": "--token-env",
            "server.web_dir": "--web-dir",
        }.get(dotted, "--" + dotted.replace(".", "-"))
        _record_layer(before, values, sources[key], changes)
    # File layers are validated as they are read. Validate the effective value
    # again here so environment and CLI overrides share the contract.
    validate_file_options(
        {
            "memory": {
                key: values["memory"][key] for key in ("digest_budget_bytes", "save_on_events")
            },
            "repetition_detection": values["repetition_detection"],
            "disk_skills": values["disk_skills"],
        }
    )
    startup_sources.append(StartupSource(kind="env", location=None, used=env_used))
    startup_sources.append(StartupSource(kind="cli", location=None, used=cli_used))
    log_level = values.get("logging", {}).get("level", DEFAULT_LOG_LEVEL)
    try:
        logger.level(str(log_level))
    except ValueError:
        raise ConfigError(f"logging.level is invalid: {log_level!r}") from None
    return ResolvedConfiguration(
        selected_data_dir,
        managed_path,
        file_values,
        values,
        sources,
        tuple(reads),
        tuple(snapshots),
        tuple(changes),
        tuple(startup_sources),
        selected_data_dir / "aodev.db",
        managed_values,
        managed_revision,
        tuple(explicit_layers),
        environment_presence,
        process_overrides,
    )


def _merge_validated_file(
    target: dict[str, Any],
    layer: dict[str, Any],
    source: str,
    sources: dict[tuple[str, ...], Source],
    environment_presence: Mapping[str, bool],
) -> None:
    validate_file_options(layer)
    _merge(target, layer, source, sources)
    for entry in target["backends"]:
        validate_backend_options(entry, environment_presence)


def resolve_managed_candidate(
    startup: ResolvedConfiguration,
    managed: dict[str, Any],
) -> dict[str, Any]:
    """Resolve a staged file with the layers captured at startup."""
    validate_file_options(managed)
    values = managed_fallback_values(startup, managed)
    for entry in values["backends"]:
        validate_backend_options(entry, startup.environment_presence)
    for path, layer in startup.explicit_layers:
        _merge_validated_file(values, layer, path, {}, startup.environment_presence)
    for key, value in startup.process_overrides.items():
        parent = values
        for segment in key[:-1]:
            parent = parent.setdefault(segment, {})
        parent[key[-1]] = value
    return values


def managed_fallback_values(
    startup: ResolvedConfiguration, managed: dict[str, Any]
) -> dict[str, Any]:
    """Apply only the managed contribution to defaults to identify removals."""
    values = _defaults(startup.data_dir)
    _merge(values, managed, str(startup.managed_path), {})
    return values


def apply_managed_patch(
    startup: ResolvedConfiguration,
    managed: dict[str, Any],
    patch: dict[str, Any],
) -> dict[str, Any]:
    """Apply option-level edits to the managed layer, preserving unstated leaves."""
    validate_file_options(patch, patch=True)
    validate_file_options(managed)
    candidate = copy.deepcopy(managed)
    for section, options in patch.items():
        if section == "backends":
            continue
        table = candidate.get(section, {})
        _edit_options(table, options)
        if table:
            candidate[section] = table
        elif managed.get(section):
            candidate.pop(section, None)

    entries = {entry["id"]: entry for entry in candidate.get("backends", [])}
    defaults = {entry["id"]: entry["kind"] for entry in _defaults(startup.data_dir)["backends"]}
    startup_kinds = {entry["id"]: entry["kind"] for entry in startup.values["backends"]}
    for edits in patch.get("backends", ()):
        backend_id = edits["id"]
        fallback = defaults.get(backend_id, startup_kinds.get(backend_id))
        table = entries.get(backend_id, {"id": backend_id})
        if len(table) == 1 and all(value is None for key, value in edits.items() if key != "id"):
            continue
        before_kind = table.get("kind", fallback)
        kind = edits.get("kind", before_kind) or fallback
        if kind is not None and kind != before_kind:
            table = {"id": backend_id}
        _edit_options(table, {key: value for key, value in edits.items() if key != "id"})
        if len(table) > 1:
            if kind is None:
                raise ConfigOptionError(("backends", backend_id, "kind"), "required option")
            if backend_id not in defaults and "kind" not in table:
                table["kind"] = kind
            entries[backend_id] = table
        else:
            entries.pop(backend_id, None)
    if patch.get("backends"):
        if entries:
            candidate["backends"] = list(entries.values())
        elif managed.get("backends"):
            candidate.pop("backends")
    return candidate


def _edit_options(table: dict[str, Any], edits: Mapping[str, Any]) -> None:
    for key, value in edits.items():
        if value is None:
            table.pop(key, None)
        else:
            table[key] = value
