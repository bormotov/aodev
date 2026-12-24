"""Skill HTTP resource behavior using the actual application and store."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import httpx
import jsonschema
import pytest
from aodev_core.domain import Agent, SkillContext
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_server.skill_discovery import DiskSkillMetadata, build_disk_skill_catalog
from aodev_store import InMemorySessionStore, SqliteSessionStore
from referencing import Registry, Resource
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app, _settings

SCHEMAS = Path(__file__).resolve().parents[4] / "api" / "schemas"
MERGE = {"content-type": "application/merge-patch+json"}


def checked(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    registry = Registry().with_resources(
        (data["$id"], Resource.from_contents(data))
        for data in (json.loads(path.read_text()) for path in SCHEMAS.glob("*.json"))
    )
    data = response.json()
    jsonschema.validate(
        data, json.loads((SCHEMAS / f"{schema}.json").read_text()), registry=registry
    )
    return data


@pytest.fixture(params=["memory", "sqlite"])
def skill_client(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[TestClient]:
    store = (
        InMemorySessionStore() if request.param == "memory" else SqliteSessionStore(tmp_path / "db")
    )
    with TestClient(_build_app(store=store, backends={"stub": FakeBackend()})) as client:
        yield client


def create(client: TestClient, name: str = "Python") -> dict:
    return checked(
        client.post(
            "/v1/skills", json={"name": name, "description": "When editing", "body": "body"}
        ),
        201,
        "skill",
    )


def test_skill_http_lifecycle_and_errors(skill_client: TestClient) -> None:
    client = skill_client
    assert "skills" in client.get("/v1/info").json()["capabilities"]
    first = create(client, "\t\n\xa0Python\x1c")
    assert first["name"] == "Python"
    assert UUID(first["id"]).version == 4
    path = f"/v1/skills/{first['id']}"
    assert checked(client.get(path), 200, "skill") == first
    other = create(client, "python")
    conflict = checked(
        client.patch(
            f"/v1/skills/{other['id']}", json={"name": "Python", "body": "changed"}, headers=MERGE
        ),
        409,
        "problem",
    )
    assert conflict["code"] == "skill_name_conflict"
    assert client.get(f"/v1/skills/{other['id']}").json() == other
    assert (
        checked(
            client.post("/v1/skills", json={"name": "Python", "description": "Use", "body": ""}),
            409,
            "problem",
        )["code"]
        == "skill_name_conflict"
    )
    for payload in (
        {"body": None},
        {"name": " \x1c\t"},
        {"description": "\x1c"},
        {"id": "chosen"},
        {"unknown": "x"},
    ):
        assert (
            checked(client.patch(path, json=payload, headers=MERGE), 400, "problem")["code"]
            == "validation_error"
        )
    for content in ("{", "[]", "null", '"text"'):
        assert (
            checked(
                client.post(
                    "/v1/skills", content=content, headers={"content-type": "application/json"}
                ),
                400,
                "problem",
            )["code"]
            == "validation_error"
        )
    for limit in (0, 201, "bad"):
        assert (
            checked(client.get("/v1/skills", params={"limit": limit}), 400, "problem")["code"]
            == "validation_error"
        )
    page = checked(client.get("/v1/skills", params={"limit": 1}), 200, "skill_page")
    assert len(page["items"]) == 1 and page["next_cursor"]
    final = checked(
        client.get("/v1/skills", params={"cursor": page["next_cursor"]}), 200, "skill_page"
    )
    assert len(final["items"]) == 1 and final["next_cursor"] is None
    updated = checked(
        client.patch(path, json={"body": "", "project_label": None}, headers=MERGE), 200, "skill"
    )
    assert updated == {**first, "body": ""}
    assert client.delete(path).status_code == 204
    for response in (
        client.get(path),
        client.patch(path, json={}, headers=MERGE),
        client.delete(path),
    ):
        assert checked(response, 404, "problem")["code"] == "skill_not_found"


def test_skill_http_authentication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SKILLS_TEST_TOKEN", "secret")
    app = _build_app(settings=_settings(auth_enabled=True, token_env="SKILLS_TEST_TOKEN"))
    with TestClient(app) as client:
        for method, path in (
            ("GET", "/v1/skills"),
            ("POST", "/v1/skills"),
            ("GET", "/v1/skills/unknown"),
            ("PATCH", "/v1/skills/unknown"),
            ("DELETE", "/v1/skills/unknown"),
        ):
            response = client.request(method, path)
            assert checked(response, 401, "problem")["code"] == "unauthorized"
            assert response.headers["www-authenticate"].lower().startswith("bearer")


def test_disk_skill_catalog_is_read_only_stable_and_paginated() -> None:
    snapshot = tuple(
        DiskSkillMetadata(
            id=f"disk-{index:024d}",
            name="Same name",
            description="metadata only",
            origin="project" if index else "workspace",
            scope_id=f"scope-{index:024d}",
            scope_label=f"scope {index}",
            source_layout="flat" if index else "package",
            file_path=f"nested/{index}.md",
        )
        for index in range(3)
    )
    with TestClient(
        _build_app(backends={"stub": FakeBackend()}, disk_skills_snapshot=snapshot)
    ) as client:
        assert "disk-skills" in client.get("/v1/info").json()["capabilities"]
        page = checked(client.get("/v1/disk-skills", params={"limit": 2}), 200, "disk_skill_page")
        assert [item["id"] for item in page["items"]] == sorted(item.id for item in snapshot[:2])
        assert all(item["name"] == "Same name" for item in page["items"])
        assert all("body" not in item for item in page["items"])
        final = checked(
            client.get("/v1/disk-skills", params={"limit": 2, "cursor": page["next_cursor"]}),
            200,
            "disk_skill_page",
        )
        assert len(final["items"]) == 1
        assert final["next_cursor"] is None
        first_name = checked(
            client.get("/v1/disk-skills", params={"sort": "name", "limit": 1}),
            200,
            "disk_skill_page",
        )
        final_name = checked(
            client.get(
                "/v1/disk-skills",
                params={"sort": "name", "limit": 2, "cursor": first_name["next_cursor"]},
            ),
            200,
            "disk_skill_page",
        )
        assert [item["id"] for item in first_name["items"] + final_name["items"]] == [
            item.id for item in snapshot
        ]
        assert final_name["next_cursor"] is None
        assert checked(
            client.get("/v1/disk-skills", params={"limit": 1, "cursor": "zzz"}),
            200,
            "disk_skill_page",
        ) == {"items": [], "next_cursor": None}
        disk_id = snapshot[0].id
        for response in (
            client.get(f"/v1/skills/{disk_id}"),
            client.patch(f"/v1/skills/{disk_id}", json={"name": "changed"}, headers=MERGE),
            client.delete(f"/v1/skills/{disk_id}"),
        ):
            assert checked(response, 404, "problem")["code"] == "skill_not_found"
        assert (
            checked(
                client.post(
                    "/v2/agents",
                    json={"name": "Catalog ID", "backend_id": "stub", "skill_ids": [disk_id]},
                ),
                404,
                "problem",
            )["code"]
            == "skill_not_found"
        )
        for limit in (0, 201, "bad"):
            assert (
                checked(client.get("/v1/disk-skills", params={"limit": limit}), 400, "problem")[
                    "code"
                ]
                == "validation_error"
            )


def test_built_in_disk_catalog_is_opt_in_and_attachable() -> None:
    builtin = DiskSkillMetadata(
        id="builtin-123",
        name="Guide",
        description="built-in definition",
        origin="built-in",
        scope_id=None,
        scope_label="Built-in",
        source_layout="flat",
        file_path="guide.md",
        skill_ref="/!/Guide",
    )
    snapshot = (builtin,)
    with TestClient(
        _build_app(
            backends={"stub": FakeBackend()},
            disk_skills_snapshot=snapshot,
        )
    ) as client:
        assert "built-in-skills" in client.get("/v1/info").json()["capabilities"]
        assert checked(client.get("/v1/disk-skills"), 200, "disk_skill_page")["items"] == []
        page = checked(
            client.get("/v1/disk-skills", params={"include_built_in": "true"}),
            200,
            "disk_skill_page",
        )
        assert page["items"][0]["origin"] == "built-in"
        assert page["items"][0]["skill_ref"] == "/!/Guide"
        problem = checked(
            client.get("/v1/disk-skills", params={"include_built_in": "maybe"}),
            400,
            "problem",
        )
        assert problem["errors"] == ["include_built_in"]
        created = checked(
            client.post(
                "/v2/agents",
                json={"name": "Built-in", "backend_id": "stub", "skill_refs": ["/!/Guide"]},
            ),
            201,
            "agent",
        )
        assert created["skill_refs"] == ["/!/Guide"]
        assert created["skill_ids"] == []


def test_built_in_restart_refresh_preserves_managed_skills_and_attachments(tmp_path: Path) -> None:
    root = tmp_path / "application"
    skill_file = root / ".agents/skills/guide.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text("---\nname: Guide\ndescription: First\n---\nFirst body", encoding="utf-8")
    db_path = tmp_path / "skills.db"
    store = SqliteSessionStore(db_path)
    with TestClient(
        _build_app(
            backends={"stub": FakeBackend()},
            store=store,
            disk_skills_snapshot=build_disk_skill_catalog(None, built_in_roots=(root,)),
            built_in_skill_roots=(root,),
        )
    ) as client:
        managed = checked(
            client.post(
                "/v1/skills",
                json={"name": "User guide", "description": "Keep me", "body": "User body"},
            ),
            201,
            "skill",
        )
        agent = checked(
            client.post(
                "/v2/agents",
                json={"name": "Guide agent", "backend_id": "stub", "skill_refs": ["/!/Guide"]},
            ),
            201,
            "agent",
        )
    asyncio.run(store.aclose())

    skill_file.write_text(
        "---\nname: Guide\ndescription: Updated\n---\nUpdated body", encoding="utf-8"
    )
    reopened = SqliteSessionStore(db_path)
    with TestClient(
        _build_app(
            backends={"stub": FakeBackend()},
            store=reopened,
            disk_skills_snapshot=build_disk_skill_catalog(None, built_in_roots=(root,)),
            built_in_skill_roots=(root,),
        )
    ) as client:
        item = checked(
            client.get("/v1/disk-skills", params={"include_built_in": "true"}),
            200,
            "disk_skill_page",
        )["items"][0]
        assert item["description"] == "Updated"
        assert checked(client.get(f"/v1/agents/{agent['id']}"), 200, "agent")["skill_refs"] == [
            "/!/Guide"
        ]
        assert (
            checked(client.get(f"/v1/skills/{managed['id']}"), 200, "skill")["body"] == "User body"
        )
    asyncio.run(reopened.aclose())


def test_empty_disk_skill_snapshot_advertises_and_returns_empty_page() -> None:
    with TestClient(_build_app(disk_skills_snapshot=())) as client:
        assert "disk-skills" in client.get("/v1/info").json()["capabilities"]
        assert checked(client.get("/v1/disk-skills"), 200, "disk_skill_page") == {
            "items": [],
            "next_cursor": None,
        }


def test_disk_skill_catalog_authentication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISK_SKILLS_TEST_TOKEN", "secret")
    app = _build_app(
        settings=_settings(auth_enabled=True, token_env="DISK_SKILLS_TEST_TOKEN", token="secret"),
        disk_skills_snapshot=(),
    )
    with TestClient(app) as client:
        response = client.get("/v1/disk-skills")
        assert checked(response, 401, "problem")["code"] == "unauthorized"
        assert response.headers["www-authenticate"].lower().startswith("bearer")


def test_agent_skill_validation_and_live_session_values(skill_client: TestClient) -> None:
    client = skill_client
    first, second = create(client), create(client, "Other")
    agent = checked(
        client.post(
            "/v2/agents",
            json={"name": "Agent", "backend_id": "stub", "skill_ids": [first["id"], second["id"]]},
        ),
        201,
        "agent",
    )
    path = f"/v1/agents/{agent['id']}"
    session = checked(client.post("/v1/sessions", json={"agent_id": agent["id"]}), 201, "session")
    assert session["agent"]["skills"] == [
        {key: value for key, value in skill.items() if key != "skill_ref"}
        for skill in (first, second)
    ]
    assert (
        checked(client.delete(f"/v1/skills/{first['id']}"), 409, "problem")["code"]
        == "skill_in_use"
    )
    for ids, status, code in (
        (None, 400, "validation_error"),
        ([first["id"]] * 2, 400, "validation_error"),
        (["unknown"], 404, "skill_not_found"),
    ):
        assert (
            checked(
                client.patch(
                    path.replace("/v1/", "/v2/", 1),
                    json={"name": "Changed", "skill_ids": ids},
                    headers=MERGE,
                ),
                status,
                "problem",
            )["code"]
            == code
        )
        assert client.get(path).json() == agent
        assert (
            checked(
                client.post(
                    "/v2/agents", json={"name": "New", "backend_id": "stub", "skill_ids": ids}
                ),
                status,
                "problem",
            )["code"]
            == code
        )
    changed = checked(
        client.patch(f"/v1/skills/{first['id']}", json={"body": "new"}, headers=MERGE), 200, "skill"
    )
    refreshed = checked(client.get(f"/v1/sessions/{session['id']}"), 200, "session")
    assert refreshed["agent"]["skills"] == [
        {key: value for key, value in skill.items() if key != "skill_ref"}
        for skill in (changed, second)
    ]
    newer = checked(client.post("/v1/sessions", json={"agent_id": agent["id"]}), 201, "session")
    assert newer["agent"]["skills"] == [
        {key: value for key, value in skill.items() if key != "skill_ref"}
        for skill in (changed, second)
    ]
    assert (
        checked(client.patch(path.replace("/v1/", "/v2/", 1), json={}, headers=MERGE), 200, "agent")
        == agent
    )
    detached = checked(
        client.patch(path.replace("/v1/", "/v2/", 1), json={"skill_ids": []}, headers=MERGE),
        200,
        "agent",
    )
    assert detached["skill_ids"] == []
    fetched = checked(client.get(f"/v1/sessions/{session['id']}"), 200, "session")
    assert fetched["agent"]["skills"] == []
    assert client.delete(f"/v1/skills/{first['id']}").status_code == 204
    patched_session = checked(
        client.patch(f"/v1/sessions/{session['id']}", json={"title": "Named"}, headers=MERGE),
        200,
        "session",
    )
    assert patched_session["agent"]["skills"] == []
    assert (
        checked(client.post("/v1/sessions", json={"agent_id": agent["id"]}), 201, "session")[
            "agent"
        ]["skills"]
        == []
    )
    client.patch(path.replace("/v1/", "/v2/", 1), json={"skill_ids": [second["id"]]}, headers=MERGE)
    client.post(path + "/archive")
    assert (
        checked(client.delete(f"/v1/skills/{second['id']}"), 409, "problem")["code"]
        == "skill_in_use"
    )
    assert (
        checked(
            client.patch(path.replace("/v1/", "/v2/", 1), json={"skill_ids": []}, headers=MERGE),
            409,
            "problem",
        )["code"]
        == "agent_archived"
    )


def test_qualified_attachments_keep_unavailable_refs_and_validate_scope(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "app.db")
    existing = Agent("agent", "Agent").with_skill_attachments(
        (SkillAttachment(ref=SkillRef.parse("/other/missing")),)
    )
    asyncio.run(store.create_agent(existing))
    snapshot = (
        DiskSkillMetadata(
            "disk-local",
            "Guide",
            "Local",
            "workspace",
            "here",
            "Here",
            "flat",
            "guide.md",
            skill_ref="/here/Guide",
        ),
    )
    with TestClient(
        _build_app(
            store=store,
            backends={"stub": FakeBackend()},
            disk_skills_snapshot=snapshot,
            skill_context=SkillContext("here", str(workspace)),
        )
    ) as client:
        managed = create(client, "Guide")
        assert (
            checked(client.get("/v1/disk-skills"), 200, "disk_skill_page")["items"][0]["skill_ref"]
            == "/here/Guide"
        )
        path = "/v1/agents/agent"
        mixed = ["/other/missing", managed["skill_ref"], "/here/Guide"]
        agent = checked(
            client.patch(
                path.replace("/v1/", "/v2/", 1), json={"skill_refs": mixed}, headers=MERGE
            ),
            200,
            "agent",
        )
        assert agent["skill_refs"] == mixed
        assert agent["skill_ids"] == [managed["id"]]
        error = client.patch(
            path.replace("/v1/", "/v2/", 1),
            json={"workspace_id": "here", "name": "New"},
            headers=MERGE,
        )
        assert checked(error, 400, "problem")["code"] == "validation_error"
        assert client.get(path).json() == agent
        error = client.patch(
            path.replace("/v1/", "/v2/", 1), json={"skill_refs": ["/*/Guide"]}, headers=MERGE
        )
        assert checked(error, 400, "problem")["code"] == "validation_error"

        scoped = checked(
            client.patch(
                path.replace("/v1/", "/v2/", 1),
                json={"workspace_id": "here", "skill_refs": mixed[1:]},
                headers=MERGE,
            ),
            200,
            "agent",
        )
        assert scoped["skill_refs"] == mixed[1:]
        legacy = checked(
            client.patch(
                path.replace("/v1/", "/v2/", 1), json={"skill_ids": [managed["id"]]}, headers=MERGE
            ),
            200,
            "agent",
        )
        assert legacy == scoped
        cleared = checked(
            client.patch(path.replace("/v1/", "/v2/", 1), json={"skill_ids": []}, headers=MERGE),
            200,
            "agent",
        )
        assert cleared["skill_refs"] == ["/here/Guide"]

        client.post(path + "/archive")
        archived = client.patch(
            path.replace("/v1/", "/v2/", 1), json={"skill_refs": []}, headers=MERGE
        )
        assert checked(archived, 409, "problem")["code"] == "agent_archived"


def test_project_skill_attachments_follow_agent_workspace_scope(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    snapshot = tuple(
        DiskSkillMetadata(
            id=f"disk-{scope}",
            name="Guide",
            description=scope,
            origin="project",
            scope_id=scope,
            scope_label="project",
            source_layout="flat",
            file_path="guide.md",
            skill_ref=f"/{owner}/{scope}/Guide",
        )
        for owner, scope in (("here", "project-a"), ("elsewhere", "project-b"))
    )
    store = InMemorySessionStore()
    with TestClient(
        _build_app(
            store=store,
            backends={"stub": FakeBackend()},
            disk_skills_snapshot=snapshot,
            skill_context=SkillContext("here", str(workspace)),
        )
    ) as client:
        local = client.post(
            "/v2/agents",
            json={
                "name": "Local",
                "backend_id": "stub",
                "workspace_id": "here",
                "skill_refs": ["/here/project-a/Guide"],
            },
        )
        assert local.status_code == 201, local.text
        rejected = client.post(
            "/v2/agents",
            json={
                "name": "Wrong scope",
                "backend_id": "stub",
                "workspace_id": "here",
                "skill_refs": ["/elsewhere/project-b/Guide"],
            },
        )
        assert rejected.status_code == 400
        assert rejected.json()["code"] == "validation_error"
        global_agent = client.post(
            "/v2/agents",
            json={
                "name": "Global",
                "backend_id": "stub",
                "skill_refs": [
                    "/here/project-a/Guide",
                    "/elsewhere/project-b/Guide",
                ],
            },
        )
        assert global_agent.status_code == 201, global_agent.text
        assert global_agent.json()["skill_refs"] == [
            "/here/project-a/Guide",
            "/elsewhere/project-b/Guide",
        ]


def test_legacy_skill_ref_round_trips(skill_client: TestClient) -> None:
    managed = create(skill_client, "Guide")
    agent = checked(
        skill_client.post(
            "/v2/agents",
            json={"name": "Legacy", "backend_id": "stub", "skill_ids": [managed["id"]]},
        ),
        201,
        "agent",
    )
    assert agent["skill_refs"] == [f"/*/Guide~{managed['id']}"]
    response = skill_client.patch(
        f"/v2/agents/{agent['id']}", json={"skill_refs": agent["skill_refs"]}, headers=MERGE
    )
    assert checked(response, 200, "agent") == agent
