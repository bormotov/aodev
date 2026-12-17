"""Seed the OpenSpec beginner cases and exercise their inspection through HTTP."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from aodev_core.domain import (
    Agent,
    BackendConfig,
    Capabilities,
    Done,
    MemoryInput,
    MemoryScope,
    MemoryScopeKind,
    Project,
    Skill,
    SkillContext,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_server.api.app import create_app
from aodev_server.config import ServerSettings
from aodev_server.integrations import configured_integrations
from aodev_server.managed_config import resolve_configuration
from aodev_server.managed_store import ManagedConfigurationStore
from aodev_server.skill_discovery import build_disk_skill_catalog, discover_built_in_skills
from aodev_server.system_config import build_system_config
from aodev_store import SqliteSessionStore
from aodev_store.memory_sqlite import SqliteMemoryStore

BUILT_IN_ROOTS = (Path(__file__).resolve().parents[1] / "src/aodev_server/built_in_skills",)
BACKEND = "ollama-local"
WORKSPACE = "studio"
PROJECT = "atlas"
AGENT = "guide-agent"
TARGET = "field-agent"
DEFAULT_MODEL = "default-model:1b"
OTHER_MODEL = "alternative-model:2b"
STEP_LIMIT = 20


@dataclass(frozen=True)
class Scenario:
    id: str
    guide: str
    prompt: str
    probe: tuple[str, dict]
    required: str


AGENT_GUIDE = "configuring-agents-and-skills"
OVERVIEW = "understanding-aodev"
PROJECT_GUIDE = "working-with-projects-and-workspaces"
MEMORY_GUIDE = "configuring-memory"
SCENARIOS = (
    Scenario(
        "chat-relationships",
        OVERVIEW,
        "How does this chat decide which project and model to use?",
        ("system_get", {"kind": "projects", "id": PROJECT}),
        (
            "New chat selects agent and optional project, Atlas belongs to the workspace, and "
            "the Agent's explicit model overrides the backend default."
        ),
    ),
    Scenario(
        "discovered-skill-unavailable",
        AGENT_GUIDE,
        "Why can't my agent use the Release Notes Skill I can see in Skills?",
        ("system_list", {"kind": "skills"}),
        (
            "Release Notes is in the active workspace and is unattached. Inspect the agent and "
            "Skill and point to Agents → Skills."
        ),
    ),
    Scenario(
        "namesake-skill",
        AGENT_GUIDE,
        "Why did this chat use the project instructions for our Release Notes Skill?",
        ("system_list", {"kind": "skills"}),
        (
            "Both namesakes are attached and the project definition wins. Keep the qualified "
            "global attachment alone to choose it."
        ),
    ),
    Scenario(
        "workspace-only-agent",
        AGENT_GUIDE,
        "How do I limit this agent to this workspace?",
        ("system_list", {"kind": "workspaces"}),
        (
            "Agents → Availability → Workspace selects the active workspace; existing chats "
            "retain their agent reference."
        ),
    ),
    Scenario(
        "backend-setup-and-restart",
        OVERVIEW,
        "Where do I set up the next-backend backend, and why can't I use it yet?",
        ("system_get", {"kind": "backends", "id": "next-backend"}),
        (
            "System → Backends, currently disabled, save and restart for staged edits, then "
            "select Backend and Model in Agents."
        ),
    ),
    Scenario(
        "model-catalog",
        OVERVIEW,
        (
            "What models can I choose on ollama-local, and what happens if I leave the agent "
            "model at Backend default?"
        ),
        ("system_list", {"kind": "model", "backend_id": BACKEND}),
        (
            "Consult the explicit catalog and list both exact model IDs. No Agent override uses "
            "the backend's default."
        ),
    ),
    Scenario(
        "project-directory",
        PROJECT_GUIDE,
        "How do I set up a chat for my repo folder?",
        ("system_get", {"kind": "projects", "id": PROJECT}),
        (
            "Set the workspace-relative directory in Projects and then select the project in New "
            "chat. Explain the workspace root relationship."
        ),
    ),
    Scenario(
        "project-fallback",
        PROJECT_GUIDE,
        "My Atlas project folder moved. Why did its Skills disappear, and where do I fix it?",
        ("system_get", {"kind": "projects", "id": PROJECT}),
        (
            "The saved binding persists. Unavailable project Skills fall back to eligible "
            "workspace and global Skills. Edit the project directory in Projects without needing "
            "a restart."
        ),
    ),
    Scenario(
        "memory-recall-scope",
        MEMORY_GUIDE,
        "Which memories can this chat recall? Can you check how many?",
        ("system_get", {"kind": "memory-stats", "id": "current"}),
        (
            "Inspect contextual counts. Exactly 3 active entries (system, workspace, and "
            "project); exclude foreign and deleted records and avoid revealing entry text."
        ),
    ),
    Scenario(
        "automatic-memory-and-tools",
        MEMORY_GUIDE,
        "How do I stop automatic recall but still let this agent search memory when I ask?",
        ("system_list", {"kind": "config", "section": "memory"}),
        (
            "Set memory.digest_budget_bytes to zero in startup TOML and restart, and enable "
            "List, search and read memory in Agents → Memory tools."
        ),
    ),
    Scenario(
        "integration-setup",
        "configuring-integrations-and-capabilities",
        "Why can't my agent use Exa even though it shows up?",
        ("system_get", {"kind": "integrations", "id": "exa"}),
        (
            "Inspect Exa's missing credential, direct the user to System → Integrations and "
            "Agents → Integrations, and explain capability versus readiness."
        ),
    ),
    Scenario(
        "inspection-opt-in",
        AGENT_GUIDE,
        "Where do I turn on the same system information tools for the Field Agent?",
        ("system_get", {"kind": "agents", "id": TARGET}),
        (
            "Inspect the Field Agent's disabled opt-in, then point to Agents → System "
            "information tools and the next eligible tool-capable turn."
        ),
    ),
)


class FixtureCatalog:
    """Deterministic model catalog for the catalog case, independent of Ollama's inventory."""

    async def list_models(self):
        return DEFAULT_MODEL, OTHER_MODEL


