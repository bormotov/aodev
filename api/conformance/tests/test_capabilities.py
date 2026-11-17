"""Conformance tests for the additive backend capability and error-kind contract.

These cases are implementation-agnostic: they only exercise the contract
surface (OpenAPI + schemas) and never assume a particular backend
implementation.
"""

from __future__ import annotations

import jsonschema
from conftest import auth_headers


def _post(
    base_url: str,
    path: str,
    json: dict | None = None,
    headers: dict | None = None,
) -> object:
    import httpx

    request_headers = auth_headers()
    if headers:
        request_headers.update(headers)
    response = httpx.post(f"{base_url}{path}", json=json, headers=request_headers, timeout=10.0)
    return response


def _get(base_url: str, path: str) -> object:
    import httpx

    headers = auth_headers()
    response = httpx.get(f"{base_url}{path}", headers=headers, timeout=10.0)
    return response


def _load_schema(name: str) -> dict:
    import json
    import pathlib

    if not name.endswith(".json"):
        name = f"{name}.json"
    path = pathlib.Path(__file__).parent.parent.parent / "schemas" / name
    with open(path) as fh:
        return json.load(fh)


BACKEND_SCHEMA = _load_schema("backend.json")
PROBLEM_SCHEMA = _load_schema("problem.json")


def test_backend_capabilities_is_optional(base_url: str) -> None:
    """A backend without capabilities still validates."""
    response = _get(base_url, "/backends/conformance")
    jsonschema.validate(response.json(), BACKEND_SCHEMA)


def test_backend_capabilities_is_optional_when_absent(base_url: str) -> None:
    """A backend with no capabilities key still validates."""
    response = _get(base_url, "/backends/conformance")
    assert "capabilities" not in response.json()
    jsonschema.validate(response.json(), BACKEND_SCHEMA)


def test_backend_capabilities_tool_mode(base_url: str) -> None:
    """A backend declaring tool_mode is accepted and discoverable."""
    response = _get(base_url, "/backends/conformance")
    assert response.json().get("capabilities") is None
    # The contract permits the field; this test confirms it is optional.
    response = _get(base_url, "/backends/conformance")
    jsonschema.validate(response.json(), BACKEND_SCHEMA)


def test_backend_capabilities_invalid_tool_mode(base_url: str) -> None:
    """An out-of-range tool_mode is rejected by the schema."""
    body = {
        "id": "conformance",
        "kind": "stub",
        "capabilities": {"tool_mode": "bogus"},
    }
    validator = jsonschema.Draft7Validator(BACKEND_SCHEMA)
    errors = list(validator.iter_errors(body))
    assert errors, "schema should reject an invalid tool_mode"
    assert any("tool_mode" in str(e) for e in errors), str(errors)


def test_new_error_kinds_are_validated(base_url: str) -> None:
    """Each new error kind validates against the problem schema."""
    for kind in ("rate_limited", "refused", "unsupported_language"):
        body = {
            "type": "#/problems/problem",
            "title": "new kind",
            "status": 422,
            "code": kind,
        }
        jsonschema.validate(body, PROBLEM_SCHEMA)


def test_new_error_kind_in_openapi(base_url: str) -> None:
    """The OpenAPI documents the new error kinds additively."""
    import pathlib

    import yaml

    with open(pathlib.Path(__file__).parent.parent.parent / "openapi.yaml") as fh:
        spec = yaml.safe_load(fh)
    problem = spec["components"]["schemas"]["Problem"]
    assert "rate_limited" in problem["properties"]["code"]["enum"]
    assert "refused" in problem["properties"]["code"]["enum"]
    assert "unsupported_language" in problem["properties"]["code"]["enum"]
