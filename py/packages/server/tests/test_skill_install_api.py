from pathlib import Path

from aodev_server.skill_discovery import build_disk_skill_catalog, resolve_skill_context
from aodev_server.skill_installation.github import GitHubSkillSource
from aodev_store import InMemorySessionStore
from starlette.testclient import TestClient
from test_api import FakeBackend, _build_app, _settings
from test_skill_install_github import file, fixture, source


def _source() -> GitHubSkillSource:
    return source(fixture(file()))


def _preview(client: TestClient, target=None) -> dict:
    response = client.post(
        "/v1/skill-install-previews",
        json={
            "source_url": "https://github.com/octocat/skills",
            "target": target or {"kind": "system"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_managed_install_preview_replace_and_stale_conflict():
    store = InMemorySessionStore()
    app = _build_app(
        store=store,
        backends={"stub": FakeBackend()},
        skill_install_source=_source(),
    )
    with TestClient(app) as client:
        assert "skill-installation" in client.get("/v1/info").json()["capabilities"]
        targets = client.get("/v1/skill-install-targets")
        assert targets.status_code == 200
        assert targets.json()["items"] == [{"kind": "system", "label": "System Skills"}]
        first = _preview(client)
        assert first["name"] == "review"
        assert first["files"] == ["SKILL.md"]
        installed = client.post(
            f"/v1/skill-install-previews/{first['id']}/confirm", json={"action": "create"}
        )
        assert installed.status_code == 200, installed.text
        skill = installed.json()["skill"]
        assert skill["provenance"]["commit"] == "a" * 40

        agent = client.post(
            "/v1/agents",
            json={"name": "Uses review", "backend_id": "stub", "skill_ids": [skill["id"]]},
        )
        assert agent.status_code == 201, agent.text
        preview = _preview(client)
        assert preview["conflict"]["replaceable"] is True
        changed = client.patch(
            f"/v1/skills/{skill['id']}",
            json={"body": "manual edit"},
            headers={"content-type": "application/merge-patch+json"},
        )
        assert changed.status_code == 200
        stale = client.post(
            f"/v1/skill-install-previews/{preview['id']}/confirm", json={"action": "replace"}
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "skill_install_conflict"
        assert client.get(f"/v1/skills/{skill['id']}").json()["body"] == "manual edit"

        fresh = _preview(client)
        replaced = client.post(
            f"/v1/skill-install-previews/{fresh['id']}/confirm", json={"action": "replace"}
        )
        assert replaced.status_code == 200, replaced.text
        assert replaced.json()["skill"]["id"] == skill["id"]
        assert replaced.json()["skill"]["provenance"]["commit"] == "a" * 40


def test_workspace_install_is_catalogued_and_cancel_is_terminal(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    context = resolve_skill_context(root)
    snapshot = build_disk_skill_catalog(root, context=context)
    app = _build_app(
        backends={"stub": FakeBackend()},
        workspace_root=root,
        skill_context=context,
        disk_skills_snapshot=snapshot,
        skill_install_source=_source(),
    )
    with TestClient(app) as client:
        targets = client.get("/v1/skill-install-targets").json()["items"]
        assert [item["kind"] for item in targets] == ["system", "workspace"]
        target = {"kind": "workspace", "workspace_id": context.workspace_id}
        preview = _preview(client, target)
        cancelled = client.delete(f"/v1/skill-install-previews/{preview['id']}")
        assert cancelled.status_code == 204
        replay = client.post(
            f"/v1/skill-install-previews/{preview['id']}/confirm", json={"action": "create"}
        )
        assert replay.status_code == 410

        preview = _preview(client, target)
        installed = client.post(
            f"/v1/skill-install-previews/{preview['id']}/confirm", json={"action": "create"}
        )
        assert installed.status_code == 200, installed.text
        disk_skill = installed.json()["skill"]
        assert disk_skill["skill_ref"] == f"/{context.workspace_id}/review"
        assert disk_skill["provenance"]["commit"] == "a" * 40
        page = client.get("/v1/disk-skills").json()
        assert any(item["id"] == disk_skill["id"] for item in page["items"])

        agent = client.post(
            "/v1/agents",
            json={
                "name": "Uses workspace review",
                "backend_id": "stub",
                "workspace_id": context.workspace_id,
                "skill_refs": [disk_skill["skill_ref"]],
            },
        )
        assert agent.status_code == 201, agent.text
        assert agent.json()["skill_refs"] == [disk_skill["skill_ref"]]

        replacement = _preview(client, target)
        replaced = client.post(
            f"/v1/skill-install-previews/{replacement['id']}/confirm",
            json={"action": "replace"},
        )
        assert replaced.status_code == 200, replaced.text
        assert replaced.json()["skill"]["skill_ref"] == disk_skill["skill_ref"]
        assert client.get(f"/v1/agents/{agent.json()['id']}").json()["skill_refs"] == [
            disk_skill["skill_ref"]
        ]
        assert any(
            item["id"] == disk_skill["id"] for item in client.get("/v1/disk-skills").json()["items"]
        )


def test_install_routes_are_omitted_for_unsupported_deployment():
    app = _build_app(skill_install_enabled=False)
    with TestClient(app) as client:
        assert "skill-installation" not in client.get("/v1/info").json()["capabilities"]
        assert client.get("/v1/skill-install-targets").status_code == 404


def test_install_routes_require_bearer_auth(monkeypatch):
    monkeypatch.setenv("INSTALL_SKILLS_TEST_TOKEN", "secret")
    app = _build_app(
        settings=_settings(auth_enabled=True, token_env="INSTALL_SKILLS_TEST_TOKEN"),
        skill_install_source=_source(),
    )
    with TestClient(app) as client:
        response = client.get("/v1/skill-install-targets")
        assert response.status_code == 401
        assert response.headers["www-authenticate"].lower().startswith("bearer")
