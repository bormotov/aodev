"""Startup configuration snapshot and sanitization for the inventory endpoint.

The server captures the selected configuration once at startup and never
rereads it on refresh, so the inventory always reports the configuration that
was actually used to start the service. Secret values are redacted using a
conservative allowlist of known non-secret fields; everything else is
withheld.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aodev_server.config import resolve_config_path
from aodev_server.config_redaction import REDACTED, redact_url_credentials
from aodev_server.config_validation import _BACKEND_COMMON_FIELDS, backend_option_fields

# Known non-secret configuration fields, per top-level table. Fields not in the
# allowlist are redacted instead of transmitted.
KNOWN_SERVER_FIELDS = {
    "host",
    "port",
    "token_env",
    "cors_origins",
    "allowed_hosts",
    "event_retention_seconds",
    "max_retained_turns",
    "max_events_per_turn",
    "max_request_bytes",
    "cancel_wait_seconds",
    "shutdown_grace_seconds",
    "web_dir",
    "web_palette",
}

KNOWN_STORAGE_FIELDS = {"path"}

KNOWN_REPETITION_DETECTION_FIELDS = {"min_fragment_length", "repeat_count"}

KNOWN_WORKSPACE_FIELDS = {"root"}
KNOWN_DISK_SKILLS_FIELDS = {"built_in_roots", "workspace_roots", "project_roots"}

KNOWN_BACKEND_FIELDS = {
    "id",
    "kind",
    "enabled",
    "model",
    "base_url",
    "connect_timeout",
    "read_timeout",
    "keep_alive",
    "options",
    "supports_tools",
    "n_ctx",
    "n_gpu_layers",
    "api_key_env",
}

_TABLE_ALLOWLISTS = {
    "server": KNOWN_SERVER_FIELDS,
    "storage": KNOWN_STORAGE_FIELDS,
    "repetition_detection": KNOWN_REPETITION_DETECTION_FIELDS,
    "workspace": KNOWN_WORKSPACE_FIELDS,
    "disk_skills": KNOWN_DISK_SKILLS_FIELDS,
}


@dataclass(frozen=True, slots=True)
class ConfigSnapshot:
    """A sanitized, one-time capture of the startup configuration."""

    source: str
    """``file`` when a config file was loaded, ``defaults`` when built-in
    defaults were used, or ``unavailable`` when contents could not be read."""

    file: str | None
    """Configuration file path selected at startup, null when not applicable."""

    contents: str | None
    """Sanitized TOML contents, null when unavailable or defaults."""


def _dump_value(value: Any) -> str:
    """Serialize a single TOML value."""

    if isinstance(value, list):
        return "[" + ", ".join(_dump_value(item) for item in value) + "]"

    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        return f'"{escaped}"'
    if value is None:
        return ""
    raise ValueError(f"cannot serialize value {value!r}")


def _emit_table(lines: list[str], prefix: str, table: dict[str, Any]) -> None:
    """Emit one TOML table (possibly nested) into ``lines``."""

    for key, value in table.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            if not value:
                continue
            lines.append(f"[{full_key}]")
            _emit_table(lines, full_key, value)
            lines.append("")
        elif isinstance(value, list) and value and all(isinstance(i, dict) for i in value):
            for item in value:
                lines.append(f"[[{full_key}]]")
                _emit_table(lines, full_key, item)
                lines.append("")
        else:
            rendered = _dump_value(value)
            if rendered != "":
                lines.append(f"{full_key} = {rendered}")


def _dump_toml(data: dict[str, Any]) -> str:
    """Serialize sanitized config data back to TOML text (formatting may differ)."""

    lines: list[str] = []
    _emit_table(lines, "", data)
    return "\n".join(lines) + "\n"


def _sanitize_scalar(key: str, value: Any) -> Any:
    """Redact URL credentials in allowlisted string values; pass others through."""

    if isinstance(value, str) and key not in {"api_key_env", "token_env"}:
        return redact_url_credentials(value)
    return value


def _sanitize_table(table: dict[str, Any], allowlist: set[str]) -> dict[str, Any]:
    """Keep allowlisted fields and redact everything else, recursively."""

    result: dict[str, Any] = {}
    for key, value in table.items():
        if key not in allowlist:
            result[key] = REDACTED
            continue
        if isinstance(value, dict):
            # Known structures (e.g. backend options) are kept; nested unknown
            # fields inside them are redacted recursively with no allowlist.
            result[key] = _sanitize_table(value, set()) if value else {}
        elif isinstance(value, list) and value and all(isinstance(i, dict) for i in value):
            result[key] = [_sanitize_table(item, set()) if item else {} for item in value]
        else:
            result[key] = _sanitize_scalar(key, value)
    return result


def _sanitize_backend(entry: dict[str, Any]) -> dict[str, Any]:
    """Sanitize one ``[[backends]]`` entry.

    Kind-aware: option values the entry's kind does not recognize are withheld
    like unknown fields, and an unregistered kind withholds every value beyond
    the identity and common fields.
    """

    fields = backend_option_fields(entry.get("kind"))
    allowed = KNOWN_BACKEND_FIELDS & (
        set(fields) | _BACKEND_COMMON_FIELDS if fields is not None else _BACKEND_COMMON_FIELDS
    )
    return _sanitize_table(entry, allowed)


def sanitize_config(data: dict[str, Any]) -> dict[str, Any]:
    """Return a sanitized copy of a parsed TOML configuration."""

    result: dict[str, Any] = {}
    for table_name, table_value in data.items():
        if table_name == "backends":
            if isinstance(table_value, list):
                result["backends"] = [
                    _sanitize_backend(entry) for entry in table_value if isinstance(entry, dict)
                ]
            else:
                result["backends"] = REDACTED
        elif table_name in _TABLE_ALLOWLISTS:
            if isinstance(table_value, dict):
                result[table_name] = _sanitize_table(table_value, _TABLE_ALLOWLISTS[table_name])
            else:
                result[table_name] = REDACTED
        else:
            # Unknown top-level tables are wholly withheld.
            result[table_name] = REDACTED
    return result


def capture_config_snapshot(config: str | Path | None = None) -> ConfigSnapshot:
    """Capture and sanitize the startup configuration once.

    Returns ``defaults`` when no config file is selected, ``unavailable`` when
    the file cannot be read, parsed or sanitized, and ``file`` with sanitized
    contents otherwise.
    """

    path = resolve_config_path(config)
    if path is None:
        return ConfigSnapshot(source="defaults", file=None, contents=None)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ConfigSnapshot(source="unavailable", file=str(path), contents=None)
    return capture_config_snapshot_from_text(str(path), text)


def capture_config_snapshot_from_text(source: str, text: str) -> ConfigSnapshot:
    """Sanitize contents already captured by the shared startup resolver."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return ConfigSnapshot(source="unavailable", file=source, contents=None)
    if not isinstance(data, dict):
        return ConfigSnapshot(source="unavailable", file=source, contents=None)
    try:
        sanitized = sanitize_config(data)
        contents = _dump_toml(sanitized)
    except Exception:  # noqa: BLE001 - never leak raw config on sanitization failure
        return ConfigSnapshot(source="unavailable", file=source, contents=None)
    return ConfigSnapshot(source="file", file=source, contents=contents)
