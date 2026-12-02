"""Error classification for the Reflection backend.

Every public detail must be built from fixed local text and safe status
metadata: mocked provider payloads carry marker values that must never
appear in public errors or logs.
"""

from __future__ import annotations

import json

import httpx
import pytest
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_inference.reflection.backend import (
    ReflectionBackend,
    classify_http_error,
    classify_stream_error,
)
from loguru import logger

SECRET_MARKER = "sk-marker-CREDENTIAL-VALUE"
PROVIDER_MARKER = "provider-payload-MARKER-XYZZY"


def make_backend(**kwargs) -> ReflectionBackend:
    defaults = {
        "backend_id": "reflection",
        "model": "Beam-1.0-501B-A23B",
        "api_key": SECRET_MARKER,
    }
    defaults.update(kwargs)
    return ReflectionBackend(**defaults)


def error_transport(status: int, payload: dict):
    content = json.dumps(payload).encode()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            stream=httpx.ByteStream(content),
            headers={"content-type": "application/json"},
            request=request,
        )

    return httpx.MockTransport(handler)


def sse_transport(*payloads: str):
    content = "".join(f"data: {p}\n\n" for p in payloads).encode()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=content, request=request)

    return httpx.MockTransport(handler)


def text_request():
    from aodev_core.domain import CompletionRequest, TextPart, UserMessage

    return CompletionRequest(messages=(UserMessage(id="m1", content=(TextPart("hello"),)),))


async def collect(backend: ReflectionBackend):
    return [chunk async for chunk in backend.stream(text_request())]


# --- classification tables from the documented error catalogue


@pytest.mark.parametrize(
    ("status", "code", "retrieval", "expected"),
    [
        (400, "context_length_exceeded", False, BackendErrorKind.CONTEXT_LENGTH_EXCEEDED),
        (400, None, False, BackendErrorKind.REJECTED),
        (401, "invalid_api_key", False, BackendErrorKind.REJECTED),
        (403, "account_restricted", False, BackendErrorKind.REJECTED),
        (404, "model_not_found", False, BackendErrorKind.MODEL_NOT_FOUND),
        (404, None, True, BackendErrorKind.MODEL_NOT_FOUND),
        (404, None, False, BackendErrorKind.REJECTED),
        (413, None, False, BackendErrorKind.REJECTED),
        (429, "rate_limit_exceeded", False, BackendErrorKind.RATE_LIMITED),
        (500, "internal_error", False, BackendErrorKind.SERVER_ERROR),
        (502, None, False, BackendErrorKind.SERVER_ERROR),
        (503, "overloaded", False, BackendErrorKind.UNAVAILABLE),
    ],
)
def test_classify_http_error(status, code, retrieval, expected) -> None:
    assert classify_http_error(status, code=code, retrieval=retrieval) is expected


@pytest.mark.parametrize(
    ("code", "error_type", "expected"),
    [
        ("model_not_found", None, BackendErrorKind.MODEL_NOT_FOUND),
        ("context_length_exceeded", None, BackendErrorKind.CONTEXT_LENGTH_EXCEEDED),
        (None, "upstream_unavailable_error", BackendErrorKind.UNAVAILABLE),
        (None, None, BackendErrorKind.SERVER_ERROR),
    ],
)
def test_classify_stream_error(code, error_type, expected) -> None:
    assert classify_stream_error(code, error_type) is expected


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (
            401,
            {"error": {"code": "invalid_api_key", "type": "authentication_error"}},
            BackendErrorKind.REJECTED,
        ),
        (
            429,
            {"error": {"code": "rate_limit_exceeded", "type": "rate_limit_error"}},
            BackendErrorKind.RATE_LIMITED,
        ),
        (503, {"error": {"code": "overloaded", "type": "api_error"}}, BackendErrorKind.UNAVAILABLE),
        (
            400,
            {"error": {"code": "context_length_exceeded", "type": "invalid_request_error"}},
            BackendErrorKind.CONTEXT_LENGTH_EXCEEDED,
        ),
        (
            404,
            {"error": {"code": "model_not_found", "type": "invalid_request_error"}},
            BackendErrorKind.MODEL_NOT_FOUND,
        ),
        (
            500,
            {"error": {"code": "internal_error", "type": "api_error"}},
            BackendErrorKind.SERVER_ERROR,
        ),
    ],
)
async def test_http_errors_map_to_shared_kinds(status, payload, expected) -> None:
    backend = make_backend(transport=error_transport(status, payload))
    with pytest.raises(BackendError) as excinfo:
        await collect(backend)
    assert excinfo.value.kind is expected
    assert excinfo.value.status_code == status


