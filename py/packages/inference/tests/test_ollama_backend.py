"""Unit tests for the Ollama backend using a fake httpx transport."""

import json

import httpx
import pytest
from aodev_core.domain import (
    CompletionRequest,
    Done,
    TextPart,
    ToolCallChunk,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.runtime import Uuid4IdGenerator
from aodev_inference.ollama.backend import OllamaBackend

TEXT_LINES = [
    (
        '{"model":"llama3","created_at":"2026-01-01T00:00:00Z","message":{"role":"assistant","content":"'
        'hello "},"done":false}'
    ),
    (
        '{"model":"llama3","created_at":"2026-01-01T00:00:00Z","message":{"role":"assistant","content":"'
        'world"},"done":false}'
    ),
    (
        '{"model":"llama3","created_at":"2026-01-01T00:00:00Z","message":{"role":"assistant","content":"'
        '!"},"done":true,"done_reason":"stop","prompt_eval_count":4,"eval_count":3}'
    ),
]


def streaming_response(lines):
    content = ("\n".join(lines) + "\n").encode()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=content,
            request=request,
        )

    return httpx.MockTransport(handler)


async def collect(backend, request):
    return [chunk async for chunk in backend.stream(request)]


def text_request():
    return CompletionRequest(messages=(UserMessage(id="m1", content=(TextPart("hello"),)),))


async def test_streamed_text_emits_one_delta_per_fragment_in_order() -> None:
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=streaming_response(TEXT_LINES),
    )
    chunks = await collect(backend, text_request())

    assert [chunk.text for chunk in chunks[:-1]] == ["hello ", "world", "!"]
    done = chunks[-1]
    assert isinstance(done, Done)
    assert done.finish_reason == "stop"
    assert done.usage is not None
    assert done.usage.prompt_tokens == 4
    assert done.usage.completion_tokens == 3


async def test_unset_model_fails_readiness_and_generation_without_network() -> None:
    backend = OllamaBackend(backend_id="ollama", base_url="http://127.0.0.1:1", model=None)
    status = await backend.check()
    assert not status.ok
    assert "model is not configured" in status.detail
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())
    assert excinfo.value.kind is BackendErrorKind.MODEL_NOT_FOUND


async def test_tool_call_is_emitted_as_a_chunk() -> None:
    lines = [
        '{"message":{"role":"assistant","content":"","tool_calls":[{"id":"call-1","function":{"name":"echo","arguments":{"raw":"a"}}}]},"done":true,"done_reason":"stop"}',
    ]
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=streaming_response(lines),
    )
    chunks = await collect(backend, text_request())

    assert isinstance(chunks[0], ToolCallChunk)
    assert chunks[0].call.id == "call-1"
    assert chunks[0].call.name == "echo"
    assert chunks[0].call.arguments == {"raw": "a"}


async def test_missing_tool_call_id_is_generated() -> None:
    ids = Uuid4IdGenerator()
    lines = [
        '{"message":{"role":"assistant","content":"","tool_calls":[{"function":{"name":"echo","arguments":{}}}]},"done":true}',
    ]
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        ids=ids,
        transport=streaming_response(lines),
    )
    chunks = await collect(backend, text_request())

    assert chunks[0].call.id != ""
    assert chunks[0].call.name == "echo"


async def test_options_merge_with_request_overrides() -> None:
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            content=b'{"done":true,"done_reason":"stop"}\n',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        options={"temperature": 0.5, "num_predict": 100},
        transport=httpx.MockTransport(handler),
    )
    request = CompletionRequest(
        messages=(UserMessage(id="m1", content=(TextPart("hello"),)),),
        temperature=0.9,
        max_tokens=50,
    )
    await collect(backend, request)

    options = captured["body"]["options"]
    assert options["temperature"] == 0.9
    assert options["num_predict"] == 50


async def test_auth_header_is_sent_when_api_key_configured() -> None:
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        return httpx.Response(
            200,
            content=b'{"done":true,"done_reason":"stop"}\n',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        api_key="secret-key",
        transport=httpx.MockTransport(handler),
    )
    await collect(backend, text_request())

    assert captured["headers"]["authorization"] == "Bearer secret-key"


async def test_model_not_found_on_404() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            content=b'{"error":"model \'llama3\' not found"}',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.MODEL_NOT_FOUND
    assert excinfo.value.status_code == 404


async def test_other_4xx_is_rejected() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            content=b'{"error":"bad request"}',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.REJECTED
    assert excinfo.value.status_code == 400


async def test_5xx_is_server_error() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            content=b'{"error":"internal error"}',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.SERVER_ERROR
    assert excinfo.value.status_code == 500


async def test_connection_refused_is_unavailable() -> None:
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://127.0.0.1:1",
        model="llama3",
        connect_timeout=0.1,
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.UNAVAILABLE


async def test_read_timeout_is_timeout_with_detail() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("read timeout", request=request)

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        read_timeout=0.1,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.TIMEOUT
    assert "read timeout" in excinfo.value.detail.lower()


async def test_truncated_stream_is_bad_response() -> None:
    lines = [
        '{"message":{"role":"assistant","content":"partial"},"done":false}',
    ]
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=streaming_response(lines),
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_cancellation_closes_the_stream() -> None:
    lines = [
        '{"message":{"role":"assistant","content":"delta-1"},"done":false}',
        '{"message":{"role":"assistant","content":"delta-2"},"done":false}',
    ]
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=streaming_response(lines),
    )
    stream = backend.stream(text_request())
    first = await anext(stream)
    assert first.text == "delta-1"
    await stream.aclose()


async def test_check_reports_ready_when_model_present() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"models":[{"name":"llama3:latest"}]}',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    status = await backend.check()

    assert status.ok is True
    assert "llama3" in status.detail


async def test_check_reports_failure_when_model_missing() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"models":[{"name":"other-model"}]}',
            request=request,
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    status = await backend.check()

    assert status.ok is False
    assert "llama3" in status.detail
