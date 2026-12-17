"""Inventory and compare the inputs to the agent-facing system catalog."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from aodev_core.domain import AgentConfig, MemoryToolName, Session, ToolMode
from aodev_core.tools import LoadSkillTool
from aodev_core.user_input import ASK_USER_TOOL_SPEC
from aodev_server.change_plan_tools import SubmitChangePlanTool
from aodev_server.composition import build_tools
from aodev_server.config_validation import supported_backend_kinds, supported_option_paths
from aodev_server.integrations import BUILTIN_INTEGRATIONS
from aodev_server.kanban_tools import project_board_tools
from aodev_server.runtime.delegation_tools import DelegateTask, FinishAssignment, YieldAssignment
from aodev_server.system_info import InspectionScope, SystemCatalogReader, SystemInspectionReader
from aodev_server.system_parts import PARTS, TOOL_OPERATION, kinds_for
from aodev_server.system_tools import SystemToolSuite, TurnToolSelection
from aodev_store import InMemorySessionStore

RESOURCE_SCHEMAS = (
    "agent",
    "agent_defaults",
    "agent_setting_values",
    "agent_setting_overrides_patch",
    "agent_settings",
    "agent_create",
    "agent_patch",
    "role",
    "role_create",
    "role_patch",
    "backend",
    "integration",
    "integration_patch",
    "project",
    "project_create",
    "project_patch",
    "session",
    "session_panel",
    "skill",
    "skill_create",
    "skill_patch",
    "info",
    "system_config",
    "system_config_sources",
    "system_config_option",
    "system_config_patch",
    "change_plan_detail",
    "configuration_plan_detail",
    "configuration_plan_page",
    "change_plan_metadata",
    "role_agent_reference",
    "backend_model_catalog",
    "delegation_settings",
    "delegation_executor",
    "inventory",
    "project_board",
    "project_board_card",
    "project_board_column",
    "project_board_transition",
    "openspec_state",
    "openspec_change_detail",
    "openspec_action",
    "skill_install_targets",
    "skill_install_preview",
    "skill_install_result",
    "memory_stats",
    "memory_entry",
)
POLICY_PATH = Path(__file__).with_name("system_catalog_policy.json")

AREAS = {
    "server": ("server and runtime inventory", "system_describe kind=server", None),
    "config": (
        "startup sources and staged configuration",
        "system_list kind=config",
        "managed_config",
    ),
    "agent": ("agents and their resolved settings", "system_get kind=agent", "agent"),
    "role": ("shared roles, overrides and assignments", "system_get kind=role", "role"),
    "defaults": (
        "release defaults and inheritance",
        "system_get kind=defaults id=current",
        None,
    ),
    "delegation": ("executor selection and limits", "system_self", "agent"),
    "tool": ("current tool selections and eligibility", "system_self", "agent"),
    "skill": ("Skills and effective attachments", "system_get kind=skill", "skill"),
    "skill-installation": ("installation uses an operator confirmation", "WebUI Skills", None),
    "integration": (
        "integration status and selections",
        "system_get kind=integration",
        "integration",
    ),
    "backend": ("backend selection and configured model", "system_get kind=backend", "backend"),
    "model": ("exact eligible models", "system_list kind=model", None),
    "workspace": ("session-scoped workspace", "system_get kind=workspace", "workspace"),
    "project": ("scoped project and feature switches", "system_get kind=project", "project"),
    "board": ("current project board", "project_board_inspect", None),
    "openspec": ("project OpenSpec availability", "system_get kind=project", "project"),
    "session": (
        "current session settings",
        "system_get kind=session id=current",
        "session",
    ),
    "memory": ("memory recall, scopes and stored entries", "system_describe kind=memory", None),
    "memory-stats": (
        "aggregate memory statistics",
        "system_get kind=memory-stats id=current",
        None,
    ),
    "plan-review": (
        "plan review and decisions are reserved for the bound human",
        "WebUI Change plans",
        None,
    ),
    "credentials": ("credential values and references are restricted", None, None),
    "logs": ("logs and raw provider diagnostics are restricted", None, None),
    "transcripts": ("conversation transcripts are outside system inspection", None, None),
}


def _fields(properties: dict, prefix: str) -> set[str]:
    fields = set()
    for name, schema in properties.items():
        path = f"{prefix}.{name}"
        fields.add(path)
        fields.update(_fields(schema.get("properties", {}), path))
        fields.update(_fields(schema.get("items", {}).get("properties", {}), f"{path}[]"))
    return fields


def _system_tool_specs():
    store = InMemorySessionStore()
    agent = AgentConfig("catalog", "Catalog")
    suite = SystemToolSuite(
        SystemInspectionReader(store, InspectionScope(agent.id)),
        SystemCatalogReader(
            backends={}, configs={}, catalog_backend_ids=set(), capabilities=(), agent=agent
        ),
        turn=(Session("catalog"), agent, TurnToolSelection()),
    )
    return tuple(tool.spec for tool in suite.tools())


def _tool_inventory(root: Path) -> set[str]:
    store = InMemorySessionStore()
    agent = AgentConfig("catalog", "Catalog")
    registry = build_tools(
        SimpleNamespace(capabilities=SimpleNamespace(tool_mode=ToolMode.client)),
        root,
        exec_enabled=True,
        edit_enabled=True,
        write_enabled=True,
    )
    suite = SystemToolSuite(
        SystemInspectionReader(store, InspectionScope(agent.id)),
        SystemCatalogReader(
            backends={}, configs={}, catalog_backend_ids=set(), capabilities=(), agent=agent
        ),
        turn=(Session("catalog"), agent, TurnToolSelection()),
    )
    board = project_board_tools(store, "workspace", "project", None)
    integrations = [
        tool
        for definition in BUILTIN_INTEGRATIONS
        for tool in definition.tools(definition.default_endpoint, "catalog-placeholder")
    ]
    return {
        ASK_USER_TOOL_SPEC.name,
        LoadSkillTool.spec.name,
        SubmitChangePlanTool.spec.name,
        DelegateTask((), None).spec.name,
        FinishAssignment.spec.name,
        YieldAssignment(None).spec.name,
        *(tool.spec.name for tool in (*board, *suite.tools())),
        *(entry.tool.spec.name for entry in integrations),
        *(spec.name for spec in registry.specs()),
        *(tool.value for tool in MemoryToolName),
    }


def inventory(spec: dict, schema_dir: Path, root: Path) -> dict[str, set[str]]:
    operations = {
        operation["operationId"]
        for item in spec["paths"].values()
        for operation in item.values()
        if isinstance(operation, dict) and "operationId" in operation
    }
    fields = set()
    for name in RESOURCE_SCHEMAS:
        schema_path = schema_dir / f"{name}.json"
        component = "".join(part.title() for part in name.split("_"))
        if schema_path.exists():
            schema = json.loads(schema_path.read_text())
            fields.update(_fields(schema.get("properties", {}), name))
        openapi = spec["components"]["schemas"].get(component, {})
        fields.update(_fields(openapi.get("properties", {}), name))
    options = {".".join(path) for path in supported_option_paths({"backends": []})}
    for kind in supported_backend_kinds():
        options.update(
            ".".join(path)
            for path in supported_option_paths({"backends": [{"id": kind, "kind": kind}]})
            if path[0] == "backends"
        )
    capabilities = set(
        spec["components"]["schemas"]["Info"]["properties"]["capabilities"]["items"]["enum"]
    )
    return {
        "operation": operations,
        "field": fields,
        "option": options,
        "capability": capabilities,
        "tool": _tool_inventory(root),
    }


def validate_policy(actual: dict[str, set[str]], policy: dict) -> list[str]:
    errors = []
    for kind, names in actual.items():
        groups = policy.get(kind, [])
        counts = Counter(name for group in groups for name in group["entries"])
        errors.extend(
            f"system catalog {kind} missing policy: {name}"
            for name in sorted(names - counts.keys())
        )
        errors.extend(
            f"system catalog {kind} stale policy: {name}" for name in sorted(counts.keys() - names)
        )
        errors.extend(
            f"system catalog {kind} duplicate policy: {name}"
            for name, count in counts.items()
            if count > 1
        )
        for group in groups:
            if not group["inspection"] or not group["proposal"]:
                errors.append(f"system catalog {kind} missing classification: {group['entries']}")
    return errors


def load_policy() -> dict:
    return json.loads(POLICY_PATH.read_text())


def validate_tool_surface(
    specs,
    description: dict,
    sections: set[str] | None = None,
) -> list[str]:
    """Compare registry kinds and operations with description and tool schemas."""

    errors: list[str] = []
    entities = set(description.get("entities", {}))
    areas = set(description.get("areas", {}))
    described = entities | areas
    part_ids = {part.id for part in PARTS}
    for kind in sorted(part_ids - described):
        errors.append(f"system catalog kind missing description: {kind}")
    for kind in sorted(described - part_ids):
        errors.append(f"system catalog description kind missing from catalog: {kind}")
    entity_parts = {part.id for part in PARTS if part.entity}
    for kind in sorted(entity_parts - entities):
        errors.append(f"system catalog entity kind missing from OpenAPI entities: {kind}")
    for kind in sorted(entities - entity_parts):
        errors.append(f"system catalog OpenAPI entity missing from registry: {kind}")
    config_part = next((part for part in PARTS if part.id == "config"), None)
    if config_part is None or not {"describe", "list"} <= set(config_part.operations):
        errors.append("system catalog config kind requires describe and list operations")
    elif not any(spec.name == "section" for spec in config_part.filter_specs("list")):
        errors.append("system catalog config kind requires the section list filter")
    if sections is not None:
        known = {
            row["path"][0]
            for row in description.get("settings", ())
            if isinstance(row, dict) and row.get("path")
        }
        for section in sorted(sections - known):
            errors.append(
                f"system catalog configuration section missing from description: {section}"
            )

    by_name = {spec.name: spec for spec in specs}
    for tool_name, operation in TOOL_OPERATION.items():
        spec = by_name.get(tool_name)
        if spec is None:
            errors.append(f"system catalog tool missing registered tool: {tool_name}")
            continue
        raw = spec.parameters.get("properties", {}).get("kind", {}).get("enum")
        advertised = set(raw) if isinstance(raw, list) else set()
        expected = set(kinds_for(operation))
        for kind in sorted(expected - advertised):
            errors.append(f"system catalog tool kind missing from {tool_name}: {kind}")
        for kind in sorted(advertised - expected):
            errors.append(f"system catalog tool kind not in registry for {tool_name}: {kind}")
    return errors


def entry_policies(kind: str, policy: dict) -> dict[str, dict]:
    return {
        entry: {"inspection": group["inspection"], "proposal": group["proposal"]}
        for group in policy[kind]
        for entry in group["entries"]
    }
