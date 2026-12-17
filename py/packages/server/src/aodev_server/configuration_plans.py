"""Parse typed configuration plans and bind their declared dependencies."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from typing import Any

from aodev_core.agent_roles import AgentSettingValues
from aodev_core.change_plans import PLAN_BYTE_LIMIT, relative_directory
from aodev_core.skill_refs import SkillRef
from pydantic import ValidationError

from aodev_server.api.models.configuration_plan_submission import ConfigurationPlanSubmission
from aodev_server.change_plans import InvalidChangePlan, PlanDiagnostic, _safe_text

_NULLABLE_FIELDS = {
    "model",
    "workspace",
    "directory",
    "title",
    "skill",
    "role",
    "name",
    "enabled",
    "connect_timeout",
    "read_timeout",
    "n_ctx",
    "n_gpu_layers",
    "n_batch",
    "n_threads",
    "seed",
    "max_sessions",
    "verbose",
    "keep_alive",
    "think",
}
_GROUPS = {"skills", "integrations", "tools", "delegation_executors"}
_MANAGED_SECTIONS = {"memory", "logging", "server", "repetition_detection"}


@dataclass(frozen=True, slots=True)
class ConfigurationOperation:
    key: str
    kind: str
    operation: str
    fields: dict[str, Any]
    target_id: str | None = None
    dependencies: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = {
            "key": self.key,
            "kind": self.kind,
            "operation": self.operation,
            "fields": self.fields,
        }
        if self.target_id is not None:
            result["target_id"] = self.target_id
        return result


@dataclass(frozen=True, slots=True)
class ConfigurationPlan:
    items: tuple[ConfigurationOperation, ...]

    @classmethod
    def parse(cls, payload: object) -> ConfigurationPlan:
        try:
            encoded = json.dumps(payload, allow_nan=False, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError, RecursionError, UnicodeError):
            raise InvalidChangePlan((PlanDiagnostic("invalid_json", ("items",)),)) from None
        if len(encoded) > PLAN_BYTE_LIMIT:
            raise InvalidChangePlan((PlanDiagnostic("plan_too_large", ("items",)),))
        if not isinstance(payload, dict) or set(payload) != {"items"}:
            raise InvalidChangePlan((PlanDiagnostic("invalid_fields", ("items",)),))
        raw_items = payload["items"]
        if not isinstance(raw_items, list) or not 1 <= len(raw_items) <= 64:
            raise InvalidChangePlan((PlanDiagnostic("invalid_items", ("items",)),))

        items = []
        errors = []
        for index, raw in enumerate(raw_items):
            path = ("items", index)
            try:
                # Use the generated strict DTO for the structural contract. Passing JSON
                # preserves enum checks without weakening booleans or numeric types.
                dto = (
                    ConfigurationPlanSubmission.model_validate_json(
                        json.dumps({"items": [raw]}, ensure_ascii=False), strict=True
                    )
                    .items[0]
                    .root
                )
                item = ConfigurationOperation(**dto.model_dump(mode="json", exclude_unset=True))
                _validate_fields(item)
                items.append(item)
            except (ValueError, ValidationError):
                errors.append(PlanDiagnostic("invalid_fields", (*path, "fields")))
        if errors:
            raise InvalidChangePlan(tuple(errors))
        return cls(_resolve_dependencies(items))

    def to_dict(self) -> dict[str, Any]:
        return {"items": [item.to_dict() for item in self.items]}


def _text_values(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _text_values(value)
    elif isinstance(node, list):
        for item in node:
            yield from _text_values(item)


def _validate_fields(item: ConfigurationOperation) -> None:
    fields = item.fields
    if not fields:
        raise ValueError("At least one field is required")
    _safe_text(item.key)
    if item.target_id is not None:
        _safe_text(item.target_id)
    for value in _text_values(fields):
        _safe_text(value)
    for field, value in fields.items():
        if value is None and (
            field not in _NULLABLE_FIELDS or field == "name" and item.kind != "backend"
        ):
            raise ValueError("Field cannot be null")
    if fields.get("directory") is not None:
        relative_directory(fields["directory"])
    if item.kind != "backend" and "name" in fields:
        fields["name"] = fields["name"].strip()
    if item.kind == "skill" and "description" in fields and not fields["description"].strip():
        raise ValueError("Description must be nonblank")
    if item.kind == "skill" and "project_label" in fields:
        raise ValueError("Reserved Skill metadata")
    if item.kind == "managed_config":
        if set(fields) - _MANAGED_SECTIONS or any(not change for change in fields.values()):
            raise ValueError("Configuration patch is empty")
    if "panel" in fields and fields["panel"].get("tab") == "":
        raise ValueError("Session panel tab must be nonblank")
    settings = fields.get("settings", {})
    if "settings" in fields and not settings:
        raise ValueError("Settings patch is empty")
    overrides = settings.get("overrides", fields.get("overrides", {}))
    if overrides is None or any(overrides.get(group, {}) is None for group in _GROUPS):
        raise ValueError("Setting groups must be objects")
    AgentSettingValues().patch(overrides)
    for path in overrides.get("skills", {}):
        if SkillRef.parse(path).legacy:
            raise ValueError("Skill selections must be qualified")


def _references(item: ConfigurationOperation) -> Iterator[tuple[str, dict]]:
    for key in ("workspace", "skill"):
        if item.fields.get(key) is not None:
            yield "workspace" if key == "workspace" else "skill", item.fields[key]
    if role := item.fields.get("settings", {}).get("role"):
        yield "role", role
    for skill in item.fields.get("skills", ()):
        yield "skill", skill


def _resolve_dependencies(
    items: list[ConfigurationOperation],
) -> tuple[ConfigurationOperation, ...]:
    from dataclasses import replace

    by_key = {item.key: item for item in items}
    targets: set[tuple[str, str, str]] = set()
    directories: set[tuple[str, str, str]] = set()
    checked = []
    errors = []
    for index, item in enumerate(items):
        path = ("items", index)
        if item.key not in by_key or by_key[item.key] is not item:
            errors.append(PlanDiagnostic("duplicate_key", (*path, "key")))
        scope = json.dumps(item.fields.get("workspace"), sort_keys=True, ensure_ascii=False)
        target = (item.kind, item.target_id or item.fields.get("name", ""), scope)
        if target in targets:
            errors.append(PlanDiagnostic("duplicate_target", path))
        targets.add(target)
        if item.operation == "create" and (directory := item.fields.get("directory")):
            destination = (item.kind, scope, directory)
            if destination in directories:
                errors.append(PlanDiagnostic("duplicate_target", (*path, "fields", "directory")))
            directories.add(destination)
        dependencies: dict[str, None] = {}
        seen: set[tuple[str, str]] = set()
        for kind, ref in _references(item):
            signature = kind, json.dumps(ref, sort_keys=True, ensure_ascii=False)
            if signature in seen:
                errors.append(PlanDiagnostic("duplicate_reference", (*path, "fields", kind)))
            seen.add(signature)
            if ref["kind"] == "item":
                dependency = by_key.get(ref["key"])
                if (
                    dependency is None
                    or dependency.kind != kind
                    or dependency.operation != "create"
                ):
                    errors.append(PlanDiagnostic("invalid_reference", (*path, "fields", kind)))
                else:
                    dependencies[dependency.key] = None
            elif ref["kind"] == "qualified":
                try:
                    if SkillRef.parse(ref["path"]).legacy:
                        raise ValueError("Skill reference must be qualified")
                except ValueError:
                    errors.append(PlanDiagnostic("invalid_reference", (*path, "fields", kind)))
            else:
                ident = ref["id"]
                if not ident.isascii() or not all(c.isalnum() or c in "_-" for c in ident):
                    errors.append(PlanDiagnostic("invalid_reference", (*path, "fields", kind)))
        checked.append(replace(item, dependencies=tuple(dependencies)))
    if errors:
        raise InvalidChangePlan(tuple(errors))
    try:
        tuple(TopologicalSorter({item.key: item.dependencies for item in checked}).static_order())
    except CycleError:
        raise InvalidChangePlan((PlanDiagnostic("dependency_cycle", ("items",)),)) from None
    return tuple(checked)
