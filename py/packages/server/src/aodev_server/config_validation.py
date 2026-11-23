"""Shared validation and classification of managed configuration options."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Mapping, Set
from pathlib import Path
from typing import Any

from aodev_inference.apple_fm.config import AppleFmParams, apple_fm_allowed_keys
from aodev_inference.llamacpp.config import LlamaCppParams
from aodev_inference.ollama.config import OllamaParams
from loguru import logger
from pydantic import ValidationError

from aodev_server.api.models.system_config_patch import (
    Logging,
    Server,
    Storage,
    SystemConfigPatch,
    Workspace,
)
from aodev_server.backends import _LLAMACPP_KEYS, _OLLAMA_KEYS, _STUB_KEYS
from aodev_server.config import _is_loopback
from aodev_server.errors import ConfigError

_FILE_FIELDS = {
    "storage": Storage.model_fields,
    "logging": Logging.model_fields,
    "server": Server.model_fields,
    "workspace": Workspace.model_fields,
    "disk_skills": {"workspace_roots": None, "project_roots": None},
}
_BACKEND_FIELDS = {
    "stub": _STUB_KEYS,
    "ollama": _OLLAMA_KEYS,
    "llamacpp": _LLAMACPP_KEYS,
    "apple-fm": apple_fm_allowed_keys(),
}
_BACKEND_OPTIONS = frozenset().union(*_BACKEND_FIELDS.values(), {"kind", "enabled"})


class ConfigOptionError(ConfigError):
    """An invalid option with a location safe to include in a problem."""

    def __init__(self, path: tuple[str | int, ...], reason: str) -> None:
        self.option = (
            ".".join(
                str(part) if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(part)) else "?"
                for part in path
            )
            or "configuration"
        )
        separator = " " if reason.startswith("must ") else ": "
        super().__init__(f"{self.option}{separator}{reason}")


def is_known_option(path: tuple[str, ...]) -> bool:
    if path[0] == "backends":
        return len(path) == 3 and path[2] in _BACKEND_OPTIONS
    return len(path) == 2 and path[1] in _FILE_FIELDS.get(path[0], {})


def supported_option_paths(data: Mapping[str, Any]) -> Iterator[tuple[str, ...]]:
    """List file options, including unset fields for each configured backend kind."""
    for section, fields in _FILE_FIELDS.items():
        for field in fields:
            yield section, field
    for entry in data.get("backends", ()):
        yield "backends", entry["id"], "enabled"
        for field in sorted(_BACKEND_FIELDS.get(entry["kind"], ())):
            yield "backends", entry["id"], field


def validate_configuration_relationships(data: dict[str, Any], *, auth_enabled: bool) -> None:
    """Check the resolved configuration's dependencies without starting components."""
    workspace = data["workspace"]
    if workspace.get("root") is None:
        for flag in ("exec_enabled", "edit_enabled", "write_enabled"):
            if workspace.get(flag):
                raise ConfigOptionError(("workspace", flag), "requires workspace.root")
    if not auth_enabled and not _is_loopback(data["server"]["host"]):
        raise ConfigOptionError(
            ("server", "host"), "a non-loopback address requires authentication"
        )


