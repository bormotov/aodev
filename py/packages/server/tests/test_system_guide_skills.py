import json
import re
from pathlib import Path

import pytest
from aodev_core.domain import (
    AgentConfig,
    MemoryContext,
    MemoryPermission,
    Session,
    ToolMode,
)
from aodev_core.memory import MemoryService
from aodev_core.memory_tools import session_memory_tools
from aodev_core.tools import LoadSkillTool
from aodev_server.change_plan_tools import SubmitChangePlanTool
from aodev_server.managed_config import config_options, resolve_configuration
from aodev_server.skill_discovery import build_disk_skill_catalog, discover_built_in_skills
from aodev_server.system_description import SETTINGS
from aodev_server.system_info import InspectionScope, SystemCatalogReader, SystemInspectionReader
from aodev_server.system_parts import PARTS
from aodev_server.system_tools import SystemToolSuite, TurnToolSelection
from aodev_store.memory_sqlite import SqliteMemoryStore
from aodev_store.sessions import InMemorySessionStore

ROOT = Path(__file__).resolve().parents[4]
GUIDE_NAMES = (
    "understanding-aodev",
    "configuring-agents-and-skills",
    "working-with-projects-and-workspaces",
    "configuring-memory",
    "configuring-integrations-and-capabilities",
)


@pytest.fixture
def configuration(tmp_path):
    # The workspace root is an optional file setting with no default value.
    path = tmp_path / "test.toml"
    path.write_text(f"[workspace]\nroot = {json.dumps(str(tmp_path))}\n", encoding="utf-8")
    return resolve_configuration(config_paths=(path,), cwd=tmp_path, environ={}, data_dir=tmp_path)


@pytest.fixture
def guides(configuration):
    roots = tuple(map(Path, configuration.get("disk_skills", "built_in_roots")))
    catalog = build_disk_skill_catalog(None, built_in_roots=roots)
    by_ref = {entry.skill_ref: entry for entry in catalog if entry.origin == "built-in"}
    installed = {
        candidate.skill.id: candidate.skill for candidate in discover_built_in_skills(roots)
    }
    result = []
    for name in GUIDE_NAMES:
        ref = f"/!/{name}"
        assert ref in by_ref, f"{ref} is missing from default built-in discovery"
        guide = installed[by_ref[ref].id]
        assert guide.description.startswith("Load when "), f"{name} needs a load condition"
        assert guide.body.strip(), f"{name} has an empty body"
        result.append(guide)
    return result


def _web_paths():
    src = ROOT / "web/src"
    strings = (src / "strings.ts").read_text(encoding="utf-8")
    labels = dict(re.findall(r'^  (\w+): "([^"\n]+)",$', strings, re.MULTILINE))
    routes = (src / "app/routes.ts").read_text(encoding="utf-8")

    # The keys below bind a page or grouped control to the component that renders it.
    # Resolve the displayed names from strings.ts so renames invalidate old guide text.
    pages = {
        "agents": (
            ("features/agents/Agents.tsx",),
            "agents",
            (
                ("agentScope", "workspaceScope"),
                ("backend",),
                ("agentModel",),
                ("agentModel", "backendDefaultModel"),
                ("agentSkills",),
                ("agentSystemInformation",),
                ("agentMemoryTools", "memoryReadTool"),
                ("agentIntegrations",),
            ),
        ),
        "new": (("features/sessions/NewChat.tsx",), "newChat", (("project",),)),
        "projects": (
            ("features/projects/Projects.tsx", "features/projects/ProjectForm.tsx"),
            "projects",
            (("projectDirectory",),),
        ),
        "skills": (("features/skills/Skills.tsx",), "skills", ()),
        "system": (
            (
                "app/Shell.tsx",
                "features/system/System.tsx",
                "features/integrations/Integrations.tsx",
            ),
            "system",
            (
                ("workspaceTab",),
                ("backendsTab",),
                ("memory",),
                ("integrations", "integrationEndpoint"),
                ("integrations", "integrationApiKey"),
                ("integrations", "integrationSkill"),
            ),
        ),
    }
    paths = set()
    for route, (files, page_key, controls) in pages.items():
        if f'name: "{route}"' not in routes or page_key not in labels:
            continue
        source = "\n".join((src / file).read_text(encoding="utf-8") for file in files)
        used = set(re.findall(r"\bui\.(\w+)\b", source)) & labels.keys()
        for keys in ((), *controls):
            path = (page_key, *keys)
            if set(path) <= used:
                paths.add(" → ".join(labels[key] for key in path))
    return paths


