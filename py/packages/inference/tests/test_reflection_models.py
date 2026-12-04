"""Model catalog and readiness checks for the Reflection backend."""

from __future__ import annotations

import httpx
import pytest
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_inference.reflection.backend import ReflectionBackend


def make_backend(**kwargs) -> ReflectionBackend:
    defaults = {
        "backend_id": "reflection",
        "model": "Beam-1.0-501B-A23B",
        "api_key": "secret-key",
    }
    defaults.update(kwargs)
    return ReflectionBackend(**defaults)


def json_transport(handler):
    return httpx.MockTransport(handler)


async def test_list_models_returns_sorted_deduplicated_ids() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == "https://api.reflection.ai/openai/v1/models"
        assert request.headers["authorization"] == "Bearer secret-key"
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {"id": "zeta-model", "object": "model"},
                    {"id": "alpha-model", "object": "model"},
                    {"id": "zeta-model", "object": "model"},
                ],
            },
            request=request,
        )

    backend = make_backend(transport=json_transport(handler))
    assert await backend.list_models() == ("alpha-model", "zeta-model")


async def test_list_models_empty_catalog_succeeds() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"object": "list", "data": []}, request=request)

    backend = make_backend(transport=json_transport(handler))
    assert await backend.list_models() == ()


async def test_list_models_preserves_exact_ids_including_restricted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "Early-Access-Model", "availability": "restricted"},
                    {"id": "beam-2", "availability": "open"},
                ]
            },
            request=request,
        )

    backend = make_backend(transport=json_transport(handler))
    models = await backend.list_models()
    assert "Early-Access-Model" in models
    assert models == ("Early-Access-Model", "beam-2")


async def test_list_models_malformed_catalog_fails() -> None:
    cases = [
        {"data": "not-a-list"},
        {"data": [{"object": "model"}]},
        {"data": [42]},
        {"object": "list"},
    ]
    for payload in cases:

        def handler(request: httpx.Request, payload=payload) -> httpx.Response:
            return httpx.Response(200, json=payload, request=request)

        backend = make_backend(transport=json_transport(handler))
        with pytest.raises(BackendError) as excinfo:
            await backend.list_models()
        assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_list_models_invalid_json_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{broken", request=request)

    backend = make_backend(transport=json_transport(handler))
    with pytest.raises(BackendError) as excinfo:
        await backend.list_models()
    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_list_models_without_default_still_works() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "beam-1"}]}, request=request)

    backend = make_backend(model=None, transport=json_transport(handler))
    assert await backend.list_models() == ("beam-1",)


async def test_check_probes_configured_default_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == ("https://api.reflection.ai/openai/v1/models/Beam-1.0-501B-A23B")
        return httpx.Response(
            200,
            json={"id": "Beam-1.0-501B-A23B", "object": "model"},
            request=request,
        )

    backend = make_backend(transport=json_transport(handler))
    status = await backend.check()
    assert status.ok is True
    assert "Beam-1.0-501B-A23B" in status.detail


async def test_check_url_encodes_model_id() -> None:
    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, json={"id": "models/with spaces"}, request=request)

    backend = make_backend(model="models/with spaces", transport=json_transport(handler))
    await backend.check()
    assert seen_urls == ["https://api.reflection.ai/openai/v1/models/models%2Fwith%20spaces"]


async def test_check_reports_missing_default_without_network() -> None:
    contacted = []

    def handler(request: httpx.Request) -> httpx.Response:
        contacted.append(request)
        return httpx.Response(200, json={}, request=request)

    backend = make_backend(model=None, transport=json_transport(handler))
    status = await backend.check()
    assert status.ok is False
    assert "not configured" in status.detail
    assert "did not probe the provider" in status.detail
    assert contacted == []


async def test_check_fails_when_model_missing_or_inaccessible() -> None:
    # 404 model metadata → readiness failure with safe diagnostic.
    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"error": {"code": "model_not_found", "type": "invalid_request_error"}},
            request=request,
        )

    backend = make_backend(transport=json_transport(not_found))
    status = await backend.check()
    assert status.ok is False
    assert "Beam-1.0-501B-A23B" in status.detail
    assert "change the backend default" in status.detail

    # Successful probe that does not identify the requested model → failure.
    def wrong_model(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "other-model"}, request=request)

    backend = make_backend(transport=json_transport(wrong_model))
    status = await backend.check()
    assert status.ok is False
    assert "other-model" not in status.detail

    def access_denied(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="private upstream message", request=request)

    backend = make_backend(transport=json_transport(access_denied))
    status = await backend.check()
    assert status.ok is False
    assert "Verify the API key and permissions" in status.detail
    assert "private upstream message" not in status.detail

    # Connection failure → readiness failure, no exception.
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    backend = make_backend(transport=json_transport(refuse))
    status = await backend.check()
    assert status.ok is False
