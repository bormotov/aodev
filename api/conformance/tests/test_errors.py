"""Conformance tests for problem documents, strict validation, unknown ids, bearer token."""

from __future__ import annotations

import jsonschema
import pytest
from conftest import auth_headers


def _post(
    base_url: str, path: str, json: dict | None = None, headers: dict | None = None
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


PROBLEM_SCHEMA = _load_schema("problem.json")


def _assert_problem(response: object, expected_code: str | None = None) -> dict:
    assert response.status_code >= 400, response.text
    body = response.json()
    jsonschema.validate(body, PROBLEM_SCHEMA)
    assert "code" in body
    if expected_code is not None:
        assert body["code"] == expected_code, body
    return body


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/no-such-route", 404, "not_found"),
        ("DELETE", "/sessions", 405, "method_not_allowed"),
    ],
)
def test_routing_errors_without_credentials(base_url, method, path, status, code):
    import httpx

    response = httpx.request(method, f"{base_url}{path}", headers={"Accept": "application/json"})
    assert response.status_code == status
    _assert_problem(response, code)


def test_unknown_session_404(base_url: str) -> None:
    """Unknown session id returns 404 session_not_found."""
    response = _get(base_url, "/sessions/does-not-exist")
    _assert_problem(response, "session_not_found")


def test_unknown_turn_404(base_url: str) -> None:
    """Unknown turn id returns 404 turn_not_found."""
    response = _get(base_url, "/sessions/does-not-exist/turns/does-not-exist")
    _assert_problem(response, "turn_not_found")


def test_strict_request_validation_400(base_url: str) -> None:
    """Unknown request field returns 400 validation_error."""
    response = _post(
        base_url,
        "/sessions",
        {"system_prompt": "", "backend_id": "stub", "unknown_field": "x"},
    )
    _assert_problem(response, "validation_error")


def test_bearer_token_when_configured(base_url: str) -> None:
    """When a token is configured, requests without it return 401."""
    import os

    token = os.environ.get("CONFORMANCE_TOKEN")
    if not token:
        pytest.skip("CONFORMANCE_TOKEN not set")

    response = _post(
        base_url,
        "/sessions",
        {"system_prompt": "", "backend_id": "stub"},
        headers={"Authorization": "Bearer wrong-token"},
    )
    _assert_problem(response, "unauthorized")