async def test_public_error_excludes_credentials_and_provider_data() -> None:
    payload = {
        "error": {
            "code": "invalid_api_key",
            "type": "authentication_error",
            "message": f"bad key {SECRET_MARKER} at {PROVIDER_MARKER}",
            "param": PROVIDER_MARKER,
        }
    }
    backend = make_backend(transport=error_transport(401, payload))

    with pytest.raises(BackendError) as excinfo:
        await collect(backend)

    detail = excinfo.value.detail
    assert SECRET_MARKER not in detail
    assert PROVIDER_MARKER not in detail


async def test_logs_exclude_credentials_and_provider_data() -> None:
    records: list[str] = []
    sink_id = logger.add(lambda m: records.append(str(m)), level="DEBUG")
    try:
        payload = {
            "error": {
                "code": "rate_limit_exceeded",
                "type": "rate_limit_error",
                "message": f"{PROVIDER_MARKER} {SECRET_MARKER}",
            }
        }
        backend = make_backend(transport=error_transport(429, payload))
        with pytest.raises(BackendError):
            await collect(backend)
    finally:
        logger.remove(sink_id)

    logged = "".join(records)
    assert SECRET_MARKER not in logged
    assert PROVIDER_MARKER not in logged


async def test_one_attempt_per_request_on_failure() -> None:
    attempts = []

    async def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        return httpx.Response(
            503, json={"error": {"code": "overloaded", "type": "api_error"}}, request=request
        )

    backend = make_backend(transport=httpx.MockTransport(handler))
    with pytest.raises(BackendError):
        await collect(backend)

    assert len(attempts) == 1


async def test_connection_failure_maps_to_unavailable() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    backend = make_backend(transport=httpx.MockTransport(handler))
    with pytest.raises(BackendError) as excinfo:
        await collect(backend)
    assert excinfo.value.kind is BackendErrorKind.UNAVAILABLE


async def test_client_timeout_maps_to_timeout() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    backend = make_backend(transport=httpx.MockTransport(handler))
    with pytest.raises(BackendError) as excinfo:
        await collect(backend)
    assert excinfo.value.kind is BackendErrorKind.TIMEOUT


async def test_malformed_success_body_maps_to_bad_response() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not json", request=request)

    backend = make_backend(transport=httpx.MockTransport(handler))
    with pytest.raises(BackendError) as excinfo:
        await collect(backend)
    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_incomplete_stream_maps_to_bad_response() -> None:
    # Finish arrives but the [DONE] marker never does: truncated stream.
    finish = json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    backend = make_backend(transport=sse_transport(finish))
    with pytest.raises(BackendError) as excinfo:
        await collect(backend)
    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_incomplete_tool_batch_never_reaches_execution() -> None:
    # First call is valid but the second is missing its id: the whole batch fails.
    fragments = json.dumps(
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call-ok",
                                "type": "function",
                                "function": {"name": "ok", "arguments": "{}"},
                            },
                            {
                                "index": 1,
                                "type": "function",
                                "function": {"name": "broken", "arguments": "{}"},
                            },
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    )
    backend = make_backend(transport=sse_transport(fragments, "[DONE]"))

    from aodev_core.domain import ToolCallChunk

    seen = []
    with pytest.raises(BackendError) as excinfo:
        seen = [chunk async for chunk in backend.stream(text_request())]
    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert not any(isinstance(c, ToolCallChunk) for c in seen)
