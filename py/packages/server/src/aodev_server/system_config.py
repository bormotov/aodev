"""Structured public snapshot of the resolved startup configuration.

Builds the ``SystemConfig`` and ``SystemConfigSources`` DTOs served by
``getSystemConfig`` and ``getSystemConfigSources`` from a
:class:`aodev_server.managed_config.ResolvedConfiguration`.

The snapshot is captured during startup and never regenerated on request.
Secret values are masked before the snapshot is handed to the HTTP layer;
environment-variable reference names are preserved without looking up or
copying their resolved contents.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from aodev_server.api.models.system_config import (
    ConfigComponentRuntime,
    SystemConfig,
    SystemConfigOption,
)
from aodev_server.api.models.system_config_sources import (
    ConfigSource,
    SystemConfigSources,
)
from aodev_server.managed_config import ResolvedConfiguration

REDACTED = "[redacted]"

# Scalar fields whose values are environment-variable reference names.  The
# name itself is not secret and is preserved; the resolved contents are never
# looked up or copied.
_ENV_REF_FIELDS = frozenset({"api_key_env", "token_env"})

# Leaf field names whose values are URLs and whose userinfo (credentials) must
# be redacted even though the field itself is not secret.
_URL_LEAF_FIELDS = frozenset({"base_url"})

# Leaf field name fragments that mark a value as secret, unless the field is
# an environment reference (handled above).
_SECRET_FRAGMENTS = frozenset({"secret", "token", "password", "api_key"})


def _redact_url_credentials(value: str) -> str:
    """Redact the userinfo (user:password) portion of a URL, if present."""

    return re.sub(r"://[^@/\s]+@", "://****@", value)


def _mask_scalar(leaf_key: str, value: Any) -> Any:
    """Return a sanitized rendering of a scalar option value."""

    last = leaf_key.lower()
    if isinstance(value, str) and last in _URL_LEAF_FIELDS:
        return _redact_url_credentials(value)
    if last in _ENV_REF_FIELDS:
        # Environment reference names are not secret material.
        return value
    if any(fragment in last for fragment in _SECRET_FRAGMENTS):
        return REDACTED
    return value


def _mask_value(dotted_key: str, value: Any) -> Any:
    """Sanitize an option value, redacting secrets in scalars and structures."""

    if isinstance(value, dict):
        return {str(k): _mask_value(f"{dotted_key}.{k}", v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_value(f"{dotted_key}[]", item) for item in value]
    leaf_key = dotted_key.split(".")[-1]
    return _mask_scalar(leaf_key, value)


def _public_source(internal: str, managed_path: str) -> str:
    """Convert an internal source label to its public contract form."""

    if internal == "built-in default":
        return "default"
    if internal == managed_path:
        return "managed"
    if internal.startswith("--"):
        return "cli"
    if internal.startswith("AODEV_"):
        return "env"
    # A file path that is not the managed path.
    return f"config:{internal}"


def _iter_options(values: dict[str, Any]):
    """Yield ``(path, value)`` for every leaf option, handling backend lists."""

    def walk(mapping: dict[str, Any], prefix: tuple[str, ...]):
        for key, child in mapping.items():
            path = (*prefix, str(key))
            if path[0] == "backends" and isinstance(child, list):
                for entry in child:
                    if isinstance(entry, dict) and "id" in entry:
                        backend_id = str(entry["id"])
                        for name, option in entry.items():
                            if name != "id":
                                yield ("backends", backend_id, str(name)), option
            elif isinstance(child, dict):
                yield from walk(child, path)
            else:
                yield path, child

    yield from walk(values, ())


def build_system_config(
    resolved: ResolvedConfiguration,
    components: list[ConfigComponentRuntime] | None = None,
) -> SystemConfig:
    """Build the sanitized ``SystemConfig`` snapshot from resolved settings.

    ``components`` carries runtime metadata for components disabled by a
    startup check (for example an Apple Foundation Models backend that is
    ineligible on the startup platform), reported separately from their
    configured options.
    """

    managed_path_str = str(resolved.managed_path)
    options: list[SystemConfigOption] = []

    for path, value in _iter_options(resolved.values):
        internal_source = resolved.sources.get(path, "built-in default")
        key = list(path)
        backend_id: str | None = None
        if path and path[0] == "backends" and len(path) >= 2:
            backend_id = str(path[1])
            key = list(path[2:])
        public_source = _public_source(internal_source, managed_path_str)
        options.append(
            SystemConfigOption(
                key=key,
                value=_mask_value(".".join(path), value),
                source=public_source,
                backend_id=backend_id,
            )
        )

    # Loader-supplied default: the derived database path (only when not set by
    # a higher layer and therefore not already tracked in sources).
    if ("storage", "path") not in resolved.sources:
        options.append(
            SystemConfigOption(
                key=["storage", "path"],
                value=str(resolved.default_db_path),
                source="default",
            )
        )

    return SystemConfig(
        managed_path=managed_path_str,
        options=options,
        components=components,
    )


def collect_component_runtime(
    backends: Mapping[str, Any],
) -> list[ConfigComponentRuntime] | None:
    """Collect runtime metadata for components disabled by a startup check.

    Reads the eligibility outcome already recorded by each backend during
    construction (currently the Apple Foundation Models backend records its
    platform/SDK result in ``_disabled_reason``). A component is reported
    when its recorded outcome indicates disablement; its configured options
    and provenance remain visible in ``options``.
    """

    components: list[ConfigComponentRuntime] = []
    for backend_id, backend in backends.items():
        disabled_reason = getattr(backend, "_disabled_reason", None)
        if disabled_reason is None:
            continue
        components.append(
            ConfigComponentRuntime(
                backend_id=str(backend_id),
                state="disabled",
                reason=str(disabled_reason) or "startup eligibility check failed",
            )
        )
    return components or None


def build_system_config_sources(resolved: ResolvedConfiguration) -> SystemConfigSources:
    """Build the ordered ``SystemConfigSources`` snapshot from resolved settings."""

    sources = [
        ConfigSource(kind=entry.kind, location=entry.location, used=entry.used)
        for entry in resolved.startup_sources
    ]
    return SystemConfigSources(sources=sources)


__all__ = [
    "build_system_config",
    "build_system_config_sources",
    "collect_component_runtime",
]
