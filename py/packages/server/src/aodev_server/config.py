"""Loading and validating the TOML backend configuration."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aodev_core.domain import BackendConfig
from aodev_core.protocols import InferenceBackend
from loguru import logger

from aodev_server.backends import BackendRegistry, default_registry
from aodev_server.errors import ConfigError

DEFAULT_CONFIG_PATH = Path("aodev.toml")
DEFAULT_BACKEND_ID = "stub"
DEFAULT_DB_PATH = Path("data/aodev.db")

__all__ = [
    "ConfigError",
    "DEFAULT_BACKEND_ID",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_DB_PATH",
    "LoadedBackends",
    "load_backends",
    "resolve_config_path",
    "resolve_db_path",
]


@dataclass(frozen=True, slots=True)
class LoadedBackends:
    """The resolved configuration and the backend instances it describes."""

    configs: tuple[BackendConfig, ...]
    backends: Mapping[str, InferenceBackend]

    def select(self, backend_id: str) -> InferenceBackend:
        try:
            return self.backends[backend_id]
        except KeyError:
            known = ", ".join(sorted(self.backends)) or "none"
            raise ConfigError(
                f"unknown backend id {backend_id!r}; known backends: {known}"
            ) from None

    def list(self) -> tuple[BackendConfig, ...]:
        return self.configs


def resolve_config_path(option: str | Path | None) -> Path | None:
    """Resolve the configuration path: option, then ``AODEV_CONFIG``, then the default.

    Returns ``None`` when the default path is not explicitly selected and does not
    exist, which means the built-in configuration should be used.
    """

    if option is not None:
        return Path(option)
    env = os.environ.get("AODEV_CONFIG")
    if env:
        return Path(env)
    return DEFAULT_CONFIG_PATH if DEFAULT_CONFIG_PATH.is_file() else None


def _read_storage_path(config: str | Path | None) -> str | None:
    """Read the ``[storage] path`` from a backend configuration file.

    Returns ``None`` when there is no configuration file, no ``[storage]``
    table, or no string ``path``.
    """

    path = resolve_config_path(config)
    if path is None:
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    storage = data.get("storage")
    if not isinstance(storage, Mapping):
        return None
    db_path = storage.get("path")
    return db_path if isinstance(db_path, str) else None


def resolve_db_path(option: str | Path | None, config: str | Path | None = None) -> Path:
    """Resolve the session database path.

    Precedence: the explicit option, then ``AODEV_DB``, then ``[storage] path``
    in the configuration file, then the default ``data/aodev.db`` relative to
    the working directory.
    """

    if option is not None:
        return Path(option)
    env = os.environ.get("AODEV_DB")
    if env:
        return Path(env)
    storage_path = _read_storage_path(config)
    if storage_path is not None:
        return Path(storage_path)
    return DEFAULT_DB_PATH


def load_backends(
    config: str | Path | None = None,
    *,
    registry: BackendRegistry | None = None,
) -> LoadedBackends:
    """Load every configured backend eagerly, or the built-in stub by default."""

    registry = registry or default_registry()
    path = resolve_config_path(config)
    if path is None:
        logger.info("backend config source=built-in default")
        return _build(_builtin_configs(), registry)
    if not path.is_file():
        raise ConfigError(f"configuration file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read configuration file {path}: {exc}") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from None
    configs = _parse_configs(data, path)
    logger.info("backend config source={} backends={}", path, len(configs))
    return _build(configs, registry)


def _builtin_configs() -> tuple[BackendConfig, ...]:
    return (BackendConfig(id=DEFAULT_BACKEND_ID, kind="stub"),)


def _parse_configs(data: Mapping[str, Any], path: Path) -> tuple[BackendConfig, ...]:
    entries = data.get("backends")
    if entries is None:
        raise ConfigError(f"{path}: missing [[backends]] entries")
    if not isinstance(entries, list):
        raise ConfigError(f"{path}: 'backends' must be an array of tables")
    if not entries:
        raise ConfigError(f"{path}: no backends configured")

    configs: list[BackendConfig] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, Mapping):
            raise ConfigError(f"{path}: backend #{index} must be a table")
        backend_id = entry.get("id")
        kind = entry.get("kind")
        if not isinstance(backend_id, str) or not backend_id:
            raise ConfigError(f"{path}: backend #{index} must have a non-empty string 'id'")
        if not isinstance(kind, str) or not kind:
            raise ConfigError(f"{path}: backend {backend_id!r} must have a non-empty string 'kind'")
        if backend_id in seen:
            raise ConfigError(f"{path}: duplicate backend id {backend_id!r}")
        seen.add(backend_id)
        params = {key: value for key, value in entry.items() if key not in {"id", "kind"}}
        configs.append(BackendConfig(id=backend_id, kind=kind, params=params))
    return tuple(configs)


def _build(
    configs: tuple[BackendConfig, ...],
    registry: BackendRegistry,
) -> LoadedBackends:
    backends: dict[str, InferenceBackend] = {}
    for config in configs:
        logger.info("backend configured id={} kind={}", config.id, config.kind)
        backends[config.id] = registry.build(config)
    return LoadedBackends(configs=configs, backends=backends)
