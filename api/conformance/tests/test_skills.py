"""HTTP contract coverage for Skill resources and live session resolution."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers, settings_write_url
from test_agents import MERGE_PATCH, assert_json, assert_problem, create_agent, create_session


@pytest.fixture
def skills_client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "skills" not in info["capabilities"]:
            pytest.skip("implementation does not advertise skills")
        yield client


def create_skill(client: httpx.Client, **changes: object) -> dict:
    payload = {
        "name": f"Skill {uuid4().hex}",
        "description": "When editing Python",
        "body": "# Instructions\n\nUse types.",
        **changes,
    }
    response = client.post("/skills", json=payload)
    result = assert_json(response, 201, "skill")
    assert response.headers["location"].endswith(f"/skills/{result['id']}")
    return result


def test_skill_lifecycle(skills_client: httpx.Client) -> None:
    client = skills_client
    first = create_skill(client, project_label="reserved")
    path = f"/skills/{first['id']}"
    try:
        assert assert_json(client.get(path), 200, "skill") == first
        updated = assert_json(
            client.patch(path, json={"body": "", "project_label": None}, headers=MERGE_PATCH),
            200,
            "skill",
        )
        assert updated == {**first, "body": "", "project_label": None}
        assert (
            assert_json(client.patch(path, json={}, headers=MERGE_PATCH), 200, "skill") == updated
        )
        ids = []
        params: dict[str, object] = {"limit": 1}
        while True:
            page = assert_json(client.get("/skills", params=params), 200, "skill_page")
            ids.extend(item["id"] for item in page["items"])
            if page["next_cursor"] is None:
                break
            params["cursor"] = page["next_cursor"]
        assert ids == sorted(set(ids))
        assert first["id"] in ids
    finally:
        assert client.delete(path).status_code == 204
    for response in (
        client.get(path),
        client.patch(path, json={}, headers=MERGE_PATCH),
        client.delete(path),
    ):
        assert_problem(response, 404, "skill_not_found")


def test_skill_name_and_validation(skills_client: httpx.Client) -> None:
    client = skills_client
    name = f"Name {uuid4().hex}"
    first = create_skill(client, name=f"\t\n\u00a0{name}\u001c\u3000")
    assert first["name"] == name
    second = create_skill(client, name=name.lower())
    third = create_skill(client, name=name.replace(" ", "  "))
    try:
        assert_problem(
            client.post("/skills", json={"name": name, "description": "Use", "body": ""}),
            409,
            "skill_name_conflict",
        )
        path = f"/skills/{second['id']}"
        assert_problem(
            client.patch(path, json={"name": name, "body": "changed"}, headers=MERGE_PATCH),
            409,
            "skill_name_conflict",
        )
        for payload in (
            {"name": " \t\n"},
            {"body": None},
            {"description": "\u001c"},
            {"id": "chosen"},
            {"unknown": True},
        ):
            assert_problem(
                client.patch(path, json=payload, headers=MERGE_PATCH), 400, "validation_error"
            )
        assert assert_json(client.get(path), 200, "skill") == second
        assert_problem(
            client.post("/skills", json={"name": name, "description": "Use"}),
            400,
            "validation_error",
        )
        for limit in (0, 201, "bad"):
            assert_problem(client.get("/skills", params={"limit": limit}), 400, "validation_error")
    finally:
        for skill in (first, second, third):
            assert client.delete(f"/skills/{skill['id']}").status_code == 204


def test_skill_attachments_resolve_live_values(skills_client: httpx.Client) -> None:
    client = skills_client
    backend_id = client.get("/backends").json()["backends"][0]["id"]
    first, second = create_skill(client), create_skill(client)
    agent = create_agent(client, backend_id, skill_ids=[first["id"], second["id"]])
    path = f"/agents/{agent['id']}"
    assert agent["skill_ids"] == [first["id"], second["id"]]
    session = create_session(client, agent_id=agent["id"])
    assert session["agent"]["skills"] == [
        {key: value for key, value in skill.items() if key != "skill_ref"}
        for skill in (first, second)
    ]
    assert_problem(client.delete(f"/skills/{first['id']}"), 409, "skill_in_use")
    for value, status, code in (
        (None, 400, "validation_error"),
        ([first["id"], first["id"]], 400, "validation_error"),
        (["unknown-skill"], 404, "skill_not_found"),
    ):
        response = client.patch(
            settings_write_url(client, path),
            json={"name": "changed", "skill_ids": value},
            headers=MERGE_PATCH,
        )
        assert_problem(response, status, code)
        assert assert_json(client.get(path), 200, "agent") == agent
    updated = assert_json(
        client.patch(f"/skills/{first['id']}", json={"body": "new"}, headers=MERGE_PATCH),
        200,
        "skill",
    )
    refreshed = assert_json(client.get(f"/sessions/{session['id']}"), 200, "session")
    assert refreshed["agent"]["skills"] == [
        {key: value for key, value in skill.items() if key != "skill_ref"}
        for skill in (updated, second)
    ]
    newer = create_session(client, agent_id=agent["id"])
    assert newer["agent"]["skills"] == [
        {key: value for key, value in skill.items() if key != "skill_ref"}
        for skill in (updated, second)
    ]
    preserved = assert_json(
        client.patch(
            settings_write_url(client, path), json={"system_prompt": "new"}, headers=MERGE_PATCH
        ),
        200,
        "agent",
    )
    assert preserved["skill_ids"] == agent["skill_ids"]
    assert_json(
        client.patch(settings_write_url(client, path), json={"skill_ids": []}, headers=MERGE_PATCH),
        200,
        "agent",
    )
    detached = assert_json(client.get(f"/sessions/{session['id']}"), 200, "session")
    assert detached["agent"]["skills"] == []
    assert create_session(client, agent_id=agent["id"])["agent"]["skills"] == []
    for skill in (first, second):
        assert client.delete(f"/skills/{skill['id']}").status_code == 204
    client.post(path + "/archive")


def test_archived_agent_retains_skill_reference(skills_client: httpx.Client) -> None:
    client = skills_client
    skill = create_skill(client)
    backend_id = client.get("/backends").json()["backends"][0]["id"]
    agent = create_agent(client, backend_id, skill_ids=[skill["id"]])
    path = f"/agents/{agent['id']}"
    client.post(path + "/archive")
    assert_problem(client.delete(f"/skills/{skill['id']}"), 409, "skill_in_use")
    assert_problem(
        client.patch(settings_write_url(client, path), json={"skill_ids": []}, headers=MERGE_PATCH),
        409,
        "agent_archived",
    )


def test_skill_authentication(skills_client: httpx.Client, base_url: str) -> None:
    if not auth_headers():
        pytest.skip("authentication disabled")
    skill = create_skill(skills_client)
    path = f"/skills/{skill['id']}"
    try:
        with httpx.Client(base_url=base_url) as client:
            for response in (
                client.get("/skills"),
                client.post("/skills", json={}),
                client.get(path),
                client.patch(path, json={}, headers=MERGE_PATCH),
                client.delete(path),
            ):
                assert_problem(response, 401, "unauthorized")
                assert response.headers["www-authenticate"].lower().startswith("bearer")
    finally:
        skills_client.delete(path)


def test_qualified_skill_attachments(skills_client: httpx.Client) -> None:
    client = skills_client
    if "skill-references" not in assert_json(client.get("/info"), 200, "info")["capabilities"]:
        pytest.skip("implementation does not advertise skill-references")

    first = create_skill(client, name=f"Review / %{uuid4().hex}")
    second = create_skill(client)
    assert first["skill_ref"] == "/" + first["name"].replace("%", "%25").replace(
        " ", "%20"
    ).replace("/", "%2F")
    ids = [second["id"], first["id"]]
    refs = [second["skill_ref"], first["skill_ref"]]
    backend_id = client.get("/backends").json()["backends"][0]["id"]
    agent = create_agent(client, backend_id, skill_refs=refs)
    path = f"/agents/{agent['id']}"
    try:
        assert agent["skill_ids"] == ids
        assert agent["skill_refs"] == refs
        for fields, status, code in (
            ({"skill_refs": None}, 400, "validation_error"),
            ({"skill_refs": [refs[0], refs[0]]}, 400, "validation_error"),
            ({"skill_refs": ["/non%2fcanonical"]}, 400, "validation_error"),
            ({"skill_refs": refs, "skill_ids": ids}, 400, "validation_error"),
            ({"skill_refs": [f"/unknown-{uuid4().hex}"]}, 404, "skill_not_found"),
        ):
            response = client.patch(
                settings_write_url(client, path),
                json={"name": "changed", **fields},
                headers=MERGE_PATCH,
            )
            assert_problem(response, status, code)
            assert assert_json(client.get(path), 200, "agent") == agent

        renamed = assert_json(
            client.patch(
                f"/skills/{first['id']}",
                json={"name": f"Renamed-{uuid4().hex}"},
                headers=MERGE_PATCH,
            ),
            200,
            "skill",
        )
        assert renamed["id"] == first["id"]
        assert renamed["skill_ref"] == f"/{renamed['name']}"
        refreshed = assert_json(client.get(path), 200, "agent")
        assert refreshed["skill_refs"] == [refs[0], renamed["skill_ref"]]
        assert refreshed["skill_ids"] == ids

        legacy = assert_json(
            client.patch(
                settings_write_url(client, path), json={"skill_ids": ids[::-1]}, headers=MERGE_PATCH
            ),
            200,
            "agent",
        )
        assert legacy["skill_ids"] == ids[::-1]
        assert legacy["skill_refs"] == [renamed["skill_ref"], refs[0]]
        detached = assert_json(
            client.patch(
                settings_write_url(client, path), json={"skill_refs": []}, headers=MERGE_PATCH
            ),
            200,
            "agent",
        )
        assert detached["skill_refs"] == detached["skill_ids"] == []
    finally:
        client.patch(settings_write_url(client, path), json={"skill_refs": []}, headers=MERGE_PATCH)
        client.post(path + "/archive")
        for skill_id in ids:
            client.delete(f"/skills/{skill_id}")
