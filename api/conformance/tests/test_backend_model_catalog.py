"""Black-box HTTP checks for `listBackendModels` and catalog-backed Agents."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from test_agents import assert_json, assert_problem, create_agent, create_session

CAPABILITY = "backend-model-catalog"
FIXTURE_URL_ENV = "CONFORMANCE_OLLAMA_FIXTURE_URL"


@pytest.fixture
def catalog_client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if CAPABILITY not in info["capabilities"]:
            pytest.skip("implementation does not advertise backend model catalogs")
        yield client


@pytest.fixture
def catalog_backend(catalog_client: httpx.Client) -> dict:
    backends = catalog_client.get("/backends").raise_for_status().json()["backends"]
    if os.environ.get(FIXTURE_URL_ENV):
        backend = next(item for item in backends if item["id"] == "conformance-ollama")
        assert backend.get("supports_model_catalog") is True
    else:
        backend = next((item for item in backends if item.get("supports_model_catalog")), None)
        if backend is None:
            pytest.skip("no backend with model discovery is configured")
    detail = assert_json(catalog_client.get(f"/backends/{backend['id']}"), 200, "backend")
    assert detail["supports_model_catalog"] is True
    return backend


def _read_catalog(client: httpx.Client, backend_id: str) -> list[str]:
    response = client.get(f"/backends/{backend_id}/models")
    body = assert_json(response, 200, "backend_model_catalog")
    assert response.headers["cache-control"] == "no-store"
    models = [item["id"] for item in body["models"]]
    assert models == sorted(set(models))
    return models


@pytest.mark.skipif(not os.environ.get(FIXTURE_URL_ENV), reason="requires local Ollama fixture")
def test_local_catalog_profile_advertises_capability(base_url: str) -> None:
    response = httpx.get(f"{base_url}/info", timeout=10)
    info = assert_json(response, 200, "info")
    assert CAPABILITY in info["capabilities"]


def test_list_backend_models(catalog_client: httpx.Client, catalog_backend: dict) -> None:
    _read_catalog(catalog_client, catalog_backend["id"])


def test_catalog_refresh_observes_provider_changes(
    catalog_client: httpx.Client, catalog_backend: dict
) -> None:
    fixture_url = os.environ.get(FIXTURE_URL_ENV)
    if not fixture_url:
        pytest.skip("requires local Ollama fixture")
    with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
        tags = fixture.get("/api/tags").raise_for_status().json()
        original = [entry["name"] for entry in tags["models"]]
        assert len(original) >= 2
        backend_id = catalog_backend["id"]
        assert _read_catalog(catalog_client, backend_id) == sorted(original)
        try:
            new_models = [original[0], "fixture-added:7b"]
            assert fixture.put("/catalog", json=new_models).status_code == 204
            assert _read_catalog(catalog_client, backend_id) == sorted(new_models)
            assert fixture.put("/catalog", json=[]).status_code == 204
            assert _read_catalog(catalog_client, backend_id) == []
        finally:
            assert fixture.put("/catalog", json=original).status_code == 204


def test_catalog_requires_bearer_token(catalog_client: httpx.Client, catalog_backend: dict) -> None:
    if not auth_headers():
        pytest.skip("requires configured bearer authentication")
    path = f"/backends/{catalog_backend['id']}/models"
    with httpx.Client(base_url=catalog_client.base_url, timeout=10) as anonymous:
        for headers in ({}, {"Authorization": "Bearer invalid-" + uuid4().hex}):
            response = anonymous.get(path, headers=headers)
            assert_problem(response, 401, "unauthorized")
            assert response.headers["www-authenticate"].lower().startswith("bearer")


def test_unknown_backend_catalog(catalog_client: httpx.Client) -> None:
    assert_problem(
        catalog_client.get(f"/backends/unknown-{uuid4().hex}/models"), 404, "backend_not_found"
    )


def test_unsupported_backend_catalog(catalog_client: httpx.Client) -> None:
    backends = catalog_client.get("/backends").raise_for_status().json()["backends"]
    unsupported = next((item for item in backends if not item.get("supports_model_catalog")), None)
    if unsupported is None:
        pytest.skip("no backend without model discovery is configured")
    assert_problem(
        catalog_client.get(f"/backends/{unsupported['id']}/models"),
        404,
        "backend_model_catalog_unsupported",
    )


def test_agent_captures_catalog_model(catalog_client: httpx.Client, catalog_backend: dict) -> None:
    fixture_url = os.environ.get(FIXTURE_URL_ENV)
    info = catalog_client.get("/info").raise_for_status().json()
    if "agents" not in info["capabilities"]:
        pytest.skip("implementation does not advertise agents")
    backend_id = catalog_backend["id"]
    original_models: list[str] | None = None
    if fixture_url:
        with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
            tags = fixture.get("/api/tags").raise_for_status().json()
            original_models = [entry["name"] for entry in tags["models"]]
            selected = "fixture-selected:12b"
            assert fixture.put("/catalog", json=[original_models[0], selected]).status_code == 204
    models = _read_catalog(catalog_client, backend_id)
    alternate = (
        "fixture-selected:12b"
        if fixture_url
        else next((model for model in models if model != catalog_backend.get("model")), None)
    )
    if alternate is None:
        if os.environ.get(FIXTURE_URL_ENV):
            pytest.fail("Ollama fixture must provide an alternate model")
        pytest.skip("catalog does not contain an alternate model")
    agent = create_agent(catalog_client, backend_id, model=alternate)
    assert agent["model"] == alternate
    session = create_session(catalog_client, agent_id=agent["id"])
    assert session["agent"]["model"] == alternate

    if fixture_url:
        try:
            turn_response = catalog_client.post(
                f"/sessions/{session['id']}/turns", json={"text": "catalog model turn"}
            )
            turn = assert_json(turn_response, 202, "turn")
            deadline = time.monotonic() + 10
            while turn["status"] == "running" and time.monotonic() < deadline:
                time.sleep(0.05)
                turn = assert_json(
                    catalog_client.get(f"/sessions/{session['id']}/turns/{turn['id']}"),
                    200,
                    "turn",
                )
            assert turn["status"] == "finished"
            with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
                requests = fixture.get("/requests").raise_for_status().json()["models"]
            assert alternate in requests
        finally:
            with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
                assert fixture.put("/catalog", json=original_models).status_code == 204

    missing = catalog_client.post(
        "/agents",
        json={"name": f"Missing {uuid4().hex}", "backend_id": backend_id, "model": uuid4().hex},
    )
    assert_problem(missing, 400, "validation_error")
    assert "model" in missing.json()["errors"]
