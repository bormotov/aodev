"""HTTP-only installation coverage.

For the ownership case, supply CONFORMANCE_SECOND_VIEWER_TOKEN and
CONFORMANCE_SKILL_INSTALL_FIXTURE_URL. The URL must resolve through the
implementation's deterministic upstream fixture.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from test_agents import assert_json, assert_problem

OPERATIONS = [
    ("listSkillInstallTargets", "GET", "/skill-install-targets"),
    ("createSkillInstallPreview", "POST", "/skill-install-previews"),
    ("confirmSkillInstallPreview", "POST", "/skill-install-previews/missing/confirm"),
    ("cancelSkillInstallPreview", "DELETE", "/skill-install-previews/missing"),
]
SYSTEM = {"kind": "system"}
SOURCE = "https://github.com/example/skill-fixture"


@pytest.fixture
def client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as session:
        yield session


@pytest.fixture
def installer(client: httpx.Client) -> httpx.Client:
    info = assert_json(client.get("/info"), 200, "info")
    if "skill-installation" not in info["capabilities"]:
        pytest.skip("implementation does not advertise skill-installation")
    return client


def test_install_routes_match_advertised_capability(client: httpx.Client) -> None:
    info = assert_json(client.get("/info"), 200, "info")
    if "skill-installation" in info["capabilities"]:
        assert "skills" in info["capabilities"]
        assert_json(client.get("/skill-install-targets"), 200, "skill_install_targets")
    else:
        for operation, method, path in OPERATIONS:
            assert client.request(method, path, json={}).status_code == 404, operation


def test_install_operations_require_bearer_auth(installer: httpx.Client) -> None:
    if not auth_headers():
        pytest.skip("CONFORMANCE_TOKEN is not configured")
    with httpx.Client(base_url=installer.base_url, timeout=10) as anonymous:
        for operation, method, path in OPERATIONS:
            response = anonymous.request(method, path, json={})
            assert_problem(response, 401, "unauthorized")
            assert response.headers["www-authenticate"].lower().startswith("bearer"), operation


def test_install_targets_are_limited_to_system_and_active_workspace(
    installer: httpx.Client,
) -> None:
    info = assert_json(installer.get("/info"), 200, "info")
    items = assert_json(installer.get("/skill-install-targets"), 200, "skill_install_targets")[
        "items"
    ]
    assert [item["kind"] for item in items].count("system") == 1
    workspaces = [item for item in items if item["kind"] == "workspace"]
    assert len(workspaces) <= 1
    if "active_workspace_id" in info and workspaces:
        assert workspaces[0]["workspace_id"] == info["active_workspace_id"]

    unknown = {"kind": "workspace", "workspace_id": uuid4().hex}
    assert_problem(
        installer.post("/skill-install-previews", json={"source_url": SOURCE, "target": unknown}),
        400,
        "validation_error",
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"source_url": 1, "target": SYSTEM},
        {"source_url": "https://example.invalid/skill", "target": SYSTEM},
        {"source_url": SOURCE, "target": {"kind": "system", "workspace_id": "unexpected"}},
        {"source_url": SOURCE, "target": {"kind": "workspace", "path": "/somewhere"}},
        {"source_url": SOURCE, "target": {"kind": "project", "workspace_id": "workspace"}},
        {"source_url": SOURCE, "target": SYSTEM, "replace": True},
    ],
)
def test_invalid_preview_requests(installer: httpx.Client, payload: dict) -> None:
    assert_problem(installer.post("/skill-install-previews", json=payload), 400, "validation_error")


def test_confirm_requires_action_and_unknown_previews_are_hidden(installer: httpx.Client) -> None:
    path = f"/skill-install-previews/{uuid4().hex}"
    for payload in ({}, {"action": "cancel"}, {"action": "create", "target": SYSTEM}):
        assert_problem(installer.post(f"{path}/confirm", json=payload), 400, "validation_error")
    assert_problem(
        installer.post(f"{path}/confirm", json={"action": "create"}),
        404,
        "skill_install_preview_not_found",
    )
    assert_problem(installer.delete(path), 404, "skill_install_preview_not_found")


def test_preview_is_private_to_its_viewer(installer: httpx.Client) -> None:
    token = os.environ.get("CONFORMANCE_SECOND_VIEWER_TOKEN")
    source_url = os.environ.get("CONFORMANCE_SKILL_INSTALL_FIXTURE_URL")
    if not token or not source_url:
        pytest.skip("requires a second viewer and a deterministic upstream Skill fixture")
    with httpx.Client(
        base_url=installer.base_url, headers={"Authorization": f"Bearer {token}"}, timeout=10
    ) as other:
        viewers = [c.get("/me") for c in (installer, other)]
        assert all(response.status_code == 200 for response in viewers)
        identities = {(item["kind"], item["id"]) for item in (r.json() for r in viewers)}
        if len(identities) == 1:
            pytest.skip("the implementation uses a single viewer identity")
        review = assert_json(
            installer.post(
                "/skill-install-previews", json={"source_url": source_url, "target": SYSTEM}
            ),
            201,
            "skill_install_preview",
        )
        path = f"/skill-install-previews/{review['id']}"
        try:
            assert_problem(
                other.post(f"{path}/confirm", json={"action": "create"}),
                404,
                "skill_install_preview_not_found",
            )
            assert_problem(other.delete(path), 404, "skill_install_preview_not_found")
        finally:
            assert installer.delete(path).status_code == 204
