"""HTTP conformance for the contextual Skill catalog."""

from __future__ import annotations

import os
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_projects import MERGE_PATCH, assert_json, assert_problem, create_project
from test_projects import project_api as project_api

CATALOG = "/skill-catalog"
FIXTURE_NAME = "Catalog fixture"
FIXTURE_REF = "Catalog%20fixture"


@pytest.fixture
def catalog_api(project_api: tuple[httpx.Client, str, str]) -> tuple[httpx.Client, str, str]:
    client, _, _ = project_api
    capabilities = set(assert_json(client.get("/info"), 200, "info")["capabilities"])
    if "project-skill-catalog" not in capabilities:
        pytest.skip("implementation does not advertise project-skill-catalog")
    assert {"projects", "agents", "skills", "skill-references"} <= capabilities
    return project_api


def read_catalog(client: httpx.Client, **selectors: str) -> list[dict]:
    params: dict[str, str | int] = {"limit": 2, **selectors}
    items: list[dict] = []
    seen: set[tuple[str, str | None, str]] = set()
    cursors: set[str] = set()
    while True:
        page = assert_json(client.get(CATALOG, params=params), 200, "skill_catalog_page")
        assert len(page["items"]) <= 2
        for item in page["items"]:
            key = (item["origin"], item.get("scope_id"), item["id"])
            assert key not in seen
            seen.add(key)
            items.append(item)
        cursor = page["next_cursor"]
        if cursor is None:
            return items
        assert cursor not in cursors and page["items"]
        cursors.add(cursor)
        params["cursor"] = cursor


def test_catalog_selectors_and_protection(
    catalog_api: tuple[httpx.Client, str, str], base_url: str
) -> None:
    client, _, _ = catalog_api
    for field in ("project_id", "agent_id"):
        for value in ("", "not an id"):
            problem = assert_problem(
                client.get(CATALOG, params={field: value}), 400, "validation_error"
            )
            assert field in problem["errors"]
        assert_problem(
            client.get(CATALOG, params={field: f"unknown-{uuid4().hex}"}),
            404,
            f"{field.removesuffix('_id')}_not_found",
        )
    if auth_headers():
        response = httpx.get(f"{base_url}{CATALOG}", timeout=10)
        assert_problem(response, 401, "unauthorized")
        assert response.headers["www-authenticate"].lower().startswith("bearer")


def test_catalog_live_context_and_attachments(catalog_api: tuple[httpx.Client, str, str]) -> None:
    first_directory = os.environ.get("CONFORMANCE_PROJECT_DIRECTORY")
    alternate_directory = os.environ.get("CONFORMANCE_CATALOG_ALTERNATE_DIRECTORY")
    if not first_directory or not alternate_directory:
        pytest.skip("configure both project directories with the documented Skill fixture")
    client, workspace, collection = catalog_api
    suffix = uuid4().hex
    projects: list[str] = []
    agent_id = None
    managed = assert_json(
        client.post(
            "/skills",
            json={
                "name": f"Managed-{suffix}",
                "description": "Managed fixture",
                "body": "Instructions",
            },
        ),
        201,
        "skill",
    )
    try:
        first = create_project(
            client, collection, name=f"First-{suffix}", directory=first_directory
        )
        projects.append(first["id"])
        second = create_project(
            client, collection, name=f"Second-{suffix}", directory=alternate_directory
        )
        projects.append(second["id"])
        backend_response = client.get("/backends")
        assert backend_response.status_code == 200, backend_response.text
        backend = backend_response.json()["backends"][0]["id"]
        agent = assert_json(
            client.post(
                settings_write_url(client, "/agents"),
                json={"name": f"Catalog-{suffix}", "backend_id": backend},
            ),
            201,
            "agent",
        )
        agent_id = agent["id"]

        global_ref = managed["skill_ref"]
        workspace_ref = f"/{workspace}/{FIXTURE_REF}"
        first_ref = f"/{workspace}/{first['id']}/{FIXTURE_REF}"
        second_ref = f"/{workspace}/{second['id']}/{FIXTURE_REF}"
        entries = read_catalog(client)
        assert {global_ref, workspace_ref, first_ref, second_ref} <= {
            item["skill_ref"] for item in entries
        }
        assert {item["skill_ref"] for item in read_catalog(client, agent_id=agent_id)} == {
            item["skill_ref"] for item in entries
        }
        selected = read_catalog(client, project_id=first["id"], agent_id=agent_id)
        assert selected == read_catalog(client, project_id=first["id"])
        by_ref = {item["skill_ref"]: item for item in selected}
        assert {global_ref, workspace_ref, first_ref} <= by_ref.keys()
        assert all(
            item.get("scope_id") == first["id"] for item in selected if item["origin"] == "project"
        )
        assert (by_ref[global_ref]["origin"], by_ref[global_ref]["scope_label"]) == (
            "global",
            "Global",
        )
        assert "scope_id" not in by_ref[global_ref]
        assert (by_ref[workspace_ref]["origin"], by_ref[workspace_ref]["scope_id"]) == (
            "workspace",
            workspace,
        )
        assert by_ref[workspace_ref]["name"] == by_ref[first_ref]["name"] == FIXTURE_NAME
        assert by_ref[first_ref]["scope_label"] == first["name"]
        assert by_ref[first_ref]["description"] == "Project fixture"
        assert by_ref[workspace_ref]["description"] == "Workspace fixture"

        patched = assert_json(
            client.patch(
                settings_write_url(client, f"/agents/{agent_id}"),
                headers=MERGE_PATCH,
                json={"skill_refs": [first_ref]},
            ),
            200,
            "agent",
        )
        assert patched["skill_refs"] == [first_ref]
        path = f"{collection}/{first['id']}"
        assert_json(
            client.patch(
                path,
                headers=MERGE_PATCH,
                json={"name": f"Moved-{suffix}", "directory": alternate_directory},
            ),
            200,
            "project",
        )
        changed = {item["skill_ref"]: item for item in read_catalog(client, project_id=first["id"])}
        assert changed[first_ref]["scope_label"] == f"Moved-{suffix}"
        assert changed[first_ref]["description"] == "Alternate project fixture"
        assert second_ref not in changed
        assert_json(
            client.patch(path, headers=MERGE_PATCH, json={"directory": None}), 200, "project"
        )
        cleared = {item["skill_ref"] for item in read_catalog(client, project_id=first["id"])}
        assert {global_ref, workspace_ref} <= cleared and first_ref not in cleared
        assert client.delete(path).status_code == 204
        assert_problem(
            client.get(CATALOG, params={"project_id": first["id"]}), 404, "project_not_found"
        )
    finally:
        if agent_id is not None:
            client.post(f"/agents/{agent_id}/archive")
        for project_id in projects:
            client.delete(f"{collection}/{project_id}")
        client.delete(f"/skills/{managed['id']}")
