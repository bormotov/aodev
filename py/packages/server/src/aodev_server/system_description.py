"""Installed description metadata and scoped effective configuration rows.

The JSON projection next to this module is generated from the shipped API
schemas and the managed option definitions. These helpers only read it and
apply the running session's workspace scope to effective configuration.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from aodev_server.api.models.system_config import SystemConfig
from aodev_server.config_redaction import mask_option
from aodev_server.system_info import InspectionScope


@dataclass(frozen=True, slots=True)
class EntityDescription:
    name: str
    description: str
    fields: tuple[dict[str, Any], ...]
    relationships: tuple[str, ...]
    ui: dict[str, Any]
    values: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SettingDescription:
    path: tuple[str, ...]
    type: str
    ui: dict[str, Any]
    backend_kind: str | None = None
    default: Any = None
    policy: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class SettingRow:
    path: tuple[str, ...]
    value: Any
    source: str
    type: str
    location: dict[str, Any]
    editable: bool
    restart_required: bool
    pending: bool = False
    pending_value: Any = None


def _load() -> dict[str, Any]:
    text = (
        resources.files("aodev_server")
        .joinpath("system_description.json")
        .read_text(encoding="utf-8")
    )
    return json.loads(text)


_DATA = _load()
AREAS: dict[str, dict[str, Any]] = _DATA.get("areas", {})

ENTITIES: dict[str, EntityDescription] = {
    name: EntityDescription(
        name=name,
        description=item["description"],
        fields=tuple(item["fields"]),
        relationships=tuple(item["relationships"]),
        ui=dict(item["ui"]),
        values=tuple(item.get("values", ())),
    )
    for name, item in _DATA["entities"].items()
}

SETTINGS: tuple[SettingDescription, ...] = tuple(
    SettingDescription(
        path=tuple(item["path"]),
        type=item["type"],
        ui=dict(item["ui"]),
        default=item.get("default"),
        policy=item.get("policy"),
    )
    for item in _DATA["settings"]
)
BACKEND_SETTINGS: tuple[SettingDescription, ...] = tuple(
    SettingDescription(
        path=("backends", item["name"]),
        type=item["type"],
        ui=dict(item["ui"]),
        backend_kind=item["kind"],
        policy=item.get("policy"),
    )
    for item in _DATA["backend_settings"]
)


def describe_entity(name: str) -> EntityDescription | None:
    return ENTITIES.get(name)


def entity_names() -> tuple[str, ...]:
    return tuple(sorted(ENTITIES))


def configuration_rows(
    snapshot: SystemConfig,
    scope: InspectionScope,
    *,
    editable: bool | None = None,
) -> tuple[SettingRow, ...]:
    """Project effective startup values under the session's safe scope."""

    setting_index = {setting.path: setting for setting in SETTINGS}
    backend_index = {setting.path: setting for setting in BACKEND_SETTINGS}
    rows: list[SettingRow] = []
    for option in snapshot.options:
        if option.backend_id is None:
            path = tuple(option.key)
            description = setting_index.get(path)
        else:
            path = ("backends", option.backend_id, *option.key)
            description = backend_index.get(("backends", *option.key))
        if description is None:
            continue
        if description.policy and description.policy["inspection"].startswith("Excluded"):
            continue
        value = _scoped_value(path, mask_option(path, option.value), scope)
        pending = "pending_value" in option.model_fields_set
        source = "config" if option.source.startswith("config:") else option.source
        location = dict(description.ui)
        is_editable = bool(description.ui.get("editable"))
        if editable is False:
            is_editable = False
            if path[0] == "backends" and len(path) == 3:
                location["file"] = f"aodev.toml [backends.{path[1]}]"
            else:
                location["file"] = f"aodev.toml [{path[0]}]"
        rows.append(
            SettingRow(
                path=path,
                value=value,
                source=source,
                type=description.type,
                location=location,
                editable=is_editable,
                restart_required=bool(description.ui.get("restart_required")),
                pending=pending,
                pending_value=(
                    _scoped_value(path, mask_option(path, option.pending_value), scope)
                    if pending
                    else None
                ),
            )
        )
    return tuple(sorted(rows, key=lambda row: ".".join(row.path)))


def _scoped_value(path: tuple[str, ...], value: Any, scope: InspectionScope) -> Any:
    root = scope.workspace_root
    if path == ("workspace", "root"):
        if value is None:
            return None
        try:
            return value if root is not None and Path(value) == root else None
        except (OSError, TypeError):
            return None
    if path == ("disk_skills", "workspace_roots"):
        if not isinstance(value, list) or root is None:
            return []
        return [item for item in value if isinstance(item, str) and _matches(item, root)]
    if path == ("disk_skills", "project_roots"):
        if not isinstance(value, list) or root is None:
            return []
        return [item for item in value if isinstance(item, str) and _inside(item, root)]
    return value


def _matches(value: str, root: Path) -> bool:
    try:
        return Path(value) == root
    except (OSError, TypeError):
        return False


def _inside(value: str, root: Path) -> bool:
    try:
        return Path(value).is_relative_to(root)
    except (OSError, TypeError, ValueError):
        return False
