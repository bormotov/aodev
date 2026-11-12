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

# Default bind is loopback only; a non-loopback bind requires a token.
DEFAULT_SERVER_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 8000
DEFAULT_SERVER_TOKEN_ENV = "AODEV_TOKEN"
DEFAULT_SERVER_CORS_ORIGINS: tuple[str, ...] = ()
DEFAULT_SERVER_EVENT_RETENTION_SECONDS = 300
DEFAULT_SERVER_MAX_RETAINED_TURNS = 1000
DEFAULT_SERVER_MAX_EVENTS_PER_TURN = 100_000
DEFAULT_SERVER_MAX_REQUEST_BYTES = 1_048_576
DEFAULT_SERVER_CANCEL_WAIT_SECONDS = 5
DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS = 10

__all__ = [
    "ConfigError",
    "DEFAULT_BACKEND_ID",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_DB_PATH",
    "DEFAULT_SERVER_CANCEL_WAIT_SECONDS",
    "DEFAULT_SERVER_CORS_ORIGINS",
    "DEFAULT_SERVER_EVENT_RETENTION_SECONDS",
    "DEFAULT_SERVER_HOST",
    "DEFAULT_SERVER_MAX_EVENTS_PER_TURN",
    "DEFAULT_SERVER_MAX_REQUEST_BYTES",
    "DEFAULT_SERVER_MAX_RETAINED_TURNS",
    "DEFAULT_SERVER_PORT",
    "DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS",
    "DEFAULT_SERVER_TOKEN_ENV",
    "LoadedBackends",
    "ServerSettings",
    "load_backends",
    "load_server_settings",
    "resolve_config_path",
    "resolve_db_path",
    "validate_bind_address",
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


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """Resolved HTTP server configuration.

    Precedence for every field: command-line option, environment variable,
    configuration file, documented default.
    """

    host: str
    port: int
    token_env: str | None
    cors_origins: tuple[str, ...]
    event_retention_seconds: int
    max_retained_turns: int
    max_events_per_turn: int
    max_request_bytes: int
    cancel_wait_seconds: int
    shutdown_grace_seconds: int
    web_dir: str | None = None


def _env(name: str) -> str | None:
    return os.environ.get(name)


def _parse_csv(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _is_loopback(host: str) -> bool:
    """Return True when ``host`` is a loopback address (127/8, ::1, localhost)."""
    if host in {"localhost", "localhost.localdomain"}:
        return True
    try:
        import ipaddress

        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_bind_address(host: str, port: int, token_env: str | None) -> None:
    """Refuse to bind a non-loopback address when no bearer token is configured.

    Exits the process with code 2 without binding the socket. The check is
    intentionally strict: a token is cheap and exposes the API to the network
    only when explicitly opted into.
    """

    if _is_loopback(host):
        return
    if token_env and _env(token_env):
        return
    raise ConfigError(
        f"refusing to bind non-loopback address {host}:{port} without a bearer token "
        f"(set {token_env or 'AODEV_TOKEN'})"
    )


def load_server_settings(
    data: Mapping[str, Any] | None,
    *,
    host: str | None = None,
    port: int | None = None,
    token_env: str | None = None,
    cors_origins: tuple[str, ...] | None = None,
    event_retention_seconds: int | None = None,
    max_retained_turns: int | None = None,
    max_events_per_turn: int | None = None,
    max_request_bytes: int | None = None,
    cancel_wait_seconds: int | None = None,
    shutdown_grace_seconds: int | None = None,
    web_dir: str | None = None,
) -> ServerSettings:
    """Resolve server settings from option, environment, file, default."""

    file = data.get("server") if isinstance(data, Mapping) else None
    file = file if isinstance(file, Mapping) else {}

    def resolved(
        option: Any,
        default: Any,
        env_name: str,
        cast: Any = str,
    ) -> Any:
        # CLI option wins, then environment, then file, then default.
        if option is not None:
            return option
        env = _env(env_name)
        if env is not None:
            return cast(env)
        if file:
            value = file.get(env_name.lower().replace("aodev_server_", ""), None)
            if value is not None:
                return value if isinstance(value, (list, tuple)) else cast(value)
        return default

    cors_raw = resolved(
        cors_origins,
        DEFAULT_SERVER_CORS_ORIGINS,
        "AODEV_SERVER_CORS_ORIGINS",
    )
    if isinstance(cors_raw, (list, tuple)):
        cors = tuple(str(part) for part in cors_raw)
    else:
        cors = _parse_csv(cors_raw)

    resolved_web_dir = resolved(web_dir, None, "AODEV_SERVER_WEB_DIR")
    if resolved_web_dir is not None and not Path(resolved_web_dir).is_dir():
        raise ConfigError(f"web directory does not exist or is not a directory: {resolved_web_dir}")

    return ServerSettings(
        host=resolved(host, DEFAULT_SERVER_HOST, "AODEV_SERVER_HOST"),
        port=resolved(port, DEFAULT_SERVER_PORT, "AODEV_SERVER_PORT", cast=int),
        token_env=resolved(token_env, DEFAULT_SERVER_TOKEN_ENV, "AODEV_SERVER_TOKEN_ENV"),
        cors_origins=cors,
        event_retention_seconds=resolved(
            event_retention_seconds,
            DEFAULT_SERVER_EVENT_RETENTION_SECONDS,
            "AODEV_SERVER_EVENT_RETENTION_SECONDS",
            cast=int,
        ),
        max_retained_turns=resolved(
            max_retained_turns,
            DEFAULT_SERVER_MAX_RETAINED_TURNS,
            "AODEV_SERVER_MAX_RETAINED_TURNS",
            cast=int,
        ),
        max_events_per_turn=resolved(
            max_events_per_turn,
            DEFAULT_SERVER_MAX_EVENTS_PER_TURN,
            "AODEV_SERVER_MAX_EVENTS_PER_TURN",
            cast=int,
        ),
        max_request_bytes=resolved(
            max_request_bytes,
            DEFAULT_SERVER_MAX_REQUEST_BYTES,
            "AODEV_SERVER_MAX_REQUEST_BYTES",
            cast=int,
        ),
        cancel_wait_seconds=resolved(
            cancel_wait_seconds,
            DEFAULT_SERVER_CANCEL_WAIT_SECONDS,
            "AODEV_SERVER_CANCEL_WAIT_SECONDS",
            cast=int,
        ),
        shutdown_grace_seconds=resolved(
            shutdown_grace_seconds,
            DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS,
            "AODEV_SERVER_SHUTDOWN_GRACE_SECONDS",
            cast=int,
        ),
        web_dir=resolved_web_dir,
    )


def load_server_settings_from_toml(
    config: str | Path | None = None,
    **overrides: Any,
) -> ServerSettings:
    """Load ``[server]`` settings from the config file plus CLI/env overrides.

    Precedence for every field: explicit override, environment variable,
    configuration file, documented default.
    """

    path = resolve_config_path(config)
    data: Mapping[str, Any] = {}
    if path is not None and path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
    return load_server_settings(data, **overrides)
