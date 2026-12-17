"""One catalog of inspectable AoDev parts and the built-in tool surface."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Literal

from aodev_core.errors import ToolArgumentError

Operation = Literal["describe", "list", "get"]

OPERATIONS: tuple[Operation, ...] = ("describe", "list", "get")
OP_TOOL: Mapping[Operation, str] = {
    "describe": "system_describe",
    "list": "system_list",
    "get": "system_get",
}
TOOL_OPERATION: Mapping[str, Operation] = {tool: op for op, tool in OP_TOOL.items()}
SYSTEM_TOOL_NAMES: tuple[str, ...] = (
    "system_describe",
    "system_list",
    "system_get",
    "system_self",
)


@dataclass(frozen=True, slots=True)
class FilterSpec:
    name: str
    required: bool = False


@dataclass(frozen=True, slots=True)
class Part:
    id: str
    aliases: tuple[str, ...]
    summary: str
    operations: tuple[Operation, ...]
    entity: bool = False
    filters: Mapping[Operation, tuple[FilterSpec, ...]] = field(default_factory=dict)
    include: Mapping[Operation, tuple[str, ...]] = field(default_factory=dict)

    def supports(self, operation: Operation) -> bool:
        return operation in self.operations

    def filter_specs(self, operation: Operation) -> tuple[FilterSpec, ...]:
        return self.filters.get(operation, ())

    def include_values(self, operation: Operation) -> tuple[str, ...]:
        return self.include.get(operation, ())


def _part(
    id: str,
    aliases: tuple[str, ...],
    summary: str,
    operations: tuple[Operation, ...],
    *,
    entity: bool = False,
    filters: Mapping[Operation, tuple[FilterSpec, ...]] | None = None,
    include: Mapping[Operation, tuple[str, ...]] | None = None,
) -> Part:
    return Part(
        id=id,
        aliases=aliases,
        summary=summary,
        operations=operations,
        entity=entity,
        filters=filters or {},
        include=include or {},
    )


PARTS: tuple[Part, ...] = (
    _part(
        "agent",
        ("agents",),
        "agents and their resolved settings",
        ("describe", "list", "get"),
        entity=True,
        include={"get": ("text",)},
    ),
    _part(
        "backend",
        ("backends",),
        "backend selection and configured model",
        ("describe", "list", "get"),
        entity=True,
    ),
    _part("board", ("boards",), "current project board", ("describe",)),
    _part(
        "capability",
        ("capabilities",),
        "Server capability identifiers advertised by Info.",
        ("describe", "list"),
        entity=True,
    ),
    _part(
        "config",
        ("configuration", "settings"),
        "startup sources and staged configuration",
        ("describe", "list"),
        filters={"list": (FilterSpec("section"),)},
    ),
    _part(
        "credentials",
        (),
        "credential values and references are restricted",
        ("describe",),
    ),
    _part(
        "defaults",
        ("default",),
        "release defaults and inheritance",
        ("describe", "get"),
    ),
    _part("delegation", (), "executor selection and limits", ("describe",)),
    _part(
        "integration",
        ("integrations",),
        "integration status and selections",
        ("describe", "list", "get"),
        entity=True,
    ),
    _part("logs", (), "logs and raw provider diagnostics are restricted", ("describe",)),
    _part(
        "memory",
        (),
        "memory recall, scopes and stored entries",
        ("describe",),
    ),
    _part(
        "memory-stats",
        ("memory_stats",),
        "aggregate memory statistics",
        ("describe", "get"),
    ),
    _part(
        "model",
        ("models",),
        "exact eligible models",
        ("describe", "list"),
        filters={"list": (FilterSpec("backend_id", required=True),)},
    ),
    _part(
        "openspec",
        (),
        "project OpenSpec availability",
        ("describe",),
    ),
    _part(
        "plan-review",
        ("plan_review",),
        "plan review and decisions are reserved for the bound human",
        ("describe",),
    ),
    _part(
        "project",
        ("projects",),
        "scoped project and feature switches",
        ("describe", "list", "get"),
        entity=True,
    ),
    _part(
        "role",
        ("roles",),
        "shared roles, overrides and assignments",
        ("describe", "list", "get"),
        entity=True,
        include={"list": ("archived",)},
    ),
    _part("server", (), "server and runtime inventory", ("describe",)),
    _part(
        "session",
        ("sessions",),
        "current session settings",
        ("describe", "get"),
        entity=True,
    ),
    _part(
        "skill",
        ("skills",),
        "Skills and effective attachments",
        ("describe", "list", "get"),
        entity=True,
        include={"get": ("text",)},
    ),
    _part(
        "skill-installation",
        ("skill_installation",),
        "installation uses an operator confirmation",
        ("describe",),
    ),
    _part("tool", ("tools",), "current tool selections and eligibility", ("describe",)),
    _part(
        "transcripts",
        (),
        "conversation transcripts are outside system inspection",
        ("describe",),
    ),
    _part(
        "workspace",
        ("workspaces",),
        "session-scoped workspace",
        ("describe", "list", "get"),
    ),
)

_PARTS_BY_ID: dict[str, Part] = {part.id: part for part in PARTS}
_ALIAS_INDEX: dict[str, str] = {}
for _part_item in PARTS:
    for _name in (_part_item.id, *_part_item.aliases):
        if _name in _ALIAS_INDEX and _ALIAS_INDEX[_name] != _part_item.id:
            raise ValueError(f"duplicate catalog kind or alias: {_name}")
        _ALIAS_INDEX[_name] = _part_item.id


def normalize_kind(value: str) -> str:
    """Resolve a kind spelling or alias to its canonical identifier."""

    key = value.strip().lower()
    return _ALIAS_INDEX.get(key, key)


def lookup_kind(value: object) -> Part | None:
    if not isinstance(value, str):
        return None
    return _PARTS_BY_ID.get(normalize_kind(value))


def kinds_for(operation: Operation) -> tuple[str, ...]:
    return tuple(sorted(part.id for part in PARTS if part.supports(operation)))


def filter_names(operation: Operation) -> tuple[str, ...]:
    return tuple(sorted({spec.name for part in PARTS for spec in part.filter_specs(operation)}))


def parts_supporting_filter(operation: Operation, name: str) -> tuple[str, ...]:
    return tuple(
        sorted(
            part.id
            for part in PARTS
            if any(spec.name == name for spec in part.filter_specs(operation))
        )
    )


def include_values_for(operation: Operation) -> tuple[str, ...]:
    return tuple(sorted({value for part in PARTS for value in part.include_values(operation)}))


def include_places(name: str) -> list[tuple[Operation, tuple[str, ...]]]:
    places = []
    for operation in OPERATIONS:
        kinds = tuple(sorted(part.id for part in PARTS if name in part.include_values(operation)))
        if kinds:
            places.append((operation, kinds))
    return places


def _allowed_text(values: tuple[str, ...]) -> str:
    return ", ".join(values) if values else "none"


def redirect_call(part: Part) -> str:
    if part.supports("get"):
        return f'system_get(kind="{part.id}", id="current")'
    if part.supports("list"):
        required = [spec.name for spec in part.filter_specs("list") if spec.required]
        extra = "".join(f', {name}="<{name}>"' for name in required)
        return f'system_list(kind="{part.id}"{extra})'
    return f'system_describe(kind="{part.id}")'


_OP_ADJECTIVE: Mapping[Operation, str] = {
    "describe": "describable",
    "list": "listable",
    "get": "gettable",
}


def require_part(value: object, *, tool: str, operation: Operation) -> Part:
    accepted = kinds_for(operation)
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError("kind must be a nonempty string.", detail="invalid kind argument")
    part = lookup_kind(value)
    if part is None:
        message = f'unknown kind "{value}". {tool} accepts: {", ".join(accepted)}.'
        matches = get_close_matches(value.strip().lower(), accepted, n=1, cutoff=0.6)
        if matches:
            message += f' Did you mean "{matches[0]}"?'
        raise ToolArgumentError(message, detail="unknown kind")
    if not part.supports(operation):
        target = redirect_call(part)
        raise ToolArgumentError(
            f'"{part.id}" is not {_OP_ADJECTIVE[operation]}. Use {target}. '
            f"{tool} accepts: {', '.join(accepted)}.",
            detail="unsupported kind operation",
        )
    return part


def resolve_filters(
    part: Part,
    operation: Operation,
    arguments: Mapping[str, object],
    *,
    tool: str,
) -> dict[str, str | None]:
    declared = {spec.name: spec for spec in part.filter_specs(operation)}
    for name in filter_names(operation):
        if name not in arguments:
            continue
        if name not in declared:
            owners = parts_supporting_filter(operation, name)
            if len(owners) == 1:
                where = f'kind "{owners[0]}"'
            else:
                where = "kinds " + ", ".join(f'"{owner}"' for owner in owners)
            raise ToolArgumentError(
                f"{name} applies only to {where}.",
                detail=f"inapplicable filter: {name}",
            )
    for name, spec in declared.items():
        if name not in arguments:
            if spec.required:
                raise ToolArgumentError(
                    f'{tool} kind "{part.id}" requires {name}.',
                    detail=f"missing filter: {name}",
                )
            continue
        value = arguments[name]
        if not isinstance(value, str) or not value:
            raise ToolArgumentError(
                f"{name} must be a nonempty string.",
                detail=f"invalid filter: {name}",
            )
    return {spec.name: arguments.get(spec.name) for spec in part.filter_specs(operation)}


def resolve_include(
    part: Part,
    operation: Operation,
    arguments: Mapping[str, object],
) -> tuple[str, ...]:
    allowed = part.include_values(operation)
    allowed_text = _allowed_text(allowed)
    if "include" not in arguments:
        return ()
    value = arguments["include"]
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ToolArgumentError(
            f"include must be an array of strings. Allowed values: {allowed_text}.",
            detail="invalid include argument",
        )
    if len(set(value)) != len(value):
        raise ToolArgumentError(
            f"include must not contain duplicates. Allowed values: {allowed_text}.",
            detail="duplicate include value",
        )
    normalized = tuple(sorted(value))
    for name in normalized:
        if name in allowed:
            continue
        places = include_places(name)
        if places:
            target_operation, kinds = places[0]
            if len(kinds) == 1:
                where = f"kind {kinds[0]}"
            else:
                where = "kinds " + ", ".join(kinds)
            raise ToolArgumentError(
                f'include "{name}" applies only to {OP_TOOL[target_operation]} for {where}.',
                detail=f"inapplicable include: {name}",
            )
        raise ToolArgumentError(
            f'include "{name}" is invalid. Allowed values: {allowed_text}.',
            detail=f"invalid include: {name}",
        )
    return normalized
