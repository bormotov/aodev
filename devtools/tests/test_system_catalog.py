import json
from dataclasses import replace

from aodev_devtools import API_DIR, OPENAPI_PATH, ROOT, _description_document, _load_yaml
from aodev_devtools.system_catalog import (
    _system_tool_specs,
    inventory,
    load_policy,
    validate_policy,
    validate_tool_surface,
)
from aodev_server.config_validation import supported_option_paths


def test_catalog_requires_explicit_current_policies():
    actual = inventory(_load_yaml(OPENAPI_PATH), API_DIR / "schemas", ROOT)
    policy = load_policy()
    assert validate_policy(actual, policy) == []

    actual["operation"].add("unknownOperation")
    actual["field"].add("agent.unclassified")
    actual["option"].remove("server.web_palette")
    assert validate_policy(actual, policy) == [
        "system catalog operation missing policy: unknownOperation",
        "system catalog field missing policy: agent.unclassified",
        "system catalog option stale policy: server.web_palette",
    ]


def test_tool_surface_compares_registry_kinds_with_description_and_tool_enums():
    specs = _system_tool_specs()
    description = _description_document()
    sections = {path[0] for path in supported_option_paths({"backends": []})}
    assert validate_tool_surface(specs, description, sections) == []

    list_spec = next(spec for spec in specs if spec.name == "system_list")
    parameters = json.loads(json.dumps(list_spec.parameters))
    parameters["properties"]["kind"]["enum"].append("phantom")
    drifted = [
        replace(spec, parameters=parameters) if spec.name == "system_list" else spec
        for spec in specs
    ]
    errors = validate_tool_surface(drifted, description, sections)
    assert "system catalog tool kind not in registry for system_list: phantom" in errors