def validate_file_options(data: Any, *, patch: bool = False, verify_paths: bool = True) -> None:
    """Validate recognized values and, for PATCH, require recognized keys."""
    if not isinstance(data, dict):
        raise ConfigOptionError((), "expected a configuration object")

    known = (
        data
        if patch
        else {
            key: (
                {name: value for name, value in section.items() if name in _FILE_FIELDS[key]}
                if key in _FILE_FIELDS and isinstance(section, dict)
                else section
            )
            for key, section in data.items()
            if key in _FILE_FIELDS or key == "backends"
        }
    )
    for section, options in known.items():
        if options is None:
            raise ConfigOptionError((section,), "expected a configuration section")
    try:
        SystemConfigPatch.model_validate_json(json.dumps(known, allow_nan=False), strict=True)
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_context=False)[0]
        reason = {
            "extra_forbidden": "unknown option",
            "bool_type": "must be a boolean",
            "enum": "unknown kind" if error["loc"][-1:] == ("kind",) else "invalid value",
        }.get(error["type"], "invalid value")
        raise ConfigOptionError(error["loc"], reason) from None
    except (ValueError, TypeError, RecursionError):
        raise ConfigOptionError((), "unsupported file value") from None

    disk_skills = known.get("disk_skills", {})
    for field in ("workspace_roots", "project_roots"):
        roots = disk_skills.get(field) if isinstance(disk_skills, dict) else None
        if roots is None:
            continue
        for index, root in enumerate(roots):
            if not Path(root).is_absolute():
                raise ConfigOptionError(("disk_skills", field, index), "must be an absolute path")

    seen: set[str] = set()
    for entry in known.get("backends", ()):
        backend_id = entry["id"]
        if backend_id in seen:
            raise ConfigOptionError(("backends", backend_id, "id"), "duplicate backend id")
        seen.add(backend_id)
        if entry.get("options") is not None:
            _validate_option_value(entry["options"], ("backends", backend_id, "options"))
    level = known.get("logging", {}).get("level")
    if level is not None:
        try:
            logger.level(level)
        except ValueError:
            raise ConfigOptionError(("logging", "level"), "unknown log level") from None
    for section in ("storage", "logging", "server", "workspace", "disk_skills"):
        for key, value in known.get(section, {}).items():
            if value is None:
                continue
            path = (section, key)
            _validate_option_value(value, path)
            if key in {"file", "host", "token_env", "web_dir", "root", "path"} and (
                not value or "\x00" in value
            ):
                raise ConfigOptionError(path, "expected a non-empty string")
            if key == "root" and (
                not Path(value).is_absolute() or (verify_paths and not Path(value).is_dir())
            ):
                raise ConfigOptionError(path, "expected an existing absolute directory")
            if key == "web_dir" and verify_paths and not Path(value).is_dir():
                raise ConfigOptionError(path, "expected an existing directory")


def _validate_option_value(value: Any, path: tuple[str, ...]) -> None:
    if value is None:
        raise ConfigOptionError(path, "nested null is unsupported")
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ConfigOptionError(path, "expected UTF-8 text") from None
    elif isinstance(value, int) and not -(2**63) <= value < 2**63:
        raise ConfigOptionError(path, "integer is outside the TOML range")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ConfigOptionError(path, "expected a finite number")
    elif isinstance(value, dict):
        for key, child in value.items():
            _validate_option_value(key, path)
            _validate_option_value(child, path)
    elif isinstance(value, list):
        for child in value:
            _validate_option_value(child, path)


def validate_backend_options(entry: dict[str, Any], environ: Set[str]) -> None:
    """Check backend options without constructing a runtime backend."""
    backend_id = entry["id"]
    prefix = ("backends", backend_id)
    kind = entry.get("kind")
    if kind not in _BACKEND_FIELDS:
        raise ConfigOptionError((*prefix, "kind"), "unknown kind or missing kind")
    params = {key: value for key, value in entry.items() if key not in {"id", "kind", "enabled"}}
    unknown = sorted(params.keys() - _BACKEND_FIELDS[kind])
    if unknown:
        raise ConfigOptionError((*prefix, unknown[0]), "option is invalid for backend kind")
    secret_name = params.pop("api_key_env", None)
    if secret_name is not None and (not secret_name or secret_name not in environ):
        raise ConfigOptionError(
            (*prefix, "api_key_env"), f"environment variable {secret_name!r} is not set"
        )
    if kind == "stub":
        if not params.get("name", backend_id):
            raise ConfigOptionError((*prefix, "name"), "expected a non-empty string")
        return
    parser = {
        "ollama": OllamaParams,
        "llamacpp": LlamaCppParams,
        "apple-fm": AppleFmParams,
    }[kind]
    try:
        parser.from_mapping(params)
    except (ValueError, OverflowError) as exc:
        match = re.match(r"^'([a-z_]+)'", str(exc))
        key = match[1] if match and match[1] in _BACKEND_FIELDS[kind] else "options"
        raise ConfigOptionError((*prefix, key), "invalid option value") from None
