"""Conformance tests for the optional ``system-inventory`` capability.

These tests are capability-gated: when the server does not advertise
``system-inventory`` in ``/info`` capabilities they are skipped, keeping older
implementations compatible. They are implementation-agnostic and exercise only
the contract surface (OpenAPI + schemas).
"""

from __future__ import annotations

import json
import os
import pathlib

import jsonschema
import pytest
from conftest import auth_headers


def _get(base_url: str, path: str, headers: dict | None = None, *, auth: bool = True) -> object:
    import httpx

    request_headers = auth_headers() if auth else {}
    if headers:
        request_headers.update(headers)
    response = httpx.get(f"{base_url}{path}", headers=request_headers, timeout=10.0)
    return response


def _load_schema(name: str) -> dict:
    if not name.endswith(".json"):
        name = f"{name}.json"
    path = pathlib.Path(__file__).parent.parent.parent / "schemas" / name
    with open(path) as fh:
        return json.load(fh)


INVENTORY_SCHEMA = _load_schema("inventory.json")


def _info(base_url: str) -> dict:
    import httpx

    response = httpx.get(f"{base_url}/info", timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def _supports_inventory(body: dict) -> bool:
    return "system-inventory" in body.get("capabilities", [])


def test_inventory_skipped_when_capability_absent(base_url: str) -> None:
    """If the server does not advertise system-inventory, inventory is not applicable."""
    body = _info(base_url)
    if not _supports_inventory(body):
        pytest.skip("server does not advertise system-inventory capability")


def test_inventory_requires_authentication(base_url: str) -> None:
    """Without credentials the protected inventory endpoint returns 401 when auth is enabled."""
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("authentication is not enabled; cannot assert 401")
    body = _info(base_url)
    if not _supports_inventory(body):
        pytest.skip("server does not advertise system-inventory capability")
    response = _get(base_url, "/inventory", auth=False)
    assert response.status_code == 401, response.text
    assert "code" in response.json()


def test_inventory_returns_components(base_url: str) -> None:
    """GET /v1/inventory returns storage, memory, backends, tools and config."""
    body = _info(base_url)
    if not _supports_inventory(body):
        pytest.skip("server does not advertise system-inventory capability")
    response = _get(base_url, "/inventory")
    assert response.status_code == 200, response.text
    payload = response.json()
    for key in ("storage", "memory", "backends", "tools", "config"):
        assert key in payload, f"missing inventory field {key!r}"
    assert isinstance(payload["backends"], list)
    assert isinstance(payload["tools"], list)
    assert isinstance(payload["config"], dict)


def test_inventory_response_validates_against_schema(base_url: str) -> None:
    """The inventory response validates against the inventory schema."""
    body = _info(base_url)
    if not _supports_inventory(body):
        pytest.skip("server does not advertise system-inventory capability")
    response = _get(base_url, "/inventory")
    assert response.status_code == 200, response.text
    jsonschema.validate(response.json(), INVENTORY_SCHEMA)


def test_inventory_config_source_is_consistent(base_url: str) -> None:
    """The config source is one of file/defaults/unavailable with consistent nulls."""
    body = _info(base_url)
    if not _supports_inventory(body):
        pytest.skip("server does not advertise system-inventory capability")
    response = _get(base_url, "/inventory")
    assert response.status_code == 200, response.text
    config = response.json()["config"]
    assert config["source"] in ("file", "defaults", "unavailable")
    if config["source"] == "defaults":
        assert config["file"] is None
        assert config["contents"] is None
    if config["source"] == "unavailable":
        assert config["contents"] is None
