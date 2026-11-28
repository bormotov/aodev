"""Shared validation and classification of managed configuration options."""

from __future__ import annotations

import json
import math
import os
import re
import stat
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from aodev_inference.apple_fm.config import AppleFmParams, apple_fm_allowed_keys
from aodev_inference.chat_completions_config import HOSTED_CHAT_KEYS, HostedChatParams
from aodev_inference.llamacpp.config import LlamaCppParams
from aodev_inference.ollama.config import OllamaParams
from loguru import logger
from pydantic import ValidationError

from aodev_server.api.models.system_config_patch import (
    DiskSkills,
    Logging,
    Memory,
    RepetitionDetection,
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
    "memory": Memory.model_fields,
    "logging": Logging.model_fields,
    "repetition_detection": RepetitionDetection.model_fields,
    "server": Server.model_fields,
    "workspace": Workspace.model_fields,
    "disk_skills": DiskSkills.model_fields,
}
_BACKEND_FIELDS = {
    "stub": _STUB_KEYS,
    "ollama": _OLLAMA_KEYS,
    "llamacpp": _LLAMACPP_KEYS,
    "apple-fm": apple_fm_allowed_keys(),
    "reflection": HOSTED_CHAT_KEYS,
    "openrouter": HOSTED_CHAT_KEYS,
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


def resolve_memory_path(
    value: str, *, session_path: Path | None = None, verify_path: bool = True
) -> Path:
    """Validate a configured path and keep the two SQLite databases separate."""
    option = ("memory", "path")
    _validate_option_value(value, option)
    path = Path(value)
    if not path.is_absolute() or "\x00" in value:
        raise ConfigOptionError(option, "must be a non-empty absolute file path")
    if not verify_path:
        return path

    try:
        path = path.resolve()
        try:
            target = path.stat()
        except FileNotFoundError:
            target = None
        if target is not None and not stat.S_ISREG(target.st_mode):
            raise ConfigOptionError(option, "must refer to a regular file")
        if session_path is not None:
            aliases_session = path == session_path.resolve()
            if not aliases_session and target is not None:
                try:
                    aliases_session = os.path.samestat(target, session_path.stat())
                except FileNotFoundError:
                    pass
            if aliases_session:
                raise ConfigOptionError(
                    option, "session database path must differ from the memory database path"
                )
    except (OSError, RuntimeError):
        raise ConfigOptionError(option, "cannot resolve database paths") from None
    return path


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

    memory_path = known.get("memory", {}).get("path")
    if memory_path is not None:
        resolve_memory_path(memory_path, verify_path=verify_paths)

    disk_skills = known.get("disk_skills", {})
    for field in DiskSkills.model_fields:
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
    for section in (
        "storage",
        "memory",
        "logging",
        "repetition_detection",
        "server",
        "workspace",
        "disk_skills",
    ):
        for key, value in known.get(section, {}).items():
            if value is None:
                continue
            path = (section, key)
            _validate_option_value(value, path)
            if key in {"file", "host", "token_env", "web_dir", "root", "path"} and (
                not value or "\x00" in value
            ):
                raise ConfigOptionError(path, "expected a non-empty string")
            if key == "root":
                root = Path(value)
                if not root.is_absolute():
                    raise ConfigOptionError(
                        path, f"must be an absolute directory (configured value: {value!r})"
                    )
                if verify_paths and (not root.is_dir() or not os.access(root, os.R_OK | os.X_OK)):
                    raise ConfigOptionError(
                        path,
                        f"directory is missing or not readable/searchable: {value!r}; create it, "
                        "update [workspace].root, or check its read/search permissions; "
                        "remove that setting only after disabling workspace tools",
                    )
            if key == "web_dir" and verify_paths:
                web_dir = Path(value)
                if not web_dir.is_dir() or not os.access(web_dir, os.R_OK | os.X_OK):
                    raise ConfigOptionError(
                        path,
                        f"directory is missing or not readable/searchable: {value!r}; check "
                        "the configured path and directory permissions",
                    )
            if key == "path" and section == "storage" and verify_paths:
                issue = _file_write_access_issue(value, parent_required=True)
                if issue is not None:
                    raise ConfigOptionError(path, issue)
            if key == "file" and section == "logging" and verify_paths:
                issue = _file_write_access_issue(value, parent_required=False)
                if issue is not None:
                    raise ConfigOptionError(path, issue)

    workspace = known.get("workspace", {})
    root = workspace.get("root") if isinstance(workspace, dict) else None
    expects_writes = isinstance(workspace, dict) and any(
        workspace.get(flag) for flag in ("edit_enabled", "write_enabled")
    )
    if verify_paths and root is not None and expects_writes:
        directory = Path(root)
        if not os.access(directory, os.W_OK | os.X_OK):
            enabled = ", ".join(
                f"workspace.{flag}"
                for flag in ("edit_enabled", "write_enabled")
                if workspace.get(flag)
            )
            raise ConfigOptionError(
                ("workspace", "root"),
                f"directory is not writable by the service account: {str(directory)!r}; "
                f"check its write/search permissions or disable {enabled}",
            )


def _file_write_access_issue(value: str, *, parent_required: bool) -> str | None:
    """Check a configured output file and the directory needed to create it."""
    target = Path(value)
    display = str(target.absolute())
    try:
        if target.exists() and target.is_dir():
            return f"expected a file path, but this is a directory: {display!r}"
        exists = target.exists()
        if exists and not os.access(target, os.R_OK | os.W_OK):
            return (
                f"file is not readable and writable by the service account: {display!r}; "
                "check its file permissions"
            )
        parent = target.parent
        if (parent_required or not exists) and not parent.is_dir():
            return (
                f"parent directory does not exist: {str(parent.absolute())!r} "
                f"(configured file: {display!r}); create the directory"
            )
        if (parent_required or not exists) and not os.access(parent, os.W_OK | os.X_OK):
            return (
                f"parent directory is not writable/searchable by the service account: "
                f"{str(parent.absolute())!r} (configured file: {display!r}); check its "
                "directory permissions"
            )
    except OSError as exc:
        return f"cannot check configured file path {display!r}: {exc}"
    return None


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


def validate_backend_options(
    entry: dict[str, Any], environment_presence: Mapping[str, bool]
) -> None:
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
    direct_api_key = params.pop("api_key", None)
    if direct_api_key is not None and (
        not isinstance(direct_api_key, str) or not direct_api_key.strip()
    ):
        raise ConfigOptionError((*prefix, "api_key"), "must be a non-blank string")
    secret_name = params.pop("api_key_env", None)
    if kind in {"reflection", "openrouter"}:
        enabled = entry.get("enabled", True)
        if secret_name is not None and (
            not isinstance(secret_name, str) or not secret_name.strip()
        ):
            raise ConfigOptionError((*prefix, "api_key_env"), "must be a non-empty string")
        if enabled and direct_api_key is None:
            if secret_name is None:
                raise ConfigOptionError(
                    (*prefix, "api_key"), "must provide a non-blank api_key or api_key_env"
                )
            if secret_name not in environment_presence:
                raise ConfigOptionError(
                    (*prefix, "api_key_env"), f"environment variable {secret_name!r} is not set"
                )
            if kind == "openrouter" and not environment_presence[secret_name]:
                raise ConfigOptionError(
                    (*prefix, "api_key_env"), f"environment variable {secret_name!r} is blank"
                )
    elif secret_name is not None and (not secret_name or secret_name not in environment_presence):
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
        "reflection": HostedChatParams,
        "openrouter": HostedChatParams,
    }[kind]
    try:
        parser.from_mapping(params)
    except (ValueError, OverflowError) as exc:
        match = re.match(r"^'([a-z_]+)'", str(exc))
        key = match[1] if match and match[1] in _BACKEND_FIELDS[kind] else "options"
        raise ConfigOptionError((*prefix, key), "invalid option value") from None
