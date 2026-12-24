"""HTTP-only name ordering checks for paginated catalogs."""

import os
import re
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_agent_roles import create_role
from test_agents import MERGE_PATCH, assert_json, assert_problem, create_agent
from test_projects import create_project
from test_skills import create_skill


def _key(item: dict) -> tuple:
    # Each digit run occupies the same comparison position as an ASCII digit.
    tokens = re.findall(r"[0-9]+|.", item["name"].casefold(), re.DOTALL)
    return (
        tuple(
            (ord("0"), int(token)) if token.isascii() and token.isdigit() else (ord(token), 0)
            for token in tokens
        ),
        item["id"],
    )


def _read(client: httpx.Client, path: str, **filters: str) -> list[dict]:
    params = {"limit": "1", **filters}
    result = []
    cursors = set()
    while True:
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        page = response.json()
        assert len(page["items"]) <= 1
        result.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return result
        assert page["items"] and cursor not in cursors
        cursors.add(cursor)
        params["cursor"] = cursor


@pytest.fixture
def catalog_client(base_url):
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "catalog-name-sort" not in info["capabilities"]:
            pytest.skip("implementation does not advertise catalog-name-sort")
        yield client, info


def _check(client, path, *, expected=(), default_id_order=True, **filters):
    default = _read(client, path, **filters)
    ordered = _read(client, path, sort="name", **filters)
    assert ordered == sorted(default, key=_key)
    assert len({item["id"] for item in ordered}) == len(ordered)
    assert set(expected) <= {item["id"] for item in ordered}
    if default_id_order:
        assert [item["id"] for item in default] == sorted(item["id"] for item in default)
    for query in ({"sort": "unknown"}, {"sort": "name", "cursor": f"missing-{uuid4().hex}"}):
        assert_problem(client.get(path, params={**filters, **query}), 400, "validation_error")


@pytest.mark.parametrize("kind", ["skills", "agents", "roles", "projects"])
def test_name_order_writable_catalogs(catalog_client, kind):
    client, info = catalog_client
    required = "agent-roles" if kind == "roles" else kind
    if required not in info["capabilities"]:
        pytest.skip(f"implementation does not advertise {required}")
    prefix = uuid4().hex
    path = f"/{kind}"
    if kind == "projects":
        path = f"/workspaces/{info['active_workspace_id']}/projects"
    backend = client.get("/backends").json()["backends"][0]["id"] if kind == "agents" else None
    created = []
    try:
        for i in range(3):
            name = f"{prefix} temporary-{i}"
            if kind == "skills":
                item = create_skill(client, name=name)
            elif kind == "agents":
                item = create_agent(client, backend, name=name)
            elif kind == "roles":
                item = create_role(client, name=name)
            else:
                item = create_project(client, path, name=name)
            created.append(item)
        ids = sorted(item["id"] for item in created)
        for id_, name in zip(ids, ("Item 10", "item 02", "ITEM 2"), strict=True):
            url = f"{path}/{id_}"
            if kind in {"agents", "roles"}:
                url = settings_write_url(client, url)
            response = client.patch(url, headers=MERGE_PATCH, json={"name": f"{prefix} {name}"})
            assert response.status_code == 200, response.text
        _check(client, path, expected=ids)
        if kind == "roles":
            assert client.post(f"{path}/{ids[0]}/archive").status_code == 200
            _check(client, path, expected=ids[1:])
            assert ids[0] not in {item["id"] for item in _read(client, path, sort="name")}
            _check(client, path, expected=ids, include_archived="true")
    finally:
        for item in created:
            url = f"{path}/{item['id']}"
            if kind in {"agents", "roles"}:
                assert client.post(f"{url}/archive").status_code == 200
            else:
                assert client.delete(url).status_code == 204


def test_name_order_role_references(catalog_client):
    client, info = catalog_client
    if "agent-roles" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agent-roles")
    role = create_role(client)
    backend = client.get("/backends").json()["backends"][0]["id"]
    prefix = uuid4().hex
    agents = [
        create_agent(client, backend, name=f"{prefix} {name}", settings={"role_id": role["id"]})
        for name in ("Item 10", "item 02", "ITEM 2")
    ]
    for agent in agents:
        assert client.post(f"/agents/{agent['id']}/archive").status_code == 200
    _check(client, f"/roles/{role['id']}/agents", expected=[agent["id"] for agent in agents])


@pytest.mark.parametrize(
    ("path", "capability"),
    [("/disk-skills", "disk-skills"), ("/skill-catalog", "project-skill-catalog")],
)
def test_name_order_discovered_catalogs(catalog_client, path, capability):
    client, info = catalog_client
    if capability not in info["capabilities"]:
        pytest.skip(f"implementation does not advertise {capability}")
    _check(client, path, default_id_order=path == "/disk-skills")
    if "built-in-skills" in info["capabilities"]:
        _check(client, path, default_id_order=path == "/disk-skills", include_built_in="true")


def test_name_order_contextual_project_filter(catalog_client):
    client, info = catalog_client
    first_directory = os.environ.get("CONFORMANCE_PROJECT_DIRECTORY")
    other_directory = os.environ.get("CONFORMANCE_CATALOG_ALTERNATE_DIRECTORY")
    if (
        "project-skill-catalog" not in info["capabilities"]
        or not first_directory
        or not other_directory
    ):
        pytest.skip("requires contextual project Skill fixtures")
    collection = f"/workspaces/{info['active_workspace_id']}/projects"
    projects = []
    try:
        for directory in (first_directory, other_directory):
            projects.append(
                create_project(client, collection, name=uuid4().hex, directory=directory)
            )
        selected_id = projects[0]["id"]
        _check(client, "/skill-catalog", default_id_order=False, project_id=selected_id)
        selected = _read(client, "/skill-catalog", sort="name", project_id=selected_id)
        assert all(
            item["scope_id"] == selected_id for item in selected if item["origin"] == "project"
        )
        assert {item["origin"] for item in selected if item["name"] == "Catalog fixture"} >= {
            "workspace",
            "project",
        }
    finally:
        for project in projects:
            assert client.delete(f"{collection}/{project['id']}").status_code == 204
