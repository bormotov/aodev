"""OpenRouter protocol tests with an injected HTTP transport."""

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
from aodev_inference.openrouter import OpenRouterBackend

KEY = "fixture-key"
MODEL = "vendor/fixture:free"
SECRET = "private provider diagnostic"
DEFAULT_REQUEST = CompletionRequest(messages=(UserMessage(id="u", content=(TextPart("hi"),)),))


def _event(delta: dict, finish: str | None = None, **metadata) -> str:
    return _frame({"choices": [{"delta": delta, "finish_reason": finish}], **metadata})


def _frame(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\r\n\r\n"


DONE = "data: [DONE]\r\n\r\n"
STOP = _event({}, "stop")
CALL_FINISH = _event({}, "tool_calls")
CALL = {"index": 0, "id": "call-0", "function": {"name": "ls", "arguments": "{}"}}


def _backend(handler, *, model=MODEL) -> OpenRouterBackend:
    return OpenRouterBackend(
        backend_id="hosted", api_key=KEY, model=model, transport=httpx.MockTransport(handler)
    )


def _streaming(*frames: str) -> OpenRouterBackend:
    return _backend(lambda _: httpx.Response(200, text="".join(frames)))


async def _collect(backend: OpenRouterBackend, request=DEFAULT_REQUEST):
    return [chunk async for chunk in backend.stream(request)]


async def test_wire_bytes_preserve_the_prompt_prefix_and_provider_cache_defaults():
    bodies = []

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content)
        return httpx.Response(200, text=STOP + DONE)

    backend = _backend(handle)
    prefix = (
        SystemMessage("s", (TextPart("Instructions"),)),
        SystemMessage("d", (TextPart("Digest: café"),)),
    )
    user = UserMessage("u", (TextPart("hello"),))
    continuation = (
        AssistantMessage("a", (TextPart("checking"),), tool_calls=(ToolCall("c", "echo"),)),
        ToolMessage("t", "c", (TextPart("ok"),)),
    )
    compacted = SystemMessage("summary", (TextPart("Earlier history"),))
    next_user = UserMessage("next", (TextPart("next"),))
    for history in ((user,), (user, *continuation), (compacted, next_user)):
        await _collect(
            backend, CompletionRequest(messages=(*prefix, *history), conversation_id="one")
        )

    start = (
        '{"model":"vendor/fixture:free","messages":[{"role":"system","content":"Instructions"},'
        '{"role":"system","content":"Digest: café"},'
    ).encode()
    input_message = b'{"role":"user","content":"hello"}'
    end = b'],"stream":true}'
    assert bodies == [
        start + input_message + end,
        start + input_message + b',{"role":"assistant","content":"checking","tool_calls":'
        b'[{"id":"c","type":"function","function":{"name":"echo","arguments":"{}"}}]},'
        b'{"role":"tool","content":"ok","tool_call_id":"c"}' + end,
        start + b'{"role":"system","content":"Earlier history"},'
        b'{"role":"user","content":"next"}' + end,
    ]


