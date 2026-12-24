"""Contextual Skill catalog behavior through the application."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

from aodev_core.domain import (
    Agent,
    CompletionChunk,
    CompletionRequest,
    Done,
    Project,
    Skill,
    SkillContext,
    TextDelta,
)
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_store import InMemorySessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app, _settings
from test_http_skills import checked

CATALOG = "/v1/skill-catalog"
MERGE = {"content-type": "application/merge-patch+json"}


def write_skill(root: Path, description: str) -> None:
    directory = root / ".agents" / "skills"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "review.md").write_text(
        f"---\nname: Review\ndescription: {description}\n---\nprivate instructions\n",
        encoding="utf-8",
    )


def catalog(client: TestClient, **params: str) -> list[dict]:
    return checked(client.get(CATALOG, params=params), 200, "skill_catalog_page")["items"]


def test_catalog_workspace_gate_and_bearer(tmp_path: Path) -> None:
    with TestClient(_build_app()) as client:
        assert "project-skill-catalog" not in client.get("/v1/info").json()["capabilities"]
        assert client.get(CATALOG).status_code == 404
    with TestClient(
        _build_app(workspace_root=tmp_path, settings=_settings(auth_enabled=True, token="secret"))
    ) as client:
        response = client.get(CATALOG)
        assert checked(response, 401, "problem")["code"] == "unauthorized"
        assert response.headers["www-authenticate"].startswith("Bearer")
        response = client.get(CATALOG, headers={"authorization": "Bearer secret"})
        assert checked(response, 200, "skill_catalog_page") == {"items": [], "next_cursor": None}


def test_contextual_catalog_includes_builtins_only_on_opt_in(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    built_in_root = tmp_path / "application"
    write_skill(built_in_root, "built-in definition")
    with TestClient(
        _build_app(
            workspace_root=workspace,
            built_in_skill_roots=(built_in_root,),
        )
    ) as client:
        assert "built-in-skills" in client.get("/v1/info").json()["capabilities"]
        assert all(item["origin"] != "built-in" for item in catalog(client))
        builtin = [
            item
            for item in catalog(client, include_built_in="true")
            if item["origin"] == "built-in"
        ]
        assert len(builtin) == 1
        assert builtin[0]["name"] == "Review"
        assert builtin[0]["scope_label"] == "Built-in"
        assert "scope_id" not in builtin[0]
        assert builtin[0]["skill_ref"] == "/!/Review"


def test_catalog_live_scopes_selectors_and_pages(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    first_dir = workspace / "first"
    second_dir = workspace / "second"
    write_skill(workspace, "workspace definition")
    write_skill(first_dir, "first definition")
    write_skill(second_dir, "second definition")
    store = InMemorySessionStore()

    async def seed() -> None:
        await store.create_managed_skill(Skill("managed", "Review", "global definition", "body"))
        await store.create_project(Project("first", "local", "First project", str(first_dir)))
        await store.create_project(Project("shared", "local", "Shared project", str(first_dir)))
        await store.create_project(Project("empty", "local", "Directoryless"))
        await store.create_project(Project("remote", "elsewhere", "Remote", str(second_dir)))
        await store.create_agent(Agent("global", "Global"))
        await store.create_agent(Agent("local-agent", "Local", workspace_id="local"))
        await store.create_agent(Agent("remote-agent", "Remote", workspace_id="elsewhere"))

    asyncio.run(seed())
    app = _build_app(
        store=store,
        workspace_root=workspace,
        skill_context=SkillContext("local", str(workspace)),
    )
    with TestClient(app) as client:
        entries = catalog(client)
        by_ref = {entry["skill_ref"]: entry for entry in entries}
        assert len({entry["id"] for entry in entries}) == len(by_ref) == 4
        assert entries == catalog(client)
        discovered = [entry for entry in entries if entry["origin"] != "global"]
        assert all(UUID(entry["id"]).hex == entry["id"] for entry in discovered)
        assert by_ref["/local/first/Review"]["id"] != by_ref["/local/shared/Review"]["id"]
        assert all(entry["name"] == "Review" for entry in entries)
        assert by_ref["/Review"] == {
            "id": "managed",
            "name": "Review",
            "description": "global definition",
            "origin": "global",
            "scope_label": "Global",
            "skill_ref": "/Review",
        }
        assert (
            by_ref["/local/Review"]["origin"],
            by_ref["/local/Review"]["scope_id"],
            by_ref["/local/Review"]["scope_label"],
        ) == ("workspace", "local", "workspace")
        assert (
            by_ref["/local/first/Review"]["origin"],
            by_ref["/local/first/Review"]["scope_id"],
            by_ref["/local/first/Review"]["scope_label"],
        ) == ("project", "first", "First project")

        for agent_id in ("global", "local-agent"):
            assert catalog(client, agent_id=agent_id) == entries
            assert {
                item["skill_ref"] for item in catalog(client, agent_id=agent_id, project_id="first")
            } == {
                "/Review",
                "/local/Review",
                "/local/first/Review",
            }
        assert {item["origin"] for item in catalog(client, project_id="empty")} == {
            "global",
            "workspace",
        }
        for field, invalid in (
            ("agent_id", "remote-agent"),
            ("project_id", "remote"),
            ("agent_id", "missing"),
            ("project_id", "missing"),
        ):
            error = checked(client.get(CATALOG, params={field: invalid}), 404, "problem")
            assert error["code"] == f"{field.removesuffix('_id')}_not_found"
        for field, invalid in (
            ("agent_id", ""),
            ("project_id", "bad id"),
            ("limit", "201"),
            ("cursor", "?"),
        ):
            assert checked(client.get(CATALOG, params={field: invalid}), 400, "problem")[
                "errors"
            ] == [field]

        params = {"limit": "1"}
        paged = []
        for _ in entries:
            page = checked(client.get(CATALOG, params=params), 200, "skill_catalog_page")
            assert len(page["items"]) == 1
            paged.extend(page["items"])
            if page["next_cursor"] is None:
                break
            params["cursor"] = page["next_cursor"]
        assert paged == entries and page["next_cursor"] is None

        params = {"limit": "1", "sort": "name"}
        paged = []
        for _ in entries:
            page = checked(client.get(CATALOG, params=params), 200, "skill_catalog_page")
            paged.extend(page["items"])
            if page["next_cursor"] is None:
                break
            params["cursor"] = page["next_cursor"]
        assert paged == sorted(entries, key=lambda entry: entry["id"])
        assert page["next_cursor"] is None
        assert {
            entry["skill_ref"] for entry in catalog(client, sort="name", project_id="first")
        } == {"/Review", "/local/Review", "/local/first/Review"}

        path = "/v1/workspaces/local/projects/first"
        checked(
            client.patch(path, headers=MERGE, json={"name": "Moved", "directory": "second"}),
            200,
            "project",
        )
        result = [
            item for item in catalog(client, project_id="first") if item["origin"] == "project"
        ]
        assert len(result) == 1
        assert (result[0]["scope_label"], result[0]["description"]) == (
            "Moved",
            "second definition",
        )
        (second_dir / ".agents" / "skills" / "review.md").unlink()
        assert {item["origin"] for item in catalog(client, project_id="first")} == {
            "global",
            "workspace",
        }
        assert client.delete(path).status_code == 204
        assert (
            checked(client.get(CATALOG, params={"project_id": "first"}), 404, "problem")["code"]
            == "project_not_found"
        )
        assert "first" not in {item.get("scope_id") for item in catalog(client)}


def test_agent_writes_accept_live_catalog_references(tmp_path: Path) -> None:
    class RecordingBackend(FakeBackend):
        requests: list[CompletionRequest]

        def __init__(self) -> None:
            super().__init__()
            self.requests = []

        async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
            self.requests.append(request)
            yield TextDelta("reply")
            yield Done()

    workspace = tmp_path / "workspace"
    project_root = workspace / "project"
    moved_root = workspace / "moved"
    write_skill(workspace, "workspace definition")
    write_skill(project_root, "initial definition")
    write_skill(moved_root, "moved definition")
    store = InMemorySessionStore()
    legacy_ref = SkillRef("Review", legacy=True)

    async def seed() -> None:
        await store.create_managed_skill(Skill("managed", "Review", "global definition", "body"))
        await store.create_agent(
            Agent("existing", "Existing").with_skill_attachments((SkillAttachment(ref=legacy_ref),))
        )

    asyncio.run(seed())
    backend = RecordingBackend()
    app = _build_app(
        store=store,
        backends={"stub": backend},
        workspace_root=workspace,
        skill_context=SkillContext("local", str(workspace)),
        disk_skills_snapshot=(),
    )
    with TestClient(app) as client:
        project = checked(
            client.post(
                "/v1/workspaces/local/projects", json={"name": "Project", "directory": "project"}
            ),
            201,
            "project",
        )
        selected = {
            item["origin"]: item["skill_ref"]
            for item in catalog(client, project_id=project["id"], sort="name")
        }
        agent_payload = {
            "name": "Created from catalog",
            "backend_id": "stub",
            "workspace_id": "local",
            "skill_refs": [selected["workspace"], selected["project"]],
        }
        agent = checked(client.post("/v2/agents", json=agent_payload), 201, "agent")
        assert agent["skill_refs"] == agent_payload["skill_refs"]

        existing_path = "/v1/agents/existing"
        retained = [str(legacy_ref), selected["project"]]
        patched = checked(
            client.patch(
                existing_path.replace("/v1/", "/v2/", 1),
                json={"skill_refs": retained},
                headers=MERGE,
            ),
            200,
            "agent",
        )
        assert patched["skill_refs"] == retained
        session = checked(
            client.post(
                "/v1/sessions", json={"agent_id": agent["id"], "project_id": project["id"]}
            ),
            201,
            "session",
        )

        def selected_skill() -> tuple[str, str]:
            path = f"/v1/sessions/{session['id']}/turns"
            response = client.post(path, json={"text": "hi"})
            assert response.status_code == 202, response.text
            assert (
                "event: turn.finished" in client.get(f"{path}/{response.json()['id']}/events").text
            )
            definitions = json.loads(backend.requests[-1].messages[0].text.splitlines()[-1])
            assert len(definitions) == 1
            return definitions[0]["origin"], definitions[0]["description"]

        assert selected_skill() == ("project", "initial definition")
        project_path = f"/v1/workspaces/local/projects/{project['id']}"
        checked(
            client.patch(project_path, json={"directory": "moved"}, headers=MERGE), 200, "project"
        )
        assert selected_skill() == ("project", "moved definition")
        checked(client.patch(project_path, json={"directory": None}, headers=MERGE), 200, "project")
        assert selected_skill() == ("workspace", "workspace definition")
        assert (
            checked(
                client.patch(
                    existing_path.replace("/v1/", "/v2/", 1),
                    json={"name": "Retained", "skill_refs": retained},
                    headers=MERGE,
                ),
                200,
                "agent",
            )["skill_refs"]
            == retained
        )
        assert (
            checked(
                client.post("/v2/agents", json={**agent_payload, "name": "Unavailable"}),
                404,
                "problem",
            )["code"]
            == "skill_not_found"
        )
        assert checked(client.get("/v1/disk-skills"), 200, "disk_skill_page")["items"] == []
        managed = checked(client.get("/v1/skills"), 200, "skill_page")["items"]
        assert [(item["skill_ref"], item["body"]) for item in managed] == [("/Review", "body")]
