import json
import re
from pathlib import Path

from aodev_server.api.models.system_config import SystemConfig, SystemConfigOption
from aodev_server.system_description import (
    BACKEND_SETTINGS,
    ENTITIES,
    SETTINGS,
    configuration_rows,
)
from aodev_server.system_info import InspectionScope

ROOT = Path(__file__).resolve().parents[4]


def test_installed_descriptions_cover_shipped_schemas_and_settings():
    assert {"agent", "session", "project", "skill", "integration", "backend"} <= set(ENTITIES)
    agent = ENTITIES["agent"]
    schema = json.loads((ROOT / "api" / "schemas" / "agent.json").read_text())
    assert tuple(field["name"] for field in agent.fields) == tuple(schema["properties"])
    for field in agent.fields:
        assert field["required"] is (field["name"] in set(schema.get("required", ())))
    assert agent.relationships
    assert any("backend" in relationship.lower() for relationship in agent.relationships)

    setting_paths = {setting.path for setting in SETTINGS}
    assert ("server", "host") in setting_paths
    assert ("workspace", "root") in setting_paths
    assert any(setting.path[-1] == "base_url" for setting in BACKEND_SETTINGS)


def test_description_locations_match_webui_routes_and_editors():
    routes = (ROOT / "web" / "src" / "app" / "routes.ts").read_text()
    for route in ("#/agents", "#/skills", "#/projects", "#/integrations"):
        assert f'"{route}"' in routes
    assert 'path === "/system"' in routes

    editors = set(
        re.findall(
            r'^\s*"([a-z_.]+)":\s*\{',
            (ROOT / "web" / "src" / "features" / "system" / "ConfigurationSection.tsx").read_text(),
            flags=re.MULTILINE,
        )
    )
    for setting in SETTINGS:
        assert setting.ui["editable"] is (".".join(setting.path) in editors), setting.path
    for setting in BACKEND_SETTINGS:
        assert setting.ui["editable"] is (f"backends.{setting.path[-1]}" in editors), setting.path


def test_effective_configuration_is_scoped_to_the_session_workspace(tmp_path):
    one = tmp_path / "one"
    two = tmp_path / "two"
    scope = InspectionScope(
        agent_id="agent",
        workspace_id="w1",
        workspace_root=one,
        project_id="p1",
        project_root=one / "p",
    )
    snapshot = SystemConfig(
        managed_path=str(tmp_path / "aodev.toml"),
        options=[
            SystemConfigOption(key=["workspace", "root"], value=str(one), source="managed"),
            SystemConfigOption(
                key=["disk_skills", "workspace_roots"],
                value=[str(one), str(two)],
                source="managed",
            ),
            SystemConfigOption(
                key=["disk_skills", "project_roots"],
                value=[str(one / "p"), str(two / "q")],
                source="managed",
            ),
            SystemConfigOption(key=["server", "host"], value="127.0.0.1", source="default"),
            SystemConfigOption(
                key=["memory", "path"],
                value=str(tmp_path / "memory.db"),
                source="config:/private/absolute/aodev.toml",
            ),
        ],
    )

    rows = {row.path: row for row in configuration_rows(snapshot, scope)}
    assert rows[("workspace", "root")].value == str(one)
    assert rows[("disk_skills", "workspace_roots")].value == [str(one)]
    assert rows[("disk_skills", "project_roots")].value == [str(one / "p")]
    assert rows[("server", "host")].value == "127.0.0.1"
    assert rows[("memory", "path")].source == "config"
    assert rows[("workspace", "root")].location["route"] == "#/system#workspace"
    assert rows[("workspace", "root")].editable is True

    foreign = configuration_rows(
        snapshot,
        InspectionScope(agent_id="agent", workspace_id="w2", workspace_root=two),
    )
    rows = {row.path: row for row in foreign}
    assert rows[("workspace", "root")].value is None
    assert rows[("disk_skills", "workspace_roots")].value == [str(two)]
    assert rows[("disk_skills", "project_roots")].value == [str(two / "q")]