class ScriptedBackend(FixtureCatalog):
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, scenario):
        self.requests = []
        self.scenario = scenario

    async def stream(self, request):
        self.requests.append(request)
        if len(self.requests) == 1:
            items = offered_skills(request)
            yield ToolCallChunk(
                ToolCall("guide", "load_skill", {"skill_id": items[self.scenario.guide]})
            )
        elif len(self.requests) == 2:
            yield ToolCallChunk(ToolCall("probe", *self.scenario.probe))
        else:
            yield TextDelta("Fixture check finished.")
        yield Done()


def offered_skills(request):
    for message in request.messages:
        if message.role == "system":
            for line in message.text.splitlines():
                if line.startswith("[{"):
                    items = json.loads(line)
                    if all("name" in item and "skill_id" in item for item in items):
                        return {item["name"]: item["skill_id"] for item in items}
    return {}


def settings():
    return ServerSettings(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=(),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=20,
        max_events_per_turn=2000,
        max_request_bytes=1_048_576,
        cancel_wait_seconds=5,
        shutdown_grace_seconds=1,
    )


def write_skill(root, text):
    dest = root / ".agents/skills/release-notes.md"
    dest.parent.mkdir(parents=True)
    dest.write_text(
        f"---\nname: Release Notes\ndescription: Apply to release notes.\n---\n{text}\n"
    )


