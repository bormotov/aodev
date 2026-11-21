"""Conformance tests for the optional ``system-configuration`` capability.

These tests are capability-gated: when the server does not advertise
``system-configuration`` in ``/info`` capabilities they are skipped, keeping
older implementations compatible. They are implementation-agnostic and
exercise only the contract surface (OpenAPI + schemas).
"""

from __future__ import annotations

import json
import os
import pathlib

import jsonschema
import pytest
from conftest import auth_headers

CONFIGURATION_CAPABILITY = "system-configuration"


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


def _build_registry():
    from referencing import Registry, Resource

    schemas_dir = pathlib.Path(__file__).parent.parent.parent / "schemas"
    registry = Registry()
    for schema_path in sorted(schemas_dir.glob("*.json")):
        with open(schema_path) as fh:
            schema = json.load(fh)
        if "$id" in schema:
            registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    return registry


SCHEMA_REGISTRY = _build_registry()
CONFIG_SCHEMA = _load_schema("system_config.json")
SOURCES_SCHEMA = _load_schema("system_config_sources.json")


def _info(base_url: str) -> dict:
    import httpx

    response = httpx.get(f"{base_url}/info", timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def _supports_configuration(body: dict) -> bool:
    return CONFIGURATION_CAPABILITY in body.get("capabilities", [])


VALID_SOURCES = {"defaults", "managed", "config", "env", "cli"}
VALID_OPTION_SOURCES = {"default", "managed", "env", "cli"}


def test_system_configuration_skipped_when_capability_absent(base_url: str) -> None:
    """If the server does not advertise system-configuration, it is not applicable."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")


def test_system_config_requires_authentication(base_url: str) -> None:
    """Without credentials the protected config endpoint returns 401 when auth is enabled."""
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("authentication is not enabled; cannot assert 401")
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config", auth=False)
    assert response.status_code == 401, response.text
    assert "WWW-Authenticate" in response.headers, response.headers
    assert response.headers["WWW-Authenticate"].startswith("Bearer"), response.headers[
        "WWW-Authenticate"
    ]
    problem = response.json()
    assert "code" in problem, problem


def test_system_config_sources_requires_authentication(base_url: str) -> None:
    """Without credentials the protected sources endpoint returns 401 when auth is enabled."""
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("authentication is not enabled; cannot assert 401")
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources", auth=False)
    assert response.status_code == 401, response.text
    assert "WWW-Authenticate" in response.headers, response.headers
    assert response.headers["WWW-Authenticate"].startswith("Bearer"), response.headers[
        "WWW-Authenticate"
    ]
    problem = response.json()
    assert "code" in problem, problem


def test_system_config_returns_managed_path_and_options(base_url: str) -> None:
    """GET /v1/system/config returns managed_path and options with provenance."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert "managed_path" in payload, "missing managed_path"
    assert isinstance(payload["options"], list), "options must be a list"
    for option in payload["options"]:
        assert "key" in option, f"missing key in option {option!r}"
        assert isinstance(option["key"], list), f"key must be a list: {option!r}"
        assert "value" in option, f"missing value in option {option!r}"
        assert "source" in option, f"missing source in option {option!r}"


def test_system_config_response_validates_against_schema(base_url: str) -> None:
    """The /system/config response validates against the system-config schema."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    jsonschema.validate(response.json(), CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)


def test_system_config_option_provenance(base_url: str) -> None:
    """Each option reports a known winning source layer."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    payload = response.json()
    for option in payload["options"]:
        source = option["source"]
        assert source in VALID_OPTION_SOURCES or source.startswith("config:"), (
            f"unexpected source {source!r} for option {option.get('key')!r}"
        )


def test_system_config_sources_returns_ordered_layers(base_url: str) -> None:
    """GET /v1/system/config/sources returns layers lowest-to-highest priority."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload["sources"], list), "sources must be a list"
    assert payload["sources"], "sources must be non-empty"
    kinds = [entry["kind"] for entry in payload["sources"]]
    assert kinds[0] == "defaults", f"first source must be defaults, got {kinds[0]!r}"
    assert kinds[-1] == "cli", f"last source must be cli, got {kinds[-1]!r}"


def test_system_config_sources_response_validates_against_schema(base_url: str) -> None:
    """The /system/config/sources response validates against the system-config-sources schema."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources")
    assert response.status_code == 200, response.text
    jsonschema.validate(response.json(), SOURCES_SCHEMA, registry=SCHEMA_REGISTRY)


def test_system_config_source_kinds(base_url: str) -> None:
    """Each source entry reports a known layer kind."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources")
    assert response.status_code == 200, response.text
    payload = response.json()
    for entry in payload["sources"]:
        assert entry["kind"] in VALID_SOURCES, f"unknown source kind {entry['kind']!r}"
        assert "used" in entry, f"missing used flag in source {entry!r}"
        assert isinstance(entry["used"], bool), f"used must be boolean: {entry!r}"


def test_system_config_managed_path_agreement(base_url: str) -> None:
    """The managed path in /system/config agrees with the managed source entry."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    config_response = _get(base_url, "/system/config")
    assert config_response.status_code == 200, config_response.text
    config_payload = config_response.json()
    sources_response = _get(base_url, "/system/config/sources")
    assert sources_response.status_code == 200, sources_response.text
    sources_payload = sources_response.json()
    managed_path = config_payload.get("managed_path")
    managed_entries = [entry for entry in sources_payload["sources"] if entry["kind"] == "managed"]
    if managed_path is not None:
        assert managed_entries, "managed source entry expected when managed_path is set"
        entry_location = managed_entries[0].get("location")
        assert entry_location == managed_path, (
            f"managed location {entry_location!r} != managed_path {managed_path!r}"
        )
    else:
        assert not managed_entries or not managed_entries[0]["used"], (
            "managed source should be unused when no managed path"
        )


def test_info_advertises_system_configuration(base_url: str) -> None:
    """When both configuration routes are available, info advertises system-configuration."""
    body = _info(base_url)
    if CONFIGURATION_CAPABILITY in body.get("capabilities", []):
        config_response = _get(base_url, "/system/config")
        sources_response = _get(base_url, "/system/config/sources")
        assert config_response.status_code == 200, config_response.text
        assert sources_response.status_code == 200, sources_response.text
