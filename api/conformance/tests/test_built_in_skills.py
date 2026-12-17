"""HTTP conformance for the optional built-in Skill layer.

To require a specific fixture, point CONFORMANCE_BASE_URL at a regular server
with a temporary built-in Skill source and set CONFORMANCE_BUILT_IN_SKILL_NAME
to the name placed there. The tests access the fixture only through HTTP.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator

import httpx
import jsonschema
import pytest
from conftest import auth_headers, settings_write_url
from referencing import Registry, Resource
from test_agents import MERGE_PATCH, SCHEMAS, assert_json, create_agent


@pytest.fixture
def built_in_api(base_url: str) -> Iterator[tuple[httpx.Client, list[str]]]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        capabilities = assert_json(client.get("/info"), 200, "info")["capabilities"]
        if "built-in-skills" not in capabilities:
            pytest.skip("implementation does not advertise built-in-skills")
        assert {"disk-skills", "skill-references"} <= set(capabilities)
        yield client, capabilities


def _catalog_items(
    client: httpx.Client, path: str, schema_name: str, *, include: str | None = None
) -> list[dict]:
    schema = json.loads((SCHEMAS / f"{schema_name}.json").read_text())
    disk_schema = json.loads((SCHEMAS / "disk_skill.json").read_text())
    registry = Registry().with_resource(disk_schema["$id"], Resource.from_contents(disk_schema))
    params: dict[str, str | int] = {"limit": 1}
    if include is not None:
        params["include_built_in"] = include
    items: list[dict] = []
    seen_cursors: set[str] = set()
    while True:
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        page = response.json()
        jsonschema.validate(page, schema, registry=registry)
        assert len(page["items"]) <= 1
        items.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return items
        assert page["items"] and cursor not in seen_cursors
        seen_cursors.add(cursor)
        params["cursor"] = cursor


@pytest.mark.parametrize(
    ("path", "schema_name"),
    [("/disk-skills", "disk_skill_page"), ("/skill-catalog", "skill_catalog_page")],
)
def test_built_in_catalog_opt_in(
    built_in_api: tuple[httpx.Client, list[str]], path: str, schema_name: str
) -> None:
    client, capabilities = built_in_api
    if path == "/skill-catalog" and "project-skill-catalog" not in capabilities:
        pytest.skip("implementation does not advertise project-skill-catalog")

    default = _catalog_items(client, path, schema_name)
    assert all(item["origin"] != "built-in" for item in default)
    assert _catalog_items(client, path, schema_name, include="false") == default
    opted_in = _catalog_items(client, path, schema_name, include="true")
    assert [item for item in opted_in if item["origin"] != "built-in"] == default
    ids = [(item["origin"], item.get("scope_id"), item["id"]) for item in opted_in]
    assert len(ids) == len(set(ids))
    built_in = [item for item in opted_in if item["origin"] == "built-in"]
    if fixture_name := os.environ.get("CONFORMANCE_BUILT_IN_SKILL_NAME"):
        assert any(item["name"] == fixture_name for item in built_in)

    problem = assert_json(client.get(path, params={"include_built_in": "invalid"}), 400, "problem")
    assert problem["code"] == "validation_error"
    assert "include_built_in" in problem["errors"]


def test_built_in_attachment_round_trip(built_in_api: tuple[httpx.Client, list[str]]) -> None:
    client, _ = built_in_api
    items = _catalog_items(client, "/disk-skills", "disk_skill_page", include="true")
    built_in = [item for item in items if item["origin"] == "built-in"]
    if fixture_name := os.environ.get("CONFORMANCE_BUILT_IN_SKILL_NAME"):
        built_in = [item for item in built_in if item["name"] == fixture_name]
        assert built_in, f"missing built-in Skill fixture {fixture_name!r}"
    if not built_in:
        pytest.skip("configure a built-in Skill to exercise attachment round-trips")

    ref = built_in[0]["skill_ref"]
    response = client.get("/backends")
    assert response.status_code == 200, response.text
    backends = response.json()["backends"]
    assert backends
    agent = create_agent(client, backends[0]["id"], skill_refs=[ref])
    path = f"/agents/{agent['id']}"
    try:
        assert agent["skill_refs"] == [ref]
        assert agent["skill_ids"] == []
        assert assert_json(client.get(path), 200, "agent")["skill_refs"] == [ref]
        assert assert_json(
            client.patch(
                settings_write_url(client, path), json={"skill_refs": [ref]}, headers=MERGE_PATCH
            ),
            200,
            "agent",
        )["skill_refs"] == [ref]
    finally:
        assert_json(client.post(f"{path}/archive"), 200, "agent")