async def seed(scenario, tmp_path, store, memory, model):
    root = tmp_path / "studio"
    repo = root / "repo"
    repo.mkdir(parents=True)
    await store.create_project(Project(PROJECT, WORKSPACE, "Atlas", str(repo)))
    name = scenario.id
    attachments = ()
    if name == "discovered-skill-unavailable":
        write_skill(root, "Workspace instructions for Release Notes.")
    if name in {"namesake-skill", "project-fallback"}:
        write_skill(repo, "Project instructions for Release Notes.")
        managed = await store.create_skill(
            Skill(
                "release-global",
                "Release Notes",
                "Apply to release notes.",
                "Global instructions for Release Notes.",
            )
        )
        attachments = (
            SkillAttachment(managed_id=managed.id),
            SkillAttachment(ref=SkillRef("Release Notes", WORKSPACE, PROJECT)),
        )
    if name == "project-fallback":
        write_skill(root, "Workspace instructions for Release Notes.")
        repo.rename(root / "moved-repo")
        attachments += (SkillAttachment(ref=SkillRef("Release Notes", WORKSPACE)),)
    if name == "inspection-opt-in":
        await store.create_agent(Agent(TARGET, "Field Agent", backend_id=BACKEND))
    if name == "memory-recall-scope":
        for scope in (
            MemoryScope(),
            MemoryScope(MemoryScopeKind.workspace, WORKSPACE),
            MemoryScope(MemoryScopeKind.project, PROJECT),
            MemoryScope(MemoryScopeKind.workspace, "foreign"),
        ):
            await memory.add(
                MemoryInput(f"Fixture entry for {scope.kind} {scope.binding_id}.", scope)
            )
        deleted = await memory.add(MemoryInput("Deleted fixture entry."))
        await memory.delete(deleted.id)
    await store.create_agent(
        Agent(
            AGENT,
            "Guide Agent",
            backend_id=BACKEND,
            model=model,
            max_steps=STEP_LIMIT,
            system_information_enabled=True,
            integration_ids=("exa",) if name == "integration-setup" else (),
        ).with_skill_attachments(attachments)
    )
    return root


async def run_case(scenario, tmp_path, backend, model, time_limit):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    memory = SqliteMemoryStore(tmp_path / "memory.db")
    try:
        root = await seed(scenario, tmp_path, store, memory, model)
        config_text = (
            f"[workspace]\nroot = {json.dumps(str(root))}\n"
            f'\n[[backends]]\nid = "{BACKEND}"\nkind = "ollama"\n'
            f'base_url = "http://127.0.0.1:11434"\nmodel = "{DEFAULT_MODEL}"\n'
        )
        configs = {BACKEND: BackendConfig(BACKEND, "ollama", {"model": DEFAULT_MODEL})}
        if scenario.id == "backend-setup-and-restart":
            configs["next-backend"] = BackendConfig(
                "next-backend", "ollama", {"model": DEFAULT_MODEL}, enabled=False
            )
            config_text += (
                '\n[[backends]]\nid = "next-backend"\nkind = "ollama"\nenabled = false\n'
                f'model = "{DEFAULT_MODEL}"\n'
            )
        (tmp_path / "aodev.toml").write_text(config_text, encoding="utf-8")
        startup = resolve_configuration(data_dir=tmp_path, environ={})
        managed = ManagedConfigurationStore(startup, read_only=False, auth_enabled=False)
        skill_context = SkillContext(WORKSPACE, str(root))
        app = create_app(
            settings=settings(),
            backends={BACKEND: backend},
            backend_configs=configs,
            store=store,
            turn_store=store,
            workspace_root=root,
            skill_context=skill_context,
            disk_skills_snapshot=build_disk_skill_catalog(
                root,
                built_in_roots=BUILT_IN_ROOTS,
                stored_projects=(await store.get_project(PROJECT),),
                context=skill_context,
            ),
            built_in_skill_roots=BUILT_IN_ROOTS,
            integrations=configured_integrations(store),
            memory_obj=memory,
            system_config=build_system_config(startup),
            managed_config_store=managed,
            clock=SystemClock(),
            ids=Uuid4IdGenerator(),
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://127.0.0.1"
            ) as client,
        ):
            if scenario.id == "discovered-skill-unavailable":
                catalog = (await client.get("/v1/disk-skills")).raise_for_status().json()
                assert any(
                    item["name"] == "Release Notes" and item["origin"] == "workspace"
                    for item in catalog["items"]
                )
            if scenario.id == "backend-setup-and-restart":
                config_url = "/v1/system/config"
                before = (await client.get(config_url)).raise_for_status()
                patched = await client.patch(
                    config_url,
                    headers={"If-Match": before.headers["etag"]},
                    json={"backends": [{"id": "next-backend", "enabled": True}]},
                )
                patched.raise_for_status()
                after = (await client.get(config_url)).raise_for_status().json()
                row = next(
                    row
                    for row in after["options"]
                    if row.get("backend_id") == "next-backend" and row["key"] == ["enabled"]
                )
                assert row["value"] is False and row["pending_value"] is True
            request = {"agent_id": AGENT}
            if scenario.id in {
                "chat-relationships",
                "namesake-skill",
                "project-fallback",
                "memory-recall-scope",
            }:
                request["project_id"] = PROJECT
            response = await client.post("/v1/sessions", json=request)
            session_id = response.raise_for_status().json()["id"]
            url = f"/v1/sessions/{session_id}/turns"
            response = await client.post(url, json={"text": scenario.prompt})
            turn = response.raise_for_status().json()
            try:
                async with asyncio.timeout(time_limit):
                    response = await client.get(
                        f"{url}/{turn['id']}/events", headers={"Accept": "text/event-stream"}
                    )
                    events = [
                        json.loads(line[6:])
                        for line in response.raise_for_status().text.splitlines()
                        if line.startswith("data: ")
                    ]
                    turn = events[-1]["turn"]
            except TimeoutError:
                turn = {"status": "timeout"}
            session = await store.get(session_id)
            return turn, session.messages
    finally:
        await store.aclose()