@pytest.fixture
def references(configuration, tmp_path):
    config_paths = dict(config_options(configuration.values))
    settings = {".".join(item.path) for item in SETTINGS if item.path in config_paths}
    agent_patch = json.loads((ROOT / "api/schemas/agent_patch.json").read_text(encoding="utf-8"))
    settings.update(f"agent.{field}" for field in agent_patch["properties"])

    agent = AgentConfig(id="guide-check", name="Guide check")
    suite = SystemToolSuite(
        SystemInspectionReader(InMemorySessionStore(), InspectionScope(agent.id)),
        SystemCatalogReader(
            backends={}, configs={}, catalog_backend_ids=set(), capabilities=(), agent=agent
        ),
        turn=(Session("guide-check"), agent, TurnToolSelection()),
    )
    memory = session_memory_tools(
        tuple(MemoryPermission),
        MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
        Session("guide-check"),
        MemoryContext(),
        ToolMode.client,
    )
    return {
        "setting": settings,
        "section": _web_paths(),
        "kind": {part.id for part in PARTS} | {alias for part in PARTS for alias in part.aliases},
        "tool": {LoadSkillTool.spec.name, SubmitChangePlanTool.spec.name}
        | {tool.spec.name for tool in suite.tools()}
        | {spec.name for spec in memory.specs()},
    }


def _check_references(guide_name, prose, references):
    # Inline code in these guides identifies a dotted setting, displayed UI
    # path, or tool identifier. Check exact names, including the UI parent path.
    categories = set()
    for reference in re.findall(r"`([^`\n]+)`", prose):
        if "." in reference:
            category = "setting"
        elif reference in references["kind"]:
            category = "kind"
        elif re.fullmatch(r"[a-z][a-z0-9_]*", reference):
            category = "tool"
        else:
            category = "section"
        assert reference in references[category], (
            f"{guide_name}: unknown {category} reference {reference!r}"
        )
        categories.add(category)
    return categories


def test_shipped_system_guides_cite_existing_references(guides, references):
    categories = set()
    for guide in guides:
        found = _check_references(guide.name, f"{guide.description}\n{guide.body}", references)
        assert "tool" in found, f"{guide.name} should point to a tool"
        categories.update(found)
    assert categories == references.keys()


def test_configuring_memory_guide_covers_permissions_digest_and_saves(guides):
    guide = next(item for item in guides if item.name == "configuring-memory")
    assert "automatic recall" in guide.description
    assert "event saving" in guide.description
    for expected in (
        "`memory_read`",
        "`memory_list`",
        "`memory_search`",
        "`memory_add`",
        "`memory_update`",
        "`memory_delete`",
        "`memory.digest_budget_bytes`",
        "`agent.memory_save_on_events`",
        "`memory.save_on_events`",
        "`system_list`",
        "`system_get`",
        "`memory-stats`",
        "`config`",
        "selecting read never grants writes",
        "independent",
        "read-only agent skips saves",
        "unconfigured startup default is enabled",
        "null inherits",
        "explicit false overrides",
        "durable memory",
        "tool-capable backend",
        "on-demand tools",
    ):
        assert expected in f"{guide.description}\n{guide.body}"


@pytest.mark.parametrize(
    ("category", "reference"),
    [
        ("setting", "memory.no_such_setting"),
        ("section", "System → No such section"),
        ("section", "Projects → Memory tools"),
        ("tool", "system_no_such_tool"),
    ],
)
def test_system_guide_check_identifies_unknown_references(guides, references, category, reference):
    guide = guides[0]
    prose = f"{guide.description}\n{guide.body}\nSee `{reference}`."
    message = f"{guide.name}: unknown {category} reference {reference!r}"
    with pytest.raises(AssertionError, match=re.escape(message)):
        _check_references(guide.name, prose, references)
