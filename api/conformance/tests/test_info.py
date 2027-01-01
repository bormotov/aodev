"""Conformance tests for `getInfo` and capabilities."""

from __future__ import annotations

import os

import jsonschema
import pytest

CORE_CAPABILITIES = {"sessions", "turns", "backends"}


def _get_info(base_url: str) -> dict:
    import httpx

    response = httpx.get(f"{base_url}/info", timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def test_info_returns_version_implementation_capabilities(base_url: str) -> None:
    """GET /v1/info returns version, implementation and capabilities."""
    body = _get_info(base_url)

    assert "version" in body
    assert isinstance(body["version"], str)
    assert body["version"]

    assert "implementation" in body
    assert isinstance(body["implementation"], str)
    assert body["implementation"]

    assert "capabilities" in body
    assert isinstance(body["capabilities"], list)


def test_info_capabilities_are_valid(base_url: str) -> None:
    """Capabilities are drawn from the known set."""
    body = _get_info(base_url)

    known = {
        "sessions",
        "turns",
        "turn-events-resume",
        "backends",
        "system-inventory",
        "system-configuration",
        "system-configuration-write",
        "agents",
        "agent-roles",
        "session-roles",
        "agent-scope",
        "agent-system-information",
        "agent-memory-tools",
        "agent-memory-save-events",
        "skills",
        "backend-model-catalog",
        "disk-skills",
        "built-in-skills",
        "skill-references",
        "catalog-name-sort",
        "skill-installation",
        "projects",
        "session-project-move",
        "project-kanban-board",
        "project-board-edit-approval",
        "project-board-runs",
        "project-board-session-summaries",
        "task-session-links",
        "task-result-history",
        "task-run-skill",
        "task-relations",
        "task-artifact-references",
        "scenario-runs-ideas",
        "scenario-runs-review",
        "scenario-runs-debate",
        "session-panel",
        "session-backend-errors",
        "openspec",
        "openspec-artifact-references",
        "project-skill-catalog",
        "openrouter-backend",
        "integrations",
        "mcp-integrations",
        "memory",
        "memory-scope-filter",
        "memory-write-v2",
        "memory-permissions-v2",
        "stream-repetition-detection",
        "user-input",
        "tool-approvals",
        "change-plans",
        "change-plan-review",
        "tool-call-labels",
        "session-commands",
        "session-branching",
        "subagent-delegation",
        "multi-agent-chats",
        "group-chat-mentions",
    }
    for cap in body["capabilities"]:
        assert cap in known, f"unknown capability {cap!r}"
    if "project-board-edit-approval" in body["capabilities"]:
        assert {"project-kanban-board", "tool-approvals"} <= set(body["capabilities"])
    if "task-session-links" in body["capabilities"]:
        assert {"projects", "project-kanban-board"} <= set(body["capabilities"])
    if "task-result-history" in body["capabilities"]:
        assert "project-kanban-board" in body["capabilities"]
    if "project-board-session-summaries" in body["capabilities"]:
        assert {"project-board-runs", "project-kanban-board"} <= set(body["capabilities"])
    if "openspec-artifact-references" in body["capabilities"]:
        assert "openspec" in body["capabilities"]


def test_core_capabilities_are_mandatory(base_url: str) -> None:
    """Core capabilities are mandatory per the contract."""
    body = _get_info(base_url)

    missing = CORE_CAPABILITIES - set(body["capabilities"])
    assert not missing, f"missing core capabilities: {sorted(missing)}"


def test_info_response_validates_against_schema(base_url: str) -> None:
    """The info response validates against the info schema."""
    import json
    import pathlib

    body = _get_info(base_url)

    schema_path = pathlib.Path(__file__).parent.parent.parent / "schemas" / "info.json"
    if not schema_path.exists():
        pytest.skip("info schema not yet defined under api/schemas/")
    with open(schema_path) as fh:
        schema = json.load(fh)
    jsonschema.validate(body, schema)


def test_memory_permissions_v2_discovery(base_url: str) -> None:
    capabilities = set(_get_info(base_url)["capabilities"])
    if os.getenv("CONFORMANCE_REQUIRE_MEMORY_PERMISSIONS_V2") == "1":
        assert "memory-permissions-v2" in capabilities
    elif "memory-permissions-v2" not in capabilities:
        pytest.skip("implementation does not advertise memory-permissions-v2")
    assert {"agents", "agent-memory-tools"} <= capabilities
