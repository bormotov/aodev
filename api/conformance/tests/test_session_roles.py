"""Black-box tests of the optional session-roles capability."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from test_agent_roles import create_role, patch
from test_agents import MERGE_PATCH, assert_json, assert_problem, create_agent


@pytest.fixture
def session_roles_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        missing = {"sessions", "agents", "agent-roles", "session-roles"} - set(info["capabilities"])
        if missing:
            pytest.skip(f"implementation does not advertise {', '.join(sorted(missing))}")
        yield client


@pytest.fixture
def backend_id(session_roles_api: httpx.Client) -> str:
    response = session_roles_api.get("/backends")
    assert response.status_code == 200, response.text
    ids = [backend["id"] for backend in response.json()["backends"]]
    assert ids
    return "conformance" if "conformance" in ids else ids[0]


def create_session(client: httpx.Client, **payload: object) -> tuple[dict, httpx.Response]:
    response = client.post("/sessions", json=payload)
    session = assert_json(response, 201, "session")
    assert response.headers["location"].endswith(f"/sessions/{session['id']}")
    return session, response


def session_ids_for_agent(client: httpx.Client, agent_id: str) -> set[str]:
    """Page every session referencing an agent, to prove failed creates store nothing."""
    return {item["id"] for item in sessions_for_agent(client, agent_id)}


def sessions_for_agent(client: httpx.Client, agent_id: str) -> list[dict]:
    items: list[dict] = []
    params: dict[str, str | int] = {"limit": 1, "agent_id": agent_id}
    while True:
        response = client.get("/sessions", params=params)
        assert response.status_code == 200, response.text
        page = response.json()
        items.extend(page["items"])
        if page["next_cursor"] is None:
            return items
        params["cursor"] = page["next_cursor"]


def archive_role(client: httpx.Client, role_id: str) -> dict:
    return assert_json(client.post(f"/roles/{role_id}/archive"), 200, "role")


def restore_role(client: httpx.Client, role_id: str, name: str) -> dict:
    return assert_json(client.post(f"/roles/{role_id}/restore", json={"name": name}), 200, "role")


def test_create_session_with_roles_in_both_modes(
    session_roles_api: httpx.Client, backend_id: str
) -> None:
    client = session_roles_api
    role_a = create_role(client)
    role_b = create_role(client)
    agent = create_agent(client, backend_id)

    session, _ = create_session(
        client, agent_id=agent["id"], session_role_ids=[role_a["id"], role_b["id"], role_a["id"]]
    )
    assert session["session_role_ids"] == [role_a["id"], role_b["id"]]
    assert session["agent_role_ids"] == []
    assert session["unavailable_session_role_ids"] == []
    assert session["agent"]["backend_id"] == agent["backend_id"]
    assert session["agent"]["max_steps"] == agent["max_steps"]

    inline, _ = create_session(client, backend_id=backend_id, session_role_ids=[role_b["id"]])
    assert inline["session_role_ids"] == [role_b["id"]]
    assert inline["agent_role_ids"] == []
    assert inline["unavailable_session_role_ids"] == []

    for created in (session, inline):
        read = assert_json(client.get(f"/sessions/{created['id']}"), 200, "session")
        assert read == created


def test_create_session_without_roles_reports_empty_lists(
    session_roles_api: httpx.Client, backend_id: str
) -> None:
    client = session_roles_api
    agent = create_agent(client, backend_id)
    reference, _ = create_session(client, agent_id=agent["id"])
    inline, _ = create_session(client, backend_id=backend_id)
    for session in (reference, inline):
        assert session["session_role_ids"] == []
        assert session["unavailable_session_role_ids"] == []
        assert session["agent_role_ids"] == []


@pytest.mark.parametrize(
    "selection",
    (None, "role-1", [123], ["bad id!"], {"role-1": True}),
)
def test_reject_malformed_session_role_selections(
    session_roles_api: httpx.Client, backend_id: str, selection: object
) -> None:
    client = session_roles_api
    agent = create_agent(client, backend_id)
    before = session_ids_for_agent(client, agent["id"])
    assert_problem(
        client.post("/sessions", json={"agent_id": agent["id"], "session_role_ids": selection}),
        400,
        "validation_error",
    )
    assert_problem(
        client.post("/sessions", json={"backend_id": backend_id, "session_role_ids": selection}),
        400,
        "validation_error",
    )
    assert session_ids_for_agent(client, agent["id"]) == before


def test_create_session_rejects_unavailable_roles_atomically(
    session_roles_api: httpx.Client, backend_id: str
) -> None:
    client = session_roles_api
    agent = create_agent(client, backend_id)
    valid = create_role(client)
    missing = f"missing-{uuid4().hex}"
    archived = create_role(client)
    archive_role(client, archived["id"])
    before = session_ids_for_agent(client, agent["id"])

    assert_problem(
        client.post("/sessions", json={"agent_id": agent["id"], "session_role_ids": [missing]}),
        404,
        "role_not_found",
    )
    assert_problem(
        client.post(
            "/sessions",
            json={"agent_id": agent["id"], "session_role_ids": [valid["id"], archived["id"]]},
        ),
        409,
        "role_archived",
    )
    assert session_ids_for_agent(client, agent["id"]) == before
    restore_role(client, archived["id"], archived["name"])


def test_agent_and_session_sources_stay_separate(
    session_roles_api: httpx.Client, backend_id: str
) -> None:
    client = session_roles_api
    role_a = create_role(client)
    role_b = create_role(client)
    agent = create_agent(client, backend_id, settings={"role_id": role_a["id"]})
    session, _ = create_session(client, agent_id=agent["id"], session_role_ids=[role_a["id"]])
    path = f"/sessions/{session['id']}"
    assert session["agent_role_ids"] == [role_a["id"]]
    assert session["session_role_ids"] == [role_a["id"]]

    assert_json(
        patch(client, f"/agents/{agent['id']}", settings={"role_id": role_b["id"]}), 200, "agent"
    )
    read = assert_json(client.get(path), 200, "session")
    assert read["agent_role_ids"] == [role_b["id"]]
    assert read["session_role_ids"] == [role_a["id"]]

    assert_json(patch(client, f"/agents/{agent['id']}", settings={"role_id": None}), 200, "agent")
    renamed = assert_json(
        client.patch(path, json={"title": "Kept"}, headers=MERGE_PATCH), 200, "session"
    )
    assert renamed["title"] == "Kept"
    assert renamed["agent_role_ids"] == []
    assert renamed["session_role_ids"] == [role_a["id"]]

    page = sessions_for_agent(client, agent["id"])
    assert [item for item in page if item["id"] == session["id"]] == [renamed]


def test_archived_session_role_is_reported_and_restorable(
    session_roles_api: httpx.Client, backend_id: str
) -> None:
    client = session_roles_api
    role = create_role(client)
    agent = create_agent(client, backend_id)
    session, _ = create_session(client, agent_id=agent["id"], session_role_ids=[role["id"]])
    path = f"/sessions/{session['id']}"

    archive_role(client, role["id"])
    unavailable = assert_json(client.get(path), 200, "session")
    assert unavailable["session_role_ids"] == [role["id"]]
    assert unavailable["unavailable_session_role_ids"] == [role["id"]]
    assert unavailable["agent_role_ids"] == []
    renamed = assert_json(
        client.patch(path, json={"title": "Still here"}, headers=MERGE_PATCH), 200, "session"
    )
    assert renamed["unavailable_session_role_ids"] == [role["id"]]

    restore_role(client, role["id"], role["name"])
    restored = assert_json(client.get(path), 200, "session")
    assert restored["session_role_ids"] == [role["id"]]
    assert restored["unavailable_session_role_ids"] == []


def test_session_assignments_are_immutable(
    session_roles_api: httpx.Client, backend_id: str
) -> None:
    client = session_roles_api
    role_a = create_role(client)
    role_b = create_role(client)
    agent = create_agent(client, backend_id)
    session, _ = create_session(client, agent_id=agent["id"], session_role_ids=[role_a["id"]])
    path = f"/sessions/{session['id']}"

    assert_problem(
        client.patch(path, json={"session_role_ids": [role_b["id"]]}, headers=MERGE_PATCH),
        400,
        "validation_error",
    )
    assert_problem(
        client.patch(path, json={"agent_role_ids": [role_b["id"]]}, headers=MERGE_PATCH),
        400,
        "validation_error",
    )
    assert assert_json(client.get(path), 200, "session") == session
