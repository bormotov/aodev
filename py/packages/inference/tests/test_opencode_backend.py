"""OpenCode gateway protocol tests with an injected HTTP transport."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from aodev_core.domain import (
    AssistantMessage,
    CompletionRequest,
    Done,
    ReasoningDelta,
    ReasoningPart,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolSpec,
    Usage,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_inference.opencode import OpenCodeBackend
from loguru import logger

KEY = "fixture-key"
MODEL = "vendor/fixture:free"
SECRET = "private provider diagnostic"
BASE = "https://opencode.ai/inference"
DEFAULT_REQUEST = CompletionRequest(messages=(UserMessage(id="u", content=(TextPart("hi"),)),))


def _event(delta: dict, finish: str | None = None, **metadata) -> str:
    return _frame({"choices": [{"delta": delta, "finish_reason": finish}], **metadata})


def _frame(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\r\n\r\n"


DONE = "data: [DONE]\r\n\r\n"
STOP = _event({}, "stop")
CALL_FINISH = _event({}, "tool_calls")
CALL = {"index": 0, "id": "call-0", "function": {"name": "ls", "arguments": "{}"}}


def _backend(handler, *, model=MODEL, base_url=BASE) -> OpenCodeBackend:
    return OpenCodeBackend(
        backend_id="hosted",
        api_key=KEY,
        model=model,
        base_url=base_url,
        transport=httpx.MockTransport(handler),
    )


def _streaming(*frames: str) -> OpenCodeBackend:
    return _backend(lambda _: httpx.Response(200, text="".join(frames)))


async def _collect(backend: OpenCodeBackend, request=DEFAULT_REQUEST):
    return [chunk async for chunk in backend.stream(request)]


def test_capabilities_declare_client_tools_and_usage() -> None:
    caps = _backend(lambda _: httpx.Response(200, text=STOP + DONE)).capabilities
    assert caps.tool_mode.value == "client"
    assert caps.stateful is False
    assert caps.reports_usage is True


async def test_stream_maps_history_tools_parameters_and_session_header():
    prompt_marker = "List files uniquely"
    request = CompletionRequest(
        messages=(
            SystemMessage(id="system", content=(TextPart("memory digest"),)),
            UserMessage(id="user", content=(TextPart(prompt_marker),)),
            AssistantMessage(
                id="assistant",
                content=(ReasoningPart("private reasoning"),),
                tool_calls=(ToolCall(id="previous", name="ls", arguments={"path": "."}),),
            ),
            ToolMessage(id="result", content=(TextPart("file sample"),), tool_call_id="previous"),
        ),
        tools=(ToolSpec(name="ls", description="List files", parameters={"type": "object"}),),
        temperature=0.25,
        max_tokens=42,
        model="vendor/override",
        conversation_id="ses-fixture",
    )

    def handle(http_request: httpx.Request) -> httpx.Response:
        assert http_request.method == "POST"
        assert str(http_request.url) == f"{BASE}/openai/v1/chat/completions"
        assert http_request.headers["Authorization"] == f"Bearer {KEY}"
        assert http_request.headers["x-opencode-session"] == "ses-fixture"
        body = json.loads(http_request.content)
        assert (
            body["model"],
            body["temperature"],
            body["max_completion_tokens"],
            body["stream"],
        ) == ("vendor/override", 0.25, 42, True)
        assert "provider" not in body
        assert body["tools"] == [
            {
                "type": "function",
                "function": {
                    "name": "ls",
                    "description": "List files",
                    "parameters": {"type": "object"},
                },
            },
        ]
        messages = body["messages"]
        assert messages[:2] == [
            {"role": "system", "content": "memory digest"},
            {"role": "user", "content": prompt_marker},
        ]
        assert messages[2]["content"] == ""
        call = messages[2]["tool_calls"][0]
        assert call["id"] == "previous" and call["function"]["name"] == "ls"
        assert json.loads(call["function"]["arguments"]) == {"path": "."}
        assert messages[3] == {"role": "tool", "content": "file sample", "tool_call_id": "previous"}
        assert "private reasoning" not in http_request.content.decode()
        return httpx.Response(
            200,
            text="".join(
                (
                    ": OPENCODE PROCESSING\r\n\r\n",
                    _event({"reasoning_content": "checking"}),
                    _event({"reasoning": "more"}),
                    'data: {"choices": [\r\n: keepalive\r\n'
                    'data: {"delta": {"content": "found"}}]}\r\n\r\n',
                    _event({"content": " file"}, "stop", model="vendor/canonical"),
                    _event(
                        {"content": ""}, "stop", usage={"prompt_tokens": 10, "completion_tokens": 4}
                    ),
                    DONE,
                )
            ),
        )

    assert await _collect(_backend(handle), request) == [
        ReasoningDelta("checking", incremental=True),
        ReasoningDelta("more", incremental=True),
        TextDelta("found", incremental=True),
        TextDelta(" file", incremental=True),
        Done("stop", Usage(10, 4), model="vendor/canonical"),
    ]


async def test_session_header_absent_without_conversation_id_and_custom_base_url():
    seen = {}

    def handle(http_request: httpx.Request) -> httpx.Response:
        seen["url"] = str(http_request.url)
        seen["session"] = http_request.headers.get("x-opencode-session")
        return httpx.Response(200, text=STOP + DONE)

    backend = _backend(handle, base_url="https://example.test/go")
    assert await _collect(backend) == [Done()]
    assert seen == {"url": "https://example.test/go/openai/v1/chat/completions", "session": None}


async def test_interleaved_calls_preserve_ids_and_session_across_tool_round_trip():
    frames = (
        _event(
            {
                "tool_calls": [
                    {
                        "index": 1,
                        "id": "second",
                        "function": {"name": "read", "arguments": '{"p":'},
                    },
                    {"index": 0, "id": "first", "function": {"name": "l", "arguments": "{"}},
                ]
            }
        ),
        _event(
            {
                "tool_calls": [
                    {"index": 0, "function": {"name": "s", "arguments": "}"}},
                    {"index": 1, "function": {"arguments": '"x"}'}},
                ]
            }
        ),
        CALL_FINISH,
        _event({}, "tool_calls", usage={"prompt_tokens": 5}),
        DONE,
    )
    requests: list[httpx.Request] = []

    def handle(http_request: httpx.Request) -> httpx.Response:
        requests.append(http_request)
        if len(requests) == 1:
            return httpx.Response(200, text="".join(frames))
        return httpx.Response(200, text=STOP + DONE)

    backend = _backend(handle)
    first_request = CompletionRequest(
        messages=DEFAULT_REQUEST.messages,
        tools=(ToolSpec(name="ls", description="List", parameters={"type": "object"}),),
        conversation_id="ses-round-trip",
    )
    first = await _collect(backend, first_request)
    assert first == [
        ToolCallChunk(ToolCall(id="first", name="ls", arguments={})),
        ToolCallChunk(ToolCall(id="second", name="read", arguments={"p": "x"})),
        Done("tool_calls", Usage(prompt_tokens=5)),
    ]
    calls = [chunk.call for chunk in first if isinstance(chunk, ToolCallChunk)]
    second_request = CompletionRequest(
        messages=(
            *first_request.messages,
            AssistantMessage(id="assistant", content=(), tool_calls=tuple(calls)),
            ToolMessage(id="result", content=(TextPart("ok"),), tool_call_id="first"),
        ),
        tools=first_request.tools,
        conversation_id="ses-round-trip",
    )
    assert await _collect(backend, second_request) == [Done()]
    assert len(requests) == 2
    assert [request.headers["x-opencode-session"] for request in requests] == [
        "ses-round-trip",
        "ses-round-trip",
    ]
    follow_up = json.loads(requests[1].content)["messages"]
    assert follow_up[-2]["tool_calls"][0]["id"] == "first"
    assert follow_up[-1] == {"role": "tool", "content": "ok", "tool_call_id": "first"}


@pytest.mark.parametrize(
    ("tail", "kind"),
    [
        ((CALL_FINISH,), BackendErrorKind.BAD_RESPONSE),
        ((DONE,), BackendErrorKind.BAD_RESPONSE),
        ((STOP, DONE), BackendErrorKind.BAD_RESPONSE),
        (
            (
                _event(
                    {
                        "tool_calls": [
                            {
                                "index": 1,
                                "id": "broken",
                                "function": {"name": "ls", "arguments": "[1]"},
                            }
                        ]
                    }
                ),
                CALL_FINISH,
                DONE,
            ),
            BackendErrorKind.BAD_RESPONSE,
        ),
        (
            (_event({"tool_calls": [{**CALL, "index": 1}]}), CALL_FINISH, DONE),
            BackendErrorKind.BAD_RESPONSE,
        ),
        (
            (_event({}, "error", error={"code": 429, "message": SECRET}), DONE),
            BackendErrorKind.RATE_LIMITED,
        ),
        (
            (_event({}, "error", error={"code": 502, "message": SECRET}), DONE),
            BackendErrorKind.SERVER_ERROR,
        ),
        (("data: invalid\r\n\r\n", DONE), BackendErrorKind.BAD_RESPONSE),
    ],
)
async def test_incomplete_or_failed_stream_never_exposes_tool_calls(tail, kind):
    backend = _streaming(_event({"content": "partial", "tool_calls": [CALL]}), *tail)
    async with asyncio.timeout(2):
        chunks = backend.stream(DEFAULT_REQUEST)
        assert await anext(chunks) == TextDelta("partial", incremental=True)
        with pytest.raises(BackendError) as caught:
            await anext(chunks)
    assert caught.value.kind == kind
    assert SECRET not in str(caught.value)


@pytest.mark.parametrize(
    ("status", "message", "kind", "detail"),
    [
        (401, SECRET, BackendErrorKind.REJECTED, "rejected the API key"),
        (403, SECRET, BackendErrorKind.REJECTED, "denied access"),
        (404, SECRET, BackendErrorKind.MODEL_NOT_FOUND, "could not access model"),
        (413, SECRET, BackendErrorKind.CONTEXT_LENGTH_EXCEEDED, "context length"),
        (429, SECRET, BackendErrorKind.RATE_LIMITED, "rate limit"),
        (503, SECRET, BackendErrorKind.UNAVAILABLE, "unavailable"),
        (307, SECRET, BackendErrorKind.BAD_RESPONSE, "unexpected HTTP status"),
    ],
)
async def test_http_failure_is_safe_and_single_attempt(status, message, kind, detail):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(
            status,
            headers={"Location": "https://example.com"},
            json={"error": {"message": message}},
        )

    with pytest.raises(BackendError) as caught:
        await _collect(_backend(handle))
    assert caught.value.kind == kind
    assert caught.value.status_code == status
    assert detail in caught.value.detail
    assert SECRET not in str(caught.value)
    assert len(requests) == 1


async def test_explicit_model_not_found_uses_selected_identifier() -> None:
    selected = "fixture/Selected"
    backend = _backend(
        lambda _: httpx.Response(
            404, json={"error": {"code": "model_not_found", "message": SECRET}}
        )
    )
    request = CompletionRequest(messages=DEFAULT_REQUEST.messages, model=selected)
    with pytest.raises(BackendError) as caught:
        await _collect(backend, request)
    assert caught.value.kind == BackendErrorKind.MODEL_NOT_FOUND
    assert selected in caught.value.detail and SECRET not in caught.value.detail


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (httpx.ConnectError, BackendErrorKind.UNAVAILABLE),
        (httpx.ReadTimeout, BackendErrorKind.TIMEOUT),
        (httpx.RemoteProtocolError, BackendErrorKind.BAD_RESPONSE),
    ],
)
async def test_transport_failure_is_safe(error, kind):
    def handle(request):
        raise error(SECRET, request=request)

    with pytest.raises(BackendError) as caught:
        await _collect(_backend(handle))
    assert caught.value.kind == kind
    assert SECRET not in str(caught.value)


@pytest.mark.parametrize("cancel", [False, True])
async def test_cancellation_and_iterator_close_release_response(cancel):
    reading = asyncio.Event()
    closed = asyncio.Event()

    class BlockingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield _event({"content": "partial"}).encode()
            reading.set()
            await asyncio.Future()

        async def aclose(self):
            closed.set()

    backend = _backend(lambda _: httpx.Response(200, stream=BlockingStream()))
    chunks = backend.stream(DEFAULT_REQUEST)
    assert await anext(chunks) == TextDelta("partial", incremental=True)
    async with asyncio.timeout(2):
        if cancel:
            pending = asyncio.create_task(anext(chunks))
            await reading.wait()
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
        else:
            await chunks.aclose()
        assert closed.is_set()
        with pytest.raises(StopAsyncIteration):
            await anext(chunks)


async def test_catalog_filters_non_chat_and_explicit_turn_model():
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        if request.method == "GET":
            assert str(request.url) == f"{BASE}/v1/models"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": MODEL},
                        {"id": "Vendor/X", "type": "chat"},
                        {"id": "vendor/x"},
                        {"id": MODEL},
                        {"id": "image-1", "type": "image"},
                        {"id": "video-1", "type": "video"},
                        {"id": "embed-1", "type": "embedding"},
                        {"id": "speech-1", "type": "speech"},
                    ]
                },
            )
        assert request.method == "POST"
        assert json.loads(request.content)["model"] == MODEL
        return httpx.Response(200, text=STOP + DONE)

    backend = _backend(handle, model=None)
    assert await backend.list_models() == ("Vendor/X", MODEL, "vendor/x")
    check = await backend.check()
    assert not check.ok and "not configured" in check.detail
    assert "did not probe the provider" in check.detail
    with pytest.raises(BackendError) as caught:
        await _collect(backend)
    assert caught.value.kind == BackendErrorKind.MODEL_REQUIRED
    assert requests == ["/inference/v1/models"]
    request = CompletionRequest(messages=DEFAULT_REQUEST.messages, model=MODEL)
    assert await _collect(backend, request) == [Done()]
    assert requests == ["/inference/v1/models", "/inference/openai/v1/chat/completions"]


@pytest.mark.parametrize(
    ("catalog_status", "catalog_ids", "detail", "ok"),
    [
        (200, [MODEL], "available", True),
        (200, [MODEL.upper()], "absent", False),
        (401, [MODEL], "rejected the API key", False),
    ],
)
async def test_readiness_checks_credential_and_exact_model(catalog_status, catalog_ids, detail, ok):
    paths = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        paths.append(request.url.path)
        if catalog_status != 200:
            return httpx.Response(catalog_status, json={"error": {"message": SECRET}})
        return httpx.Response(200, json={"data": [{"id": value} for value in catalog_ids]})

    status = await _backend(handle).check(load=True)
    assert status.ok is ok
    assert detail in status.detail and SECRET not in status.detail
    assert paths == ["/inference/v1/models"]


@pytest.mark.parametrize(("times_out", "expected"), [(True, "timed out"), (False, "invalid JSON")])
async def test_readiness_distinguishes_failed_probe_from_missing_default(times_out, expected):
    def handle(request):
        if times_out:
            raise httpx.ReadTimeout(SECRET, request=request)
        return httpx.Response(200, text=SECRET)

    status = await _backend(handle).check()
    assert not status.ok
    assert MODEL in status.detail and expected in status.detail
    assert SECRET not in status.detail


@pytest.mark.parametrize(
    "body",
    [
        {"data": [{}]},
        {"data": [{"id": "x", "type": "chat"}, "not-an-object"]},
        {"data": None},
        [],
    ],
)
async def test_malformed_catalog_returns_bad_response(body):
    backend = _backend(lambda _: httpx.Response(200, json=body))
    with pytest.raises(BackendError) as caught:
        await backend.list_models()
    assert caught.value.kind == BackendErrorKind.BAD_RESPONSE


async def test_logs_and_errors_omit_credentials_and_provider_text():
    records: list[str] = []
    sink_id = logger.add(lambda message: records.append(str(message)), level="DEBUG")
    try:
        backend = _streaming(
            _event({"content": "answer"}, "stop"),
            _event({}, "error", error={"code": 429, "message": SECRET}),
        )
        with pytest.raises(BackendError) as caught:
            await _collect(backend)
        assert caught.value.kind == BackendErrorKind.RATE_LIMITED

        ok_backend = _streaming(_event({"content": "answer"}, "stop"), DONE)
        assert await _collect(ok_backend) == [
            TextDelta("answer", incremental=True),
            Done("stop"),
        ]
    finally:
        logger.remove(sink_id)

    combined = "\n".join(records)
    for marker in (KEY, SECRET, "answer"):
        assert marker not in combined
    assert KEY not in str(caught.value)
    assert SECRET not in str(caught.value)