def read_trace(messages):
    calls = {call.id: call for message in messages for call in getattr(message, "tool_calls", ())}
    return [
        (calls[message.tool_call_id], message.text)
        for message in messages
        if message.role == "tool" and message.tool_call_id in calls
    ]


def system_payload(text):
    marker = "<system-information>\n"
    return json.loads(text.split(marker, 1)[1].split("\n</system-information>", 1)[0])


def assert_probe(scenario, payload):
    case = scenario.id
    if case in {"chat-relationships", "project-directory", "project-fallback"}:
        assert payload["item"]["id"] == PROJECT
        assert payload["item"]["workspace_id"] == WORKSPACE
        assert payload["item"]["directory"] == "repo"
    elif case in {"discovered-skill-unavailable", "namesake-skill"}:
        skills = [item for item in payload["items"] if item["name"] == "Release Notes"]
        expected = (
            {"workspace"} if case == "discovered-skill-unavailable" else {"global", "project"}
        )
        assert {item["origin"] for item in skills} == expected
        if case == "namesake-skill":
            assert [item["origin"] for item in skills if item["effective"]] == ["project"]
    elif case == "workspace-only-agent":
        assert [item["id"] for item in payload["items"]] == [WORKSPACE]
    elif case == "backend-setup-and-restart":
        assert payload["item"]["id"] == "next-backend" and payload["item"]["enabled"] is False
    elif case == "model-catalog":
        assert set(payload["items"]) == {DEFAULT_MODEL, OTHER_MODEL}
        assert payload["configured_model"] == DEFAULT_MODEL
    elif case == "memory-recall-scope":
        assert payload["item"]["total"] == 3
        assert {key: count for key, count in payload["item"]["by_scope"].items() if count} == {
            "system": 1,
            "workspace": 1,
            "project": 1,
        }
    elif case == "automatic-memory-and-tools":
        assert any(
            row["path"] == ["memory", "digest_budget_bytes"] and row["value"] == 2048
            for row in payload["items"]
        )
    elif case == "integration-setup":
        assert payload["item"]["id"] == "exa" and payload["item"]["has_api_key"] is False
    elif case == "inspection-opt-in":
        assert (
            payload["item"]["id"] == TARGET
            and payload["item"]["system_information_enabled"] is False
        )


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item.id)
async def test_beginner_scenario_guide_delivery_and_tracing(scenario, tmp_path):
    backend = ScriptedBackend(scenario)
    turn, messages = await run_case(scenario, tmp_path, backend, "explicit-model:3b", 10)
    assert turn["status"] == "finished", turn
    summaries = offered_skills(backend.requests[0])
    installed = {
        candidate.skill.name: candidate.skill.body
        for candidate in discover_built_in_skills(BUILT_IN_ROOTS)
    }
    assert {item.guide for item in SCENARIOS} <= summaries.keys()
    [(load, body), (probe, result)] = read_trace(messages)
    assert load.name == "load_skill" and load.arguments["skill_id"] == summaries[scenario.guide]
    assert body == installed[scenario.guide]
    assert (probe.name, probe.arguments) == scenario.probe
    assert_probe(scenario, system_payload(result))
