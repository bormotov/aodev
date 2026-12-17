"""Black-box HTTP checks for `listBackendModels` and catalog-backed Agents."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from uuid import uuid4

import httpx
import jsonschema
import pytest
from conftest import auth_headers, settings_write_url
from test_agents import assert_json, assert_problem, create_agent, create_session
from test_system_configuration import SCHEMA_REGISTRY, _load_schema

CAPABILITY = "backend-model-catalog"
FIXTURE_URL_ENV = "CONFORMANCE_OLLAMA_FIXTURE_URL"
TURN_SCHEMA = _load_schema("turn")
EVENT_SCHEMA = _load_schema("event")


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
        settings_write_url(catalog_client, "/agents"),
        json={"name": f"Missing {uuid4().hex}", "backend_id": backend_id, "model": uuid4().hex},
    )
    assert_problem(missing, 400, "validation_error")
    assert "model" in missing.json()["errors"]


def _start_turn(client: httpx.Client, session_id: str) -> str:
    path = f"/sessions/{session_id}/turns"
    turn = assert_json(client.post(path, json={"text": "fixture turn"}), 202, "turn")
    return f"{path}/{turn['id']}"


def _turn_events(
    client: httpx.Client, turn_path: str, *, after: str | None = None
) -> list[tuple[str, dict]]:
    headers = {"Last-Event-ID": after} if after is not None else {}
    response = client.get(f"{turn_path}/events", headers=headers)
    assert response.status_code == 200, response.text
    return [
        (
            next(line[3:].strip() for line in frame.splitlines() if line.startswith("id:")),
            json.loads(data[5:]),
        )
        for frame in response.text.split("\n\n")
        for data in frame.splitlines()
        if data.startswith("data:")
    ]


def test_catalog_without_default_distinguishes_generation_failures(
    catalog_client: httpx.Client,
) -> None:
    fixture_url = os.environ.get(FIXTURE_URL_ENV)
    if not fixture_url:
        pytest.skip("requires local Ollama fixture")
    if "agents" not in catalog_client.get("/info").raise_for_status().json()["capabilities"]:
        pytest.skip("implementation does not advertise agents")
    backend_id = "conformance-ollama-no-default"
    backend_path = f"/backends/{backend_id}"
    backend = assert_json(catalog_client.get(backend_path), 200, "backend")
    assert backend["model"] is None
    assert backend["supports_model_catalog"] is True
    with httpx.Client(base_url=catalog_client.base_url, timeout=10) as anonymous:
        check = anonymous.post(f"{backend_path}/check").raise_for_status().json()
    assert check["ok"] is False
    assert all(word in check["detail"].lower() for word in ("default", "provider", "agent"))

    models = _read_catalog(catalog_client, backend_id)
    assert models
    assert all(model not in check["detail"] for model in models)
    choice = models[0]
    selected = create_agent(catalog_client, backend_id, model=choice)
    selected_session = create_session(catalog_client, agent_id=selected["id"])
    good_path = _start_turn(catalog_client, selected_session["id"])
    assert _turn_events(catalog_client, good_path)[-1][1]["type"] == "turn.finished"
    assert assert_json(catalog_client.get(good_path), 200, "turn")["status"] == "finished"

    inherited = create_agent(catalog_client, backend_id)
    inherited_session = create_session(catalog_client, agent_id=inherited["id"])
    with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
        requests = fixture.get("/requests").raise_for_status().json()["models"]
        assert requests[-1] == choice
        required_path = _start_turn(catalog_client, inherited_session["id"])
        required = _assert_model_turn_failure(catalog_client, required_path, "model_required")
        assert all(word in required.lower() for word in ("agent", "catalog", "default"))
        assert fixture.get("/requests").raise_for_status().json()["models"] == requests

        try:
            fixture.put("/catalog", json=models[1:]).raise_for_status()
            missing_path = _start_turn(catalog_client, selected_session["id"])
            missing = _assert_model_turn_failure(catalog_client, missing_path, "model_not_found")
            assert choice in missing
            assert fixture.get("/requests").raise_for_status().json()["models"] == [
                *requests,
                choice,
            ]
        finally:
            fixture.put("/catalog", json=models).raise_for_status()


def _assert_model_turn_failure(client: httpx.Client, path: str, kind: str) -> str:
    events = _turn_events(client, path)
    assert events[-1][1]["type"] == "turn.failed"
    terminal = events[-1][1]
    jsonschema.validate(terminal, EVENT_SCHEMA, registry=SCHEMA_REGISTRY)
    streamed = terminal["turn"]
    fetched = client.get(path).raise_for_status().json()
    jsonschema.validate(fetched, TURN_SCHEMA, registry=SCHEMA_REGISTRY)
    for field in ("id", "status", "reason", "error_kind", "detail", "source"):
        assert streamed[field] == fetched[field]
    assert fetched["status"] == "failed"
    assert fetched["reason"] == "backend_error"
    assert fetched["error_kind"] == kind
    assert _turn_events(client, path, after=events[-2][0]) == events[-1:]
    return fetched["detail"]
