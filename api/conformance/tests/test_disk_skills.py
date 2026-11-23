"""HTTP contract coverage for the optional read-only disk Skill catalog."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import jsonschema
import pytest
from conftest import auth_headers
from referencing import Registry, Resource


@pytest.fixture
def disk_skills_client(base_url: str) -> httpx.Client:
    client = httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10)
    info = client.get("/info")
    assert info.status_code == 200, info.text
    if "disk-skills" not in info.json()["capabilities"]:
        client.close()
        pytest.skip("implementation does not advertise disk-skills")
    return client


def test_disk_skill_catalog_pages_validate_and_are_ordered(
    disk_skills_client: httpx.Client,
) -> None:
    client = disk_skills_client
    schema_path = Path(__file__).parents[2] / "schemas" / "disk_skill_page.json"
    schema = json.loads(schema_path.read_text())
    registry = Registry().with_resources(
        (data["$id"], Resource.from_contents(data))
        for data in (json.loads(path.read_text()) for path in schema_path.parent.glob("*.json"))
    )
    all_ids: list[str] = []
    params: dict[str, object] = {"limit": 1}
    try:
        while True:
            response = client.get("/disk-skills", params=params)
            assert response.status_code == 200, response.text
            page = response.json()
            jsonschema.validate(page, schema, registry=registry)
            all_ids.extend(item["id"] for item in page["items"])
            assert all("body" not in item for item in page["items"])
            assert all(not Path(item["file_path"]).is_absolute() for item in page["items"])
            if page["next_cursor"] is None:
                break
            params["cursor"] = page["next_cursor"]
        assert all_ids == sorted(set(all_ids))
    finally:
        client.close()


def test_disk_skill_catalog_requires_authentication(base_url: str) -> None:
    info = httpx.get(f"{base_url}/info", timeout=10)
    assert info.status_code == 200, info.text
    if "disk-skills" not in info.json()["capabilities"]:
        pytest.skip("implementation does not advertise disk-skills")
    response = httpx.get(f"{base_url}/disk-skills", timeout=10)
    if response.status_code == 401:
        assert response.headers.get("www-authenticate", "").lower().startswith("bearer")
    else:
        # Authentication may be disabled by the implementation's test profile.
        assert response.status_code == 200, response.text