async def test_stream_maps_history_tools_parameters_and_usage():
    request = CompletionRequest(
        messages=(
            SystemMessage(id="system", content=(TextPart("memory digest"),)),
            UserMessage(id="user", content=(TextPart("List files"),)),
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
    )

    def handle(http_request: httpx.Request) -> httpx.Response:
        assert http_request.method == "POST"
        assert str(http_request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert http_request.headers["Authorization"] == f"Bearer {KEY}"
        body = json.loads(http_request.content)
        assert (
            body["model"],
            body["temperature"],
            body["max_completion_tokens"],
            body["stream"],
        ) == ("vendor/override", 0.25, 42, True)
        assert body["provider"] == {"require_parameters": True}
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
            {"role": "user", "content": "List files"},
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
                    ": OPENROUTER PROCESSING\r\n\r\n",
                    _event(
                        {
                            "reasoning": "checking",
                            "reasoning_details": [{"type": "reasoning.text", "text": "checking"}],
                        }
                    ),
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
        TextDelta("found", incremental=True),
        TextDelta(" file", incremental=True),
        Done("stop", Usage(10, 4), model="vendor/canonical"),
    ]


async def test_interleaved_calls_preserve_ids_and_index_order():
    backend = _streaming(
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
    assert await _collect(backend) == [
        ToolCallChunk(ToolCall(id="first", name="ls", arguments={})),
        ToolCallChunk(ToolCall(id="second", name="read", arguments={"p": "x"})),
        Done("tool_calls", Usage(prompt_tokens=5)),
    ]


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
    ("status", "message", "kind"),
    [
        (401, SECRET, BackendErrorKind.REJECTED),
        (404, SECRET, BackendErrorKind.REJECTED),
        (404, f"No endpoints found that support tool use. {SECRET}", BackendErrorKind.REJECTED),
        (429, SECRET, BackendErrorKind.RATE_LIMITED),
        (503, SECRET, BackendErrorKind.UNAVAILABLE),
        (307, SECRET, BackendErrorKind.BAD_RESPONSE),
    ],
)
async def test_http_failure_is_safe_and_single_attempt(status, message, kind):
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
    assert SECRET not in str(caught.value)
    if status == 404:
        expected = "supports tools" if message.startswith("No endpoints") else "HTTP 404"
        assert expected in caught.value.detail
    assert len(requests) == 1


async def test_retries_generic_upstream_404_once_before_streaming() -> None:
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                404,
                json={"error": {"code": 404, "message": "Provider returned error"}},
            )
        return httpx.Response(200, text=STOP + DONE)

    chunks = await _collect(_backend(handle))

    assert isinstance(chunks[-1], Done)
    assert len(requests) == 2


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


async def test_catalog_without_default_and_explicit_turn_model():
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        if request.url.path == "/api/v1/models":
            assert request.method == "GET"
            assert dict(request.url.params) == {
                "input_modalities": "text",
                "output_modalities": "text",
            }
            return httpx.Response(
                200,
                json={"data": [{"id": value} for value in (MODEL, "Vendor/X", "vendor/x", MODEL)]},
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
    assert requests == ["/api/v1/models"]
    request = CompletionRequest(messages=DEFAULT_REQUEST.messages, model=MODEL)
    assert await _collect(backend, request) == [Done()]
    assert requests == ["/api/v1/models", "/api/v1/chat/completions"]


@pytest.mark.parametrize(
    ("key_status", "catalog_ids", "detail", "ok"),
    [
        (200, [MODEL], "available", True),
        (200, [MODEL.upper()], "absent", False),
        (401, [MODEL], "rejected the API key", False),
    ],
)
async def test_readiness_checks_credentials_and_exact_model(key_status, catalog_ids, detail, ok):
    paths = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        paths.append(request.url.path)
        if request.url.path == "/api/v1/key":
            payload = (
                {"data": {"label": "fixture"}}
                if key_status == 200
                else {"error": {"code": 401, "message": SECRET}}
            )
            return httpx.Response(key_status, json=payload)
        assert request.url.path == "/api/v1/models"
        return httpx.Response(200, json={"data": [{"id": value} for value in catalog_ids]})

    status = await _backend(handle).check(load=True)
    assert status.ok is ok
    assert detail in status.detail and SECRET not in status.detail
    expected_paths = ["/api/v1/key"]
    if key_status == 200:
        expected_paths.append("/api/v1/models")
    assert paths == expected_paths


@pytest.mark.parametrize(("times_out", "expected"), [(True, "timed out"), (False, "invalid JSON")])
async def test_readiness_distinguishes_failed_probe_from_missing_default(times_out, expected):
    def handle(request):
        if request.url.path == "/api/v1/key":
            return httpx.Response(200, json={"data": {}})
        if times_out:
            raise httpx.ReadTimeout(SECRET, request=request)
        return httpx.Response(200, text=SECRET)

    status = await _backend(handle).check()
    assert not status.ok
    assert MODEL in status.detail and expected in status.detail
    assert SECRET not in status.detail


@pytest.mark.parametrize("body", [{"data": [{}]}, {"data": None}, []])
async def test_malformed_catalog_returns_bad_response(body):
    backend = _backend(lambda _: httpx.Response(200, json=body))
    with pytest.raises(BackendError) as caught:
        await backend.list_models()
    assert caught.value.kind == BackendErrorKind.BAD_RESPONSE
