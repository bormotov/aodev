"""Loading and validating the TOML backend configuration."""

from __future__ import annotations

import os
import tomllib
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aodev_core.domain import (
    BackendConfig,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    TextDelta,
    ToolMode,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.paths import user_directories
from aodev_core.protocols import InferenceBackend
from loguru import logger

from aodev_server.backends import BackendRegistry, default_registry
from aodev_server.errors import ConfigError
from aodev_server.local_token import ensure_token, token_path

DEFAULT_CONFIG_PATH = Path("aodev.toml")
DEFAULT_BACKEND_ID = "stub"
DEFAULT_DB_PATH = user_directories().data / "aodev.db"
_CONFIG_DISABLED_REASON = "backend disabled by configuration"

# Default bind is loopback only; a non-loopback bind requires a token.
DEFAULT_SERVER_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 8000
DEFAULT_SERVER_TOKEN_ENV = "AODEV_TOKEN"
DEFAULT_SERVER_AUTH_ENABLED = True
DEFAULT_SERVER_ALLOWED_HOSTS: tuple[str, ...] = ()
DEFAULT_SERVER_CORS_ORIGINS: tuple[str, ...] = ()
DEFAULT_SERVER_EVENT_RETENTION_SECONDS = 300
DEFAULT_SERVER_MAX_RETAINED_TURNS = 1000
DEFAULT_SERVER_MAX_EVENTS_PER_TURN = 100_000
DEFAULT_SERVER_MAX_REQUEST_BYTES = 1_048_576
DEFAULT_SERVER_CANCEL_WAIT_SECONDS = 5
DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS = 10
DEFAULT_SERVER_WEB_PALETTE = "blue"
DEFAULT_SERVER_MCP_ENABLED = True
SERVER_WEB_PALETTES = frozenset({"blue", "brown", "sand"})

__all__ = [
    "ConfigError",
    "DEFAULT_BACKEND_ID",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_DB_PATH",
    "DEFAULT_SERVER_ALLOWED_HOSTS",
    "DEFAULT_SERVER_AUTH_ENABLED",
    "DEFAULT_SERVER_CANCEL_WAIT_SECONDS",
    "DEFAULT_SERVER_CORS_ORIGINS",
    "DEFAULT_SERVER_EVENT_RETENTION_SECONDS",
    "DEFAULT_SERVER_HOST",
    "DEFAULT_SERVER_MAX_EVENTS_PER_TURN",
    "DEFAULT_SERVER_MAX_REQUEST_BYTES",
    "DEFAULT_SERVER_MAX_RETAINED_TURNS",
    "DEFAULT_SERVER_MCP_ENABLED",
    "DEFAULT_SERVER_PORT",
    "DEFAULT_SERVER_SHUTDOWN_GRACE_SECONDS",
    "DEFAULT_SERVER_TOKEN_ENV",
    "DEFAULT_SERVER_WEB_PALETTE",
    "LoadedBackends",
    "ServerSettings",
    "SERVER_WEB_PALETTES",
    "load_backends",
    "load_server_settings",
    "load_workspace_edit_enabled",
    "load_workspace_write_enabled",
    "load_workspace_exec_enabled",
    "load_workspace_root",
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
    """Return the explicitly selected configuration path, if any.

    Configuration files are never discovered implicitly; callers must pass a
    path explicitly. The managed configuration resolver owns the separate
    data-directory store.
    """
    return Path(option) if option is not None else None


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
    in the configuration file, then the platform's user data directory.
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


def resolve_db_path_from_data(
    option: str | Path | None,
    data: Mapping[str, Any],
    default_path: str | Path,
) -> Path:
    """Resolve the database path from already-layered configuration values."""
    if option is not None:
        return Path(option)
    env = os.environ.get("AODEV_DB")
    if env:
        return Path(env)
    storage = data.get("storage")
    if isinstance(storage, Mapping) and isinstance(storage.get("path"), str):
        return Path(storage["path"])
    return Path(default_path)


def load_backends_from_data(
    data: Mapping[str, Any],
    *,
    registry: BackendRegistry | None = None,
) -> LoadedBackends:
    """Build configured backends from a shared resolved settings snapshot.

    Only supported entries reach the registry: entries with an unregistered
    kind or with options unrecognized for their kind stay inert and never
    invoke a provider factory.
    """
    from aodev_server.config_validation import is_supported_backend

    backend_registry = registry or default_registry()
    entries = data.get("backends")
    supported = (
        {**data, "backends": [entry for entry in entries if is_supported_backend(entry)]}
        if isinstance(entries, list)
        else data
    )
    configs = _parse_configs(supported, Path("resolved configuration"))
    logger.info("backend config source=resolved configuration backends={}", len(configs))
    return _build(configs, backend_registry)


def _workspace_root_from_data(data: Mapping[str, Any], source: str) -> Path | None:
    workspace = data.get("workspace")
    if workspace is None:
        return None
    if not isinstance(workspace, Mapping):
        raise ConfigError(f"{source}: 'workspace' must be a table")
    root = workspace.get("root")
    if root is None:
        return None
    if not isinstance(root, str):
        raise ConfigError(f"{source}: [workspace].root must be a string")
    candidate = Path(root)
    if not candidate.is_absolute():
        raise ConfigError(
            f"{source}: [workspace].root must be an absolute path (configured value: {root!r})"
        )
    resolved = candidate.resolve()
    if not resolved.is_dir() or not os.access(resolved, os.R_OK | os.X_OK):
        raise ConfigError(
            f"{source}: [workspace].root directory is missing or inaccessible: {root!r}; "
            "create it, update [workspace].root, or remove that setting to disable workspace tools"
        )
    logger.info("workspace config source={} root={}", source, resolved)
    return resolved


def load_workspace_root(config: str | Path | Mapping[str, Any] | None = None) -> Path | None:
    """Resolve the optional ``[workspace].root`` from the selected configuration.

    Returns ``None`` when no configuration file is selected or the key is
    omitted, which keeps the workspace tools disabled. The root must be an
    absolute path to an existing directory and is resolved at startup; an
    invalid value raises :class:`ConfigError` so turn commands and the regular
    server fail before executing a turn or accepting requests.
    """

    if isinstance(config, Mapping):
        return _workspace_root_from_data(config, "resolved configuration")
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
    workspace = data.get("workspace")
    if workspace is None:
        return None
    if not isinstance(workspace, Mapping):
        raise ConfigError(f"{path}: 'workspace' must be a table")
    root = workspace.get("root")
    if root is None:
        return None
    if not isinstance(root, str):
        raise ConfigError(f"{path}: [workspace].root must be a string")
    candidate = Path(root)
    if not candidate.is_absolute():
        raise ConfigError(f"{path}: [workspace].root must be an absolute path: {root}")
    resolved = candidate.resolve()
    if not resolved.is_dir() or not os.access(resolved, os.R_OK | os.X_OK):
        raise ConfigError(
            f"{path}: [workspace].root directory is missing or inaccessible: {root!r}; "
            "create it, update [workspace].root, or check its read/search permissions; "
            "remove that setting only after disabling workspace tools"
        )
    logger.info("workspace config source={} root={}", path, resolved)
    return resolved


def load_workspace_exec_enabled(config: str | Path | None = None) -> bool:
    """Resolve the optional ``[workspace].exec_enabled`` flag.

    Returns ``False`` when no configuration file is selected or the key is
    omitted. When enabled, ``[workspace].root`` must be configured and valid;
    otherwise :class:`ConfigError` is raised so the server fails at startup
    rather than silently disabling execution.
    """

    if isinstance(config, Mapping):
        workspace = config.get("workspace", {})
        enabled = workspace.get("exec_enabled", False) if isinstance(workspace, Mapping) else False
        if not isinstance(enabled, bool):
            raise ConfigError("[workspace].exec_enabled must be a boolean")
        if enabled and _workspace_root_from_data(config, "resolved configuration") is None:
            raise ConfigError("[workspace].exec_enabled requires [workspace].root")
        return enabled
    path = resolve_config_path(config)
    if path is None:
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return False
    workspace = data.get("workspace")
    if not isinstance(workspace, Mapping):
        return False
    enabled = workspace.get("exec_enabled")
    if not enabled:
        return False
    root = load_workspace_root(config)
    if root is None:
        raise ConfigError(f"{path}: [workspace].exec_enabled requires [workspace].root")
    return True


def load_workspace_edit_enabled(config: str | Path | None = None) -> bool:
    """Resolve the optional ``[workspace].edit_enabled`` flag.

    Returns ``False`` when no configuration file is selected or the key is
    omitted. The value must be a TOML boolean; any other type is a
    :class:`ConfigError` so a mistyped flag never silently disables or enables
    editing. When enabled, ``[workspace].root`` must be configured and valid.
    """

    if isinstance(config, Mapping):
        workspace = config.get("workspace", {})
        enabled = workspace.get("edit_enabled", False) if isinstance(workspace, Mapping) else False
        if not isinstance(enabled, bool):
            raise ConfigError("[workspace].edit_enabled must be a boolean")
        if enabled and _workspace_root_from_data(config, "resolved configuration") is None:
            raise ConfigError("[workspace].edit_enabled requires [workspace].root")
        return enabled
    path = resolve_config_path(config)
    if path is None:
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return False
    workspace = data.get("workspace")
    if workspace is None:
        return False
    if not isinstance(workspace, Mapping):
        raise ConfigError(f"{path}: 'workspace' must be a table")
    enabled = workspace.get("edit_enabled")
    if enabled is None:
        return False
    if not isinstance(enabled, bool):
        raise ConfigError(f"{path}: [workspace].edit_enabled must be a boolean")
    if not enabled:
        return False
    root = load_workspace_root(config)
    if root is None:
        raise ConfigError(f"{path}: [workspace].edit_enabled requires [workspace].root")
    return True


def load_workspace_write_enabled(config: str | Path | None = None) -> bool:
    """Resolve the opt-in workspace file creation and writing flag."""
    if isinstance(config, Mapping):
        workspace = config.get("workspace", {})
        enabled = workspace.get("write_enabled", False) if isinstance(workspace, Mapping) else False
        if not isinstance(enabled, bool):
            raise ConfigError("[workspace].write_enabled must be a boolean")
        if enabled and _workspace_root_from_data(config, "resolved configuration") is None:
            raise ConfigError("[workspace].write_enabled requires [workspace].root")
        return enabled
    path = resolve_config_path(config)
    if path is None:
        return False
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return False
    except tomllib.TOMLDecodeError:
        return False
    workspace = data.get("workspace")
    if workspace is None:
        return False
    if not isinstance(workspace, Mapping):
        raise ConfigError(f"{path}: 'workspace' must be a table")
    enabled = workspace.get("write_enabled", False)
    if not isinstance(enabled, bool):
        raise ConfigError(f"{path}: [workspace].write_enabled must be a boolean")
    if enabled and load_workspace_root(config) is None:
        raise ConfigError(f"{path}: [workspace].write_enabled requires [workspace].root")
    return enabled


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
    return (
        BackendConfig(id=DEFAULT_BACKEND_ID, kind="stub", enabled=True),
        BackendConfig(
            id="ollama-local",
            kind="ollama",
            params={
                "base_url": "http://localhost:11434",
                "model": None,
                "connect_timeout": 5.0,
                "read_timeout": 300.0,
            },
            enabled=True,
        ),
        BackendConfig(
            id="llamacpp-local",
            kind="llamacpp",
            params={
                "model_path": None,
                "model": None,
                "n_ctx": 0,
                "n_gpu_layers": -1,
                "n_batch": 512,
                "n_threads": None,
                "seed": -1,
                "supports_tools": False,
                "verbose": False,
            },
            enabled=True,
        ),
        BackendConfig(id="apple-fm", kind="apple-fm", params={"model": None, "max_sessions": 16}),
    )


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
        enabled = entry.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ConfigError(f"backends.{backend_id}.enabled must be a boolean")
        params = {
            key: value for key, value in entry.items() if key not in {"id", "kind", "enabled"}
        }
        configs.append(BackendConfig(id=backend_id, kind=kind, params=params, enabled=enabled))
    return tuple(configs)


def _build(
    configs: tuple[BackendConfig, ...],
    registry: BackendRegistry,
) -> LoadedBackends:
    backends: dict[str, InferenceBackend] = {}
    for config in configs:
        logger.info("backend configured id={} kind={}", config.id, config.kind)
        if config.enabled:
            backends[config.id] = registry.build(config)
        else:
            backends[config.id] = _ConfigurationDisabledBackend(config.id, config.kind)
    return LoadedBackends(configs=configs, backends=backends)


class _ConfigurationDisabledBackend:
    """Keep a disabled backend addressable without initializing its provider."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)
    _disabled_reason = _CONFIG_DISABLED_REASON

    def __init__(self, backend_id: str, kind: str) -> None:
        self.id = backend_id
        self.kind = kind

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        if False:  # make this an async generator with the protocol's return type
            yield TextDelta("")
        raise BackendError(BackendErrorKind.UNAVAILABLE, self._disabled_reason)

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=False, detail=self._disabled_reason)

    async def aclose(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """Resolved HTTP server configuration.

    Precedence for every field: command-line option, environment variable,
    configuration file, documented default.
    """

    host: str
    port: int
    token_env: str | None
    auth_enabled: bool
    allowed_hosts: tuple[str, ...]
    token: str | None
    cors_origins: tuple[str, ...]
    event_retention_seconds: int
    max_retained_turns: int
    max_events_per_turn: int
    max_request_bytes: int
    cancel_wait_seconds: int
    shutdown_grace_seconds: int
    web_dir: str | None = None
    token_file: Path | None = None
    web_palette: str = DEFAULT_SERVER_WEB_PALETTE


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


def validate_bind_address(host: str, port: int, auth_enabled: bool) -> None:
    """Refuse to bind a non-loopback address when authentication is disabled.

    Exits the process with code 2 without binding the socket. The check is
    intentionally strict: a token is cheap and exposes the API to the network
    only when explicitly opted into.
    """

    if _is_loopback(host):
        return
    if auth_enabled:
        return
    raise ConfigError(
        f"refusing to bind non-loopback address {host}:{port} without a bearer token "
        f"(set {DEFAULT_SERVER_TOKEN_ENV} or disable authentication only on loopback)"
    )


def load_server_settings(
    data: Mapping[str, Any] | None,
    *,
    host: str | None = None,
    port: int | None = None,
    token_env: str | None = None,
    no_auth: bool = False,
    db_path: str | Path | None = None,
    cors_origins: tuple[str, ...] | None = None,
    event_retention_seconds: int | None = None,
    max_retained_turns: int | None = None,
    max_events_per_turn: int | None = None,
    max_request_bytes: int | None = None,
    cancel_wait_seconds: int | None = None,
    shutdown_grace_seconds: int | None = None,
    web_dir: str | None = None,
    web_palette: str | None = None,
) -> ServerSettings:
    """Resolve server settings from option, environment, file, default.

    Authentication is on by default. The expected bearer token is resolved from
    the environment variable named by ``token_env``, otherwise from the local
    token file next to the database (created on first start). ``no_auth``
    disables authentication entirely.
    """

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

    allowed_hosts_raw = resolved(
        None,
        DEFAULT_SERVER_ALLOWED_HOSTS,
        "AODEV_SERVER_ALLOWED_HOSTS",
    )
    if isinstance(allowed_hosts_raw, (list, tuple)):
        allowed_hosts = tuple(str(part) for part in allowed_hosts_raw)
    else:
        allowed_hosts = _parse_csv(allowed_hosts_raw)

    resolved_web_dir = resolved(web_dir, None, "AODEV_SERVER_WEB_DIR")
    if resolved_web_dir is not None and not Path(resolved_web_dir).is_dir():
        raise ConfigError(f"web directory does not exist or is not a directory: {resolved_web_dir}")

    resolved_web_palette = resolved(
        web_palette,
        DEFAULT_SERVER_WEB_PALETTE,
        "AODEV_SERVER_WEB_PALETTE",
    )
    if not isinstance(resolved_web_palette, str) or resolved_web_palette not in SERVER_WEB_PALETTES:
        choices = ", ".join(sorted(SERVER_WEB_PALETTES))
        raise ConfigError(f"server.web_palette must be one of: {choices}")

    resolved_token_env = resolved(token_env, DEFAULT_SERVER_TOKEN_ENV, "AODEV_SERVER_TOKEN_ENV")

    auth_enabled = not no_auth
    token: str | None = None
    local_token_file: Path | None = None
    if auth_enabled:
        env_token = _env(resolved_token_env)
        if env_token:
            token = env_token
        elif db_path is not None:
            local_token_file = token_path(db_path)
            token = ensure_token(local_token_file)

    return ServerSettings(
        host=resolved(host, DEFAULT_SERVER_HOST, "AODEV_SERVER_HOST"),
        port=resolved(port, DEFAULT_SERVER_PORT, "AODEV_SERVER_PORT", cast=int),
        token_env=resolved_token_env,
        auth_enabled=auth_enabled,
        allowed_hosts=allowed_hosts,
        token=token,
        token_file=local_token_file,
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
        web_palette=resolved_web_palette,
    )


def load_server_settings_from_toml(
    config: str | Path | Mapping[str, Any] | None = None,
    *,
    no_auth: bool = False,
    db_path: str | Path | None = None,
    **overrides: Any,
) -> ServerSettings:
    """Load ``[server]`` settings from the config file plus CLI/env overrides.

    Precedence for every field: explicit override, environment variable,
    configuration file, documented default.
    """

    data: Mapping[str, Any] = {}
    if isinstance(config, Mapping):
        data = config
    else:
        path = resolve_config_path(config)
        if path is not None and path.is_file():
            try:
                data = tomllib.loads(path.read_text(encoding="utf-8")) or {}
            except (OSError, tomllib.TOMLDecodeError):
                data = {}
    return load_server_settings(data, no_auth=no_auth, db_path=db_path, **overrides)
