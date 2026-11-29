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

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from aodev_server.api.models.system_config import (
    ConfigComponentRuntime,
    SystemConfig,
    SystemConfigOption,
)
from aodev_server.api.models.system_config_patch_result import (
    SystemConfigChange,
    SystemConfigPatchResult,
)
from aodev_server.api.models.system_config_sources import (
    ConfigSource,
    SystemConfigSources,
)
from aodev_server.config import DEFAULT_SERVER_ALLOWED_HOSTS
from aodev_server.config_redaction import mask_option
from aodev_server.config_validation import is_supported_option_path, supported_option_paths
from aodev_server.managed_config import (
    ResolvedConfiguration,
    config_options,
    managed_fallback_values,
)
from aodev_server.managed_store import ManagedPatchResult, option_values_equal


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


def _option_identity(path: tuple[str, ...]) -> tuple[list[str], str | None]:
    if path[0] == "backends" and len(path) == 3:
        return list(path[2:]), path[1]
    return list(path), None


def _effective_options(
    values: Mapping[str, Any], default_db_path: Path
) -> dict[tuple[str, ...], Any]:
    options = dict(config_options(values))
    options.setdefault(("storage", "path"), str(default_db_path))
    options.setdefault(("server", "allowed_hosts"), list(DEFAULT_SERVER_ALLOWED_HOSTS))
    for entry in values.get("backends", ()):
        options.setdefault(("backends", entry["id"], "enabled"), entry.get("enabled", True))
        if entry["kind"] == "stub":
            options.setdefault(("backends", entry["id"], "name"), entry["id"])
        elif entry["kind"] == "ollama":
            options.setdefault(("backends", entry["id"], "options"), {})
    for path in supported_option_paths(values):
        options.setdefault(path, None)
    # Unknown sections, unknown keys and inert backend entries carried by a
    # file layer never become option rows; supported options keep their value
    # and provenance.
    return {
        path: value for path, value in options.items() if is_supported_option_path(path, values)
    }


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

    for path, value in _effective_options(resolved.values, resolved.default_db_path).items():
        key, backend_id = _option_identity(path)
        options.append(
            SystemConfigOption(
                key=key,
                value=mask_option(path, value),
                source=_public_source(resolved.source(*path), managed_path_str),
                backend_id=backend_id,
            )
        )

    return SystemConfig(
        managed_path=managed_path_str,
        options=options,
        components=components,
    )


def project_pending_config(
    snapshot: SystemConfig, startup: ResolvedConfiguration, managed: dict[str, Any]
) -> dict[str, Any]:
    """Add managed pending values to a serialized copy of the startup snapshot.

    Only supported options of the stored document create pending rows: unknown
    sections, unknown keys and inert backend entries stay invisible even when
    they appear on disk after startup.
    """
    result = snapshot.model_dump(mode="json", exclude={"options": {"__all__": {"pending_value"}}})
    by_path = {
        ("backends", row["backend_id"], *row["key"])
        if row.get("backend_id") is not None
        else tuple(row["key"]): row
        for row in result["options"]
    }
    running = _effective_options(startup.values, startup.default_db_path)
    stored = dict(config_options(managed))
    current = {
        path: value for path, value in stored.items() if is_supported_option_path(path, managed)
    }
    baseline = dict(config_options(startup.managed_values))
    for path, value in current.items():
        if option_values_equal(value, running.get(path)):
            continue
        row = by_path.get(path)
        if row is None:
            key, backend_id = _option_identity(path)
            row = {"key": key, "backend_id": backend_id, "value": None, "source": "default"}
            result["options"].append(row)
        row["pending_value"] = mask_option(path, value)

    removed = baseline.keys() - stored.keys()
    if removed:
        fallback = _effective_options(
            managed_fallback_values(startup, managed), startup.default_db_path
        )
        for path in removed & by_path.keys():
            if not option_values_equal(fallback.get(path), running.get(path)):
                by_path[path]["pending_value"] = None
    return result


def project_config_changes(
    startup: ResolvedConfiguration, result: ManagedPatchResult
) -> dict[str, Any]:
    running = _effective_options(startup.values, startup.default_db_path)
    changes = []
    for change in result.changes:
        key, backend_id = _option_identity(change.path)
        source = _public_source(startup.source(*change.path), str(startup.managed_path))
        row = SystemConfigChange(
            key=key,
            stored_value=mask_option(change.path, change.after),
            effective_value=mask_option(change.path, running.get(change.path)),
            restart_required=True,
        )
        if backend_id is not None:
            row.backend_id = backend_id
        if source in {"env", "cli"} or source.startswith("config:"):
            row.overridden_by = source
        changes.append(row)
    return SystemConfigPatchResult(changes=changes).model_dump(mode="json", exclude_unset=True)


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
