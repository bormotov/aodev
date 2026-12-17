"""Black-box tests of the optional agent-roles capability."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_agents import (
    MEMORY_PERMISSIONS,
    MERGE_PATCH,
    assert_json,
    assert_problem,
    create_agent,
    list_agent_ids,
)
from test_skills import create_skill


@pytest.fixture
def roles_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "agent-roles" not in info["capabilities"]:
            pytest.skip("implementation does not advertise agent-roles")
        yield client


@pytest.fixture
def backend_id(roles_api: httpx.Client) -> str:
    response = roles_api.get("/backends")
    assert response.status_code == 200, response.text
    ids = [backend["id"] for backend in response.json()["backends"]]
    return "conformance" if "conformance" in ids else ids[0]


def create_role(client: httpx.Client, **config: object) -> dict:
    response = client.post(
        settings_write_url(client, "/roles"), json={"name": f"Role {uuid4().hex}", **config}
    )
    role = assert_json(response, 201, "role")
    assert response.headers["location"].endswith(f"/v1/roles/{role['id']}")
    return role


def patch(client: httpx.Client, path: str, **config: object) -> httpx.Response:
    return client.patch(settings_write_url(client, path), json=config, headers=MERGE_PATCH)


def page_all(client: httpx.Client, path: str, schema: str, **filters: str) -> list[dict]:
    params: dict[str, str | int] = {"limit": 1, **filters}
    items = []
    cursors = set()
    while True:
        page = assert_json(client.get(path, params=params), 200, schema)
        assert len(page["items"]) <= 1
        items.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            assert [item["id"] for item in items] == sorted({item["id"] for item in items})
            return items
        assert cursor not in cursors and page["items"]
        cursors.add(cursor)
        params["cursor"] = cursor


def test_memory_save_default_and_role_agent_overrides(
    roles_api: httpx.Client, backend_id: str
) -> None:
    client = roles_api
    info = assert_json(client.get("/info"), 200, "info")
    if "agent-memory-save-events" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agent-memory-save-events")
    defaults = assert_json(client.get("/agent-defaults"), 200, "agent_defaults")["values"]
    if "memory_save_on_events" not in defaults:
        pytest.skip("implementation does not expose event saving in role settings")
    assert defaults["memory_save_on_events"] is True

    role = create_role(client, overrides={"memory_save_on_events": False})
    role_path = f"/roles/{role['id']}"
    agent = create_agent(client, backend_id, settings={"role_id": role["id"]})
    path = f"/agents/{agent['id']}"
    assert agent["settings"]["effective"]["memory_save_on_events"] is False
    assert agent["memory_save_on_events"] is False

    enabled = assert_json(
        patch(client, path, settings={"overrides": {"memory_save_on_events": True}}),
        200,
        "agent",
    )
    assert enabled["settings"]["effective"]["memory_save_on_events"] is True
    assert enabled["memory_save_on_events"] is True

    inherited = assert_json(
        patch(client, path, settings={"overrides": {"memory_save_on_events": None}}),
        200,
        "agent",
    )
    assert inherited["settings"]["effective"]["memory_save_on_events"] is False
    assert inherited["memory_save_on_events"] is False

    reset_role = assert_json(
        patch(client, role_path, overrides={"memory_save_on_events": None}), 200, "role"
    )
    assert "memory_save_on_events" not in reset_role["overrides"]
    effective = assert_json(client.get(path), 200, "agent")["settings"]["effective"]
    assert effective["memory_save_on_events"] is True


def test_proposal_permission_inherits_independently(
    roles_api: httpx.Client, backend_id: str
) -> None:
    client = roles_api
    defaults = assert_json(client.get("/agent-defaults"), 200, "agent_defaults")["values"]
    if "change_plans" not in defaults:
        pytest.skip("implementation does not expose proposal permission in role settings")
    assert defaults["change_plans"] is False

    role = create_role(client, overrides={"change_plans": True, "system_information": False})
    role_path = f"/roles/{role['id']}"
    agent = create_agent(client, backend_id, settings={"role_id": role["id"]})
    path = f"/agents/{agent['id']}"
    assert agent["settings"]["effective"]["change_plans"] is True
    assert agent["settings"]["effective"]["system_information"] is False

    for invalid in ("false", 0, {"allowed": True}):
        assert_problem(
            patch(client, role_path, overrides={"change_plans": invalid}), 400, "validation_error"
        )
        assert_problem(
            patch(client, path, settings={"overrides": {"change_plans": invalid}}),
            400,
            "validation_error",
        )
    assert_problem(
        patch(client, path, settings={"overrides": {"change_plans_enabled": True}}),
        400,
        "validation_error",
    )

    pinned = assert_json(
        patch(client, path, settings={"overrides": {"change_plans": False}}), 200, "agent"
    )["settings"]
    assert pinned["overrides"] == {"change_plans": False}
    assert pinned["effective"]["change_plans"] is False
    reset = assert_json(
        patch(client, path, settings={"overrides": {"change_plans": None}}), 200, "agent"
    )["settings"]
    assert "change_plans" not in reset["overrides"]
    assert reset["effective"]["change_plans"] is True

    reset_role = assert_json(
        patch(client, role_path, overrides={"change_plans": None}), 200, "role"
    )
    assert "change_plans" not in reset_role["overrides"]
    effective = assert_json(client.get(path), 200, "agent")["settings"]["effective"]
    assert effective["change_plans"] is False
    assert effective["system_information"] is False


def test_delete_skill_preserves_explicit_role_and_agent_selections(
    roles_api: httpx.Client, backend_id: str
) -> None:
    client = roles_api
    features = client.get("/info").json()["capabilities"]
    if not {"skills", "skill-references"} <= set(features):
        pytest.skip("managed Skill references are unavailable")

    skill = create_skill(client)
    ref = skill["skill_ref"]
    skill_path = f"/skills/{skill['id']}"
    agent = create_agent(client, backend_id, settings={})
    agent_path = f"/agents/{agent['id']}"
    role = create_role(client, overrides={"skills": {ref: True}})
    role_path = f"/roles/{role['id']}"
    assert_problem(client.delete(skill_path), 409, "skill_in_use")
    assert_json(client.post(f"{role_path}/archive"), 200, "role")
    assert_problem(client.delete(skill_path), 409, "skill_in_use")
    assert_json(client.post(f"{role_path}/restore"), 200, "role")
    assert_json(patch(client, role_path, overrides={"skills": {ref: None}}), 200, "role")

    assert_json(
        patch(client, agent_path, settings={"overrides": {"skills": {ref: True}}}), 200, "agent"
    )
    assert_problem(client.delete(skill_path), 409, "skill_in_use")
    assert_json(
        patch(client, agent_path, settings={"overrides": {"skills": {ref: False}}}), 200, "agent"
    )
    assert_json(patch(client, role_path, overrides={"skills": {ref: False}}), 200, "role")
    inheriting = create_agent(client, backend_id, settings={})
    assert inheriting["settings"]["effective"]["skills"][ref] is True
    assert client.delete(skill_path).status_code == 204
    assert_problem(
        patch(client, role_path, overrides={"skills": {ref: True}}), 404, "skill_not_found"
    )
    assert_problem(
        patch(client, agent_path, settings={"overrides": {"skills": {ref: True}}}),
        404,
        "skill_not_found",
    )


def test_archived_layered_agent_blocks_managed_skill_deletion(
    roles_api: httpx.Client, backend_id: str
) -> None:
    client = roles_api
    features = client.get("/info").json()["capabilities"]
    if not {"skills", "skill-references"} <= set(features):
        pytest.skip("managed Skill references are unavailable")
    skill = create_skill(client)
    agent = create_agent(
        client, backend_id, settings={"overrides": {"skills": {skill["skill_ref"]: True}}}
    )
    assert_json(client.post(f"/agents/{agent['id']}/archive"), 200, "agent")
    assert_problem(client.delete(f"/skills/{skill['id']}"), 409, "skill_in_use")


def test_managed_skill_role_selection_and_deletion_are_atomic(roles_api: httpx.Client) -> None:
    client = roles_api
    features = client.get("/info").json()["capabilities"]
    if not {"skills", "skill-references"} <= set(features):
        pytest.skip("managed Skill references are unavailable")
    skill = create_skill(client)
    role = create_role(client)
    role_path = f"/roles/{role['id']}"
    skill_path = f"/skills/{skill['id']}"
    with ThreadPoolExecutor(max_workers=2) as executor:
        select = executor.submit(
            patch, client, role_path, overrides={"skills": {skill["skill_ref"]: True}}
        )
        delete = executor.submit(client.delete, skill_path)
        selection, deletion = select.result(), delete.result()
    if selection.status_code == 200:
        assert_problem(deletion, 409, "skill_in_use")
        assert_json(
            patch(client, role_path, overrides={"skills": {skill["skill_ref"]: None}}), 200, "role"
        )
        assert client.delete(skill_path).status_code == 204
    else:
        assert_problem(selection, 404, "skill_not_found")
        assert deletion.status_code == 204


def test_create_role_get_role_list_roles_update_role_duplicate_role_archive_role_restore_role(
    roles_api: httpx.Client,
) -> None:
    """createRole, getRole, listRoles, updateRole, duplicateRole, archiveRole, restoreRole."""
    client = roles_api
    name = f"Role {uuid4().hex}"
    original = create_role(client, name=f"  {name}  ", overrides={"delegation_max_depth": 1})
    path = f"/roles/{original['id']}"
    assert original["name"] == name
    assert assert_json(client.get(path), 200, "role") == original
    assert_problem(
        client.post(settings_write_url(client, "/roles"), json={"name": name}),
        409,
        "role_name_conflict",
    )
    different_case = create_role(client, name=name.upper())
    assert_problem(patch(client, path, name=name.upper()), 409, "role_name_conflict")

    new_name = f"{name} renamed"
    edited = assert_json(patch(client, path, name=new_name), 200, "role")
    assert edited["name"] == new_name and edited["overrides"] == original["overrides"]
    assert assert_json(client.post(f"{path}/archive"), 200, "role")["archived"]
    assert assert_json(client.get(path), 200, "role")["archived"]
    assert_problem(patch(client, path, name=name), 409, "role_archived")
    ids = {item["id"] for item in page_all(client, "/roles", "role_page")}
    assert different_case["id"] in ids
    assert original["id"] not in ids
    ids = {item["id"] for item in page_all(client, "/roles", "role_page", include_archived="true")}
    assert original["id"] in ids

    duplicate = assert_json(client.post(f"{path}/duplicate", json={"name": new_name}), 201, "role")
    assert duplicate["id"] != original["id"] and not duplicate["archived"]
    assert duplicate["overrides"] == original["overrides"]
    assert_problem(client.post(f"{path}/restore"), 409, "role_name_conflict")
    restored = assert_json(client.post(f"{path}/restore", json={"name": name}), 200, "role")
    assert restored["id"] == original["id"]
    assert restored["name"] == name and not restored["archived"]


def test_list_role_agents_includes_archived_blockers(
    roles_api: httpx.Client, backend_id: str
) -> None:
    """listRoleAgents reports blockers regardless of agent archive state."""
    client = roles_api
    role = create_role(client)
    path = f"/roles/{role['id']}"
    agents = [create_agent(client, backend_id, settings={"role_id": role["id"]}) for _ in range(2)]
    for agent in agents:
        archived = client.post(f"/agents/{agent['id']}/archive")
        assert_json(archived, 200, "agent")
    assert_problem(client.post(f"{path}/archive"), 409, "role_in_use")
    blockers = page_all(client, f"{path}/agents", "role_agent_page")
    assert {item["id"]: item["name"] for item in blockers} == {
        agent["id"]: agent["name"] for agent in agents
    }
    assert all(item["archived"] for item in blockers)


@pytest.mark.parametrize(
    "payload",
    (
        {"name": "  "},
        {"name": "Invalid", "model": "other"},
        {"name": "Invalid", "overrides": {"backend_id": "stub"}},
        {"name": "Invalid", "overrides": {"tools": {"memory_read": "false"}}},
        {"name": "Invalid", "overrides": {"tools": None}},
        {"name": "Invalid", "overrides": {"delegation_executors": {"agent": 0}}},
        {"name": "Invalid", "overrides": {"delegation_max_depth": -1}},
        {"name": "Invalid", "overrides": {"access_scope": "directory"}},
        {"name": "Invalid", "overrides": None},
    ),
)
def test_reject_malformed_role_writes(roles_api: httpx.Client, payload: dict) -> None:
    assert_problem(
        roles_api.post(settings_write_url(roles_api, "/roles"), json=payload),
        400,
        "validation_error",
    )


def test_role_errors_leave_state_unchanged(roles_api: httpx.Client, backend_id: str) -> None:
    client = roles_api
    role = create_role(client)
    path = f"/roles/{role['id']}"
    missing = f"missing-{uuid4().hex}"
    assert_problem(client.get(f"/roles/{missing}"), 404, "role_not_found")
    assert_problem(
        patch(client, path, name="New", overrides={"max_steps": 1}), 400, "validation_error"
    )
    assert assert_json(client.get(path), 200, "role") == role
    assert_problem(
        client.post(
            settings_write_url(client, "/agents"),
            json={
                "name": f"Unknown role {uuid4().hex}",
                "backend_id": backend_id,
                "settings": {"role_id": missing},
            },
        ),
        404,
        "role_not_found",
    )
    assert_json(client.post(f"{path}/archive"), 200, "role")
    assert_problem(
        client.post(
            settings_write_url(client, "/agents"),
            json={
                "name": f"Archived role {uuid4().hex}",
                "backend_id": backend_id,
                "settings": {"role_id": role["id"]},
            },
        ),
        409,
        "role_archived",
    )


def test_get_agent_defaults_empty_settings_and_legacy_omissions(
    roles_api: httpx.Client, backend_id: str
) -> None:
    """getAgentDefaults describes the configured settings inherited by an opted-in agent."""
    client = roles_api
    defaults = assert_json(client.get("/agent-defaults"), 200, "agent_defaults")
    assert defaults["version"] and defaults["workspace_id"] is None
    assert defaults["values"]["delegation_max_active"] == 3
    assert defaults["values"]["delegation_max_depth"] == 2
    assert defaults["values"]["access_scope"] == "everywhere"
    opted_in = create_agent(client, backend_id, settings={})
    layers = opted_in["settings"]
    assert layers["role_id"] is None and layers["role_values"] is None
    assert layers["overrides"] == {}
    assert layers["defaults"] == defaults and layers["effective"] == defaults["values"]

    legacy = create_agent(client, backend_id)
    if "memory-permissions-v2" in client.get("/info").raise_for_status().json()["capabilities"]:
        assert set(legacy["memory_tools"]) == MEMORY_PERMISSIONS
    else:
        assert not legacy.get("memory_tools")
    assert not legacy.get("integration_ids")
    assert not legacy.get("skill_refs")
    assert not legacy.get("system_information_enabled")


def test_agent_pin_reset_and_role_reassignment(roles_api: httpx.Client, backend_id: str) -> None:
    client = roles_api
    first = create_role(client, overrides={"delegation_max_depth": 2, "delegation_max_active": 1})
    second = create_role(client, overrides={"delegation_max_depth": 4, "delegation_max_active": 7})
    agent = create_agent(client, backend_id, settings={"role_id": first["id"]})
    path = f"/agents/{agent['id']}"
    pinned = assert_json(
        patch(client, path, settings={"overrides": {"delegation_max_depth": 2}}), 200, "agent"
    )["settings"]
    assert pinned["overrides"] == {"delegation_max_depth": 2}
    changed = assert_json(patch(client, path, settings={"role_id": second["id"]}), 200, "agent")[
        "settings"
    ]
    assert changed["role_name"] == second["name"]
    assert changed["role_values"]["delegation_max_depth"] == 4
    assert changed["effective"]["delegation_max_depth"] == 2
    assert changed["effective"]["delegation_max_active"] == 7
    reset = assert_json(
        patch(
            client,
            path,
            settings={
                "overrides": {
                    "delegation_max_depth": None,
                    "system_information": False,
                }
            },
        ),
        200,
        "agent",
    )["settings"]
    assert reset["overrides"] == {"system_information": False}
    assert reset["effective"]["delegation_max_depth"] == 4
    assert reset["effective"]["system_information"] is False
    cleared = assert_json(patch(client, path, settings={"role_id": None}), 200, "agent")["settings"]
    assert cleared["role_id"] is None and cleared["role_values"] is None
    assert cleared["effective"]["delegation_max_depth"] == 2
    assert cleared["overrides"] == reset["overrides"]


def test_agent_mixed_and_malformed_settings_are_atomic(
    roles_api: httpx.Client, backend_id: str
) -> None:
    client = roles_api
    agent = create_agent(client, backend_id, settings={})
    path = f"/agents/{agent['id']}"
    for body in (
        {"settings": {}, "skill_ids": []},
        {"settings": {"role_id": ["one", "two"]}},
        {"settings": {"overrides": {"system_prompt": "unexpected"}}},
        {"settings": {"overrides": None}},
        {"settings": None},
    ):
        assert_problem(
            patch(client, path, name="Should not change", **body), 400, "validation_error"
        )
    assert assert_json(client.get(path), 200, "agent") == agent


def test_legacy_replacement_on_layered_agent_preserves_membership_and_unrelated_choices(
    roles_api: httpx.Client, backend_id: str
) -> None:
    role = create_role(
        roles_api,
        overrides={
            "tools": {"memory_read": True},
            "delegation_max_active": 1,
        },
    )
    agent = create_agent(
        roles_api,
        backend_id,
        settings={
            "role_id": role["id"],
            "overrides": {"system_information": False},
        },
    )
    result = assert_json(patch(roles_api, f"/agents/{agent['id']}", memory_tools=[]), 200, "agent")
    assert result["settings"]["role_id"] == role["id"]
    assert result["settings"]["overrides"]["system_information"] is False
    assert result["settings"]["overrides"]["tools"]["memory_read"] is False
    assert result["settings"]["effective"]["delegation_max_active"] == 1
    assert result["memory_tools"] == []


def test_role_routes_enforce_deployment_authentication(roles_api: httpx.Client) -> None:
    if not auth_headers():
        pytest.skip("deployment has no conformance credentials")
    with httpx.Client(base_url=roles_api.base_url, timeout=10) as unauthenticated:
        for path in ("/roles", "/roles/unknown", "/roles/unknown/agents", "/agent-defaults"):
            assert_problem(unauthenticated.get(path), 401, "unauthorized")
        assert_problem(
            unauthenticated.post(settings_write_url(roles_api, "/roles"), json={"name": "Role"}),
            401,
            "unauthorized",
        )


@pytest.fixture
def permissions_api(roles_api: httpx.Client) -> httpx.Client:
    info = assert_json(roles_api.get("/info"), 200, "info")
    if "memory-permissions-v2" not in info["capabilities"]:
        pytest.skip("implementation does not advertise memory-permissions-v2")
    return roles_api


@pytest.mark.parametrize("resource", ["agents", "roles"])
def test_retired_memory_permission_writes(
    permissions_api: httpx.Client, backend_id: str, resource: str
) -> None:
    client = permissions_api
    collection = f"/{resource}"
    schema = "agent" if resource == "agents" else "role"
    payload = {"name": f"Retired write {uuid4().hex}"}
    if resource == "agents":
        entry = create_agent(client, backend_id, memory_tools=["memory_read"])
        payload["backend_id"] = backend_id
        before = list_agent_ids(client)
    else:
        entry = create_role(client)
        before = {role["id"] for role in page_all(client, collection, "role_page")}
    path = f"{collection}/{entry['id']}"
    changes = {"name": payload["name"]}
    for method, target, body in (("POST", collection, payload), ("PATCH", path, changes)):
        headers = MERGE_PATCH if method == "PATCH" else {}
        response = client.request(method, target, json=body, headers=headers)
        assert_problem(response, 410, "memory_permissions_version_retired")
        assert f"/v2{target}" in response.json()["detail"]
        if auth_headers():
            with httpx.Client(base_url=client.base_url, timeout=10) as anonymous:
                response = anonymous.request(method, target, json=body, headers=headers)
                assert_problem(response, 401, "unauthorized")
                assert response.headers["www-authenticate"].lower().startswith("bearer")

    assert assert_json(client.get(path), 200, schema) == entry
    after = (
        list_agent_ids(client)
        if resource == "agents"
        else {role["id"] for role in page_all(client, collection, "role_page")}
    )
    assert after == before


@pytest.mark.parametrize("key", ["memory_search", "memory_list"])
def test_invalid_memory_permission_leaves_are_atomic(
    permissions_api: httpx.Client, backend_id: str, key: str
) -> None:
    client = permissions_api
    role = create_role(client, overrides={"tools": {"memory_read": True}})
    agent = create_agent(client, backend_id, settings={"role_id": role["id"]})
    agent_ids = list_agent_ids(client)
    role_ids = {item["id"] for item in page_all(client, "/roles", "role_page")}
    for resource, schema, entry, core_fields in (
        ("roles", "role", role, {}),
        ("agents", "agent", agent, {"backend_id": backend_id}),
    ):
        collection = f"/{resource}"
        path = f"{collection}/{entry['id']}"
        overrides = {"overrides": {"tools": {key: True, "memory_read": False}}}
        invalid_cases = (
            [overrides]
            if resource == "roles"
            else [{"settings": overrides}, {"memory_tools": [key]}]
        )
        for fields in invalid_cases:
            name = f"Invalid permission {uuid4().hex}"
            assert_problem(
                client.post(
                    settings_write_url(client, collection),
                    json={"name": name, **core_fields, **fields},
                ),
                400,
                "validation_error",
            )
            assert_problem(patch(client, path, name=name, **fields), 400, "validation_error")
        assert assert_json(client.get(path), 200, schema) == entry
    assert list_agent_ids(client) == agent_ids
    assert {item["id"] for item in page_all(client, "/roles", "role_page")} == role_ids


def test_memory_read_inherits_and_explicit_empty_stays_cleared(
    permissions_api: httpx.Client, backend_id: str
) -> None:
    client = permissions_api
    defaults = assert_json(client.get("/agent-defaults"), 200, "agent_defaults")
    default_permissions = {
        key
        for key, enabled in defaults["values"]["tools"].items()
        if key.startswith("memory_") and enabled
    }
    assert default_permissions == MEMORY_PERMISSIONS
    assert {"memory_search", "memory_list"}.isdisjoint(defaults["values"]["tools"])
    read_only = {key: key == "memory_read" for key in MEMORY_PERMISSIONS}
    role = create_role(client, overrides={"tools": read_only})
    role_path = f"/roles/{role['id']}"
    agent = create_agent(client, backend_id, settings={"role_id": role["id"]})
    agent_path = f"/agents/{agent['id']}"
    assert agent["memory_tools"] == ["memory_read"]
    assert "memory_read" not in agent["settings"]["overrides"].get("tools", {})
    assert agent["settings"]["effective"]["tools"]["memory_read"] is True

    cleared = assert_json(patch(client, agent_path, memory_tools=[]), 200, "agent")
    assert cleared["memory_tools"] == []
    assert cleared["settings"]["overrides"]["tools"]["memory_read"] is False
    assert create_agent(client, backend_id, memory_tools=[])["memory_tools"] == []

    assert_json(
        patch(client, role_path, overrides={"tools": {"memory_read": False, "memory_add": True}}),
        200,
        "role",
    )
    assert assert_json(client.get(agent_path), 200, "agent")["memory_tools"] == []
    reset = assert_json(
        patch(client, agent_path, settings={"overrides": {"tools": {"memory_add": None}}}),
        200,
        "agent",
    )
    assert reset["memory_tools"] == ["memory_add"]
    assert reset["settings"]["effective"]["tools"]["memory_read"] is False
    assert assert_json(client.get(agent_path), 200, "agent") == reset
