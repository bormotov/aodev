"""Unit tests for the Ollama backend using a fake httpx transport."""

import json
from dataclasses import replace

import httpx
import pytest
from aodev_core.domain import (
    CompletionRequest,
    Done,
    ReasoningDelta,
    TextDelta,
    TextPart,
    ToolCallChunk,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import BackendModelCatalog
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
    def unexpected_request(request: httpx.Request) -> httpx.Response:
        pytest.fail(f"unexpected provider request: {request.method}")

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model=None,
        transport=httpx.MockTransport(unexpected_request),
    )
    status = await backend.check()
    assert not status.ok
    assert "model is not configured" in status.detail
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())
    assert "did not probe the provider" in status.detail
    assert excinfo.value.kind is BackendErrorKind.MODEL_REQUIRED
    assert "Select a catalog model for the agent" in str(excinfo.value)


async def test_stream_uses_explicit_model_without_default() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["model"] == "selected:8b"
        return httpx.Response(
            200,
            json={"done": True, "model": "provider-model:8b"},
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model=None,
        transport=httpx.MockTransport(handler),
    )
    assert await collect(backend, replace(text_request(), model="selected:8b")) == [
        Done(finish_reason="stop", model="provider-model:8b")
    ]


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
    assert "'llama3'" in str(excinfo.value)
    assert "Verify it in the model catalog" in str(excinfo.value)


async def test_generic_404_identifies_the_chat_endpoint_without_echoing_response() -> None:
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(404, text="Route not found: private provider message")
        ),
    )
    with pytest.raises(BackendError) as caught:
        await collect(backend, text_request())
    assert caught.value.kind is BackendErrorKind.REJECTED
    assert "chat endpoint returned HTTP 404" in caught.value.detail
    assert "private provider message" not in caught.value.detail


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, "credentials"), (403, "permissions"), (200, "not valid JSON"), (None, "timed out")],
)
async def test_check_identifies_why_ollama_default_could_not_be_checked(status, expected) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if status is None:
            raise httpx.ReadTimeout("private transport error", request=request)
        return httpx.Response(status, text="private provider payload")

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    result = await backend.check()
    assert not result.ok
    assert "Could not check Ollama default model 'llama3'" in result.detail
    assert expected in result.detail
    assert "private" not in result.detail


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


async def test_streamed_deltas_are_marked_incremental() -> None:
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=streaming_response(TEXT_LINES),
    )
    chunks = await collect(backend, text_request())

    deltas = [chunk for chunk in chunks if isinstance(chunk, (TextDelta, ReasoningDelta))]
    assert deltas
    assert all(delta.incremental for delta in deltas)


class _TrackingStream(httpx.AsyncByteStream):
    """A response body that records whether httpx released it."""

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self.closed = False

    async def __aiter__(self):
        for line in self._lines:
            yield line.encode("utf-8")

    async def aclose(self) -> None:
        self.closed = True


async def test_early_close_releases_the_http_response() -> None:
    tracker = _TrackingStream([TEXT_LINES[0] + "\n", TEXT_LINES[1] + "\n"])
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, stream=tracker, request=request)
    )
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=transport,
    )
    stream = backend.stream(text_request())
    first = await anext(stream)
    assert isinstance(first, TextDelta)
    assert first.incremental is True
    assert tracker.closed is False

    await stream.aclose()

    assert tracker.closed is True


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
    assert "other-model" not in status.detail
    assert await backend.list_models() == ("other-model",)


async def test_list_models_works_without_default_and_preserves_provider_ids() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == "http://localhost:11434/api/tags"
        assert request.headers["authorization"] == "Bearer catalog-key"
        assert request.extensions["timeout"]["connect"] == 0.5
        assert request.extensions["timeout"]["read"] == 1.5
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "qwen:8b"},
                    {"name": "Llama:Latest", "model": "ignored"},
                    {"name": "", "model": "org/gemma:2b"},
                    {"model": "qwen:8b"},
                ]
            },
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434/",
        model=None,
        api_key="catalog-key",
        connect_timeout=0.5,
        read_timeout=1.5,
        transport=httpx.MockTransport(handler),
    )
    assert isinstance(backend, BackendModelCatalog)
    assert await backend.list_models() == ("Llama:Latest", "org/gemma:2b", "qwen:8b")
    assert not (await backend.check()).ok


async def test_list_models_returns_empty_catalog() -> None:
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"models": []})),
    )
    assert await backend.list_models() == ()


@pytest.mark.parametrize(
    ("status", "payload"),
    [
        (302, b'{"models":[]}'),
        (500, b'{"error":"private value"}'),
        (200, b"private value"),
        (200, b"[]"),
        (200, b"{}"),
        (200, b'{"models":null}'),
        (200, b'{"models":["private value"]}'),
        (200, b'{"models":[{"name":" ","model":1}]}'),
    ],
)
async def test_catalog_bad_responses_are_classified_and_sanitized(
    status: int, payload: bytes
) -> None:
    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://private-host:11434",
        model="llama3",
        transport=httpx.MockTransport(lambda _: httpx.Response(status, content=payload)),
    )
    with pytest.raises(BackendError) as caught:
        await backend.list_models()
    assert caught.value.kind is BackendErrorKind.BAD_RESPONSE
    readiness = await backend.check()
    assert not readiness.ok
    assert readiness.detail.startswith("Could not check Ollama default model 'llama3'.")
    assert readiness.detail.endswith(caught.value.detail)
    assert "private" not in readiness.detail


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (httpx.ReadTimeout, BackendErrorKind.TIMEOUT),
        (httpx.ConnectError, BackendErrorKind.UNAVAILABLE),
    ],
)
async def test_catalog_transport_failures_are_classified_and_sanitized(
    failure: type[httpx.RequestError], kind: BackendErrorKind
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure("private credentials and URL", request=request)

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://private-host:11434",
        model="llama3",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError) as caught:
        await backend.list_models()
    assert caught.value.kind is kind
    readiness = await backend.check()
    assert not readiness.ok
    assert readiness.detail.startswith("Could not check Ollama default model 'llama3'.")
    assert readiness.detail.endswith(caught.value.detail)
    assert "private" not in readiness.detail
