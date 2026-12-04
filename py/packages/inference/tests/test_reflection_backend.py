"""Unit tests for the Reflection backend using a fake httpx transport."""

from __future__ import annotations

import json

import httpx
import pytest
from aodev_core.domain import (
    AssistantMessage,
    CompletionRequest,
    TextPart,
    ToolCall,
    ToolMessage,
    ToolSpec,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import BackendModelCatalog
from aodev_inference.reflection.backend import ReflectionBackend


def _sse(*payloads: str) -> bytes:
    return "".join(f"data: {payload}\n\n" for payload in payloads).encode()


def streaming_response(payloads: list[str]):
    content = _sse(*payloads)

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=content, request=request)

    return httpx.MockTransport(handler)


def recording_transport(payloads: list[str], recorded: dict):
    content = _sse(*payloads)

    async def handler(request: httpx.Request) -> httpx.Response:
        recorded["method"] = request.method
        recorded["url"] = str(request.url)
        recorded["headers"] = dict(request.headers)
        recorded["body"] = json.loads(request.content)
        return httpx.Response(200, content=content, request=request)

    return httpx.MockTransport(handler)


def text_request(**overrides) -> CompletionRequest:
    base = dict(
        messages=(UserMessage(id="m1", content=(TextPart("hello"),)),),
    )
    base.update(overrides)
    return CompletionRequest(**base)


async def collect(backend: ReflectionBackend, request: CompletionRequest):
    return [chunk async for chunk in backend.stream(request)]


FINALIZE = [
    json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}], "model": "Beam-1.0"}),
    "[DONE]",
]


def make_backend(**kwargs) -> ReflectionBackend:
    defaults = {
        "backend_id": "reflection",
        "model": "Beam-1.0-501B-A23B",
        "api_key": "secret-key",
    }
    defaults.update(kwargs)
    return ReflectionBackend(**defaults)


# --- task 2.1: request mapping through an injected transport


async def test_request_maps_messages_body_and_headers() -> None:
    recorded: dict = {}
    backend = make_backend(
        transport=recording_transport(FINALIZE, recorded),
        base_url="https://api.reflection.ai/openai/v1",
    )
    request = text_request(
        temperature=0.2,
        max_tokens=64,
        tools=(ToolSpec(name="echo", description="Echo", parameters={"type": "object"}),),
    )

    await collect(backend, request)

    assert recorded["method"] == "POST"
    assert recorded["url"] == "https://api.reflection.ai/openai/v1/chat/completions"
    assert recorded["headers"]["authorization"] == "Bearer secret-key"
    body = recorded["body"]
    assert body["model"] == "Beam-1.0-501B-A23B"
    assert body["messages"] == [{"role": "user", "content": "hello"}]
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["temperature"] == 0.2
    assert body["max_completion_tokens"] == 64
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "description": "Echo",
                "parameters": {"type": "object"},
            },
        }
    ]
    # No assistant history in this prompt, so the strategy header stays absent.
    assert "reflection-missing-reasoning-strategy" not in recorded["headers"]


async def test_request_with_assistant_history_sets_missing_reasoning_header() -> None:
    recorded: dict = {}
    backend = make_backend(transport=recording_transport(FINALIZE, recorded))
    request = text_request(
        messages=(
            UserMessage(id="m1", content=(TextPart("q"),)),
            AssistantMessage(
                id="m2",
                content=(TextPart("a"),),
                tool_calls=(ToolCall(id="call-1", name="echo", arguments={"raw": "x"}),),
            ),
            ToolMessage(id="m3", tool_call_id="call-1", content=(TextPart("done"),)),
        ),
    )

    await collect(backend, request)

    headers = recorded["headers"]
    assert headers["reflection-missing-reasoning-strategy"] == "auto"
    assert recorded["body"]["messages"] == [
        {"role": "user", "content": "q"},
        {
            "role": "assistant",
            "content": "a",
            "tool_calls": [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "echo", "arguments": '{"raw": "x"}'},
                }
            ],
        },
        {"role": "tool", "content": "done", "tool_call_id": "call-1"},
    ]


async def test_explicit_model_override_replaces_default() -> None:
    recorded: dict = {}
    backend = make_backend(transport=recording_transport(FINALIZE, recorded))

    await collect(backend, text_request(model="selected-model"))

    assert recorded["body"]["model"] == "selected-model"


async def test_missing_model_fails_without_network() -> None:
    contacted = []

    async def handler(request: httpx.Request) -> httpx.Response:
        contacted.append(request)
        return httpx.Response(200, request=request)

    backend = make_backend(model=None, transport=httpx.MockTransport(handler))
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.MODEL_REQUIRED
    assert contacted == []


async def test_missing_selected_model_identifies_the_agent_choice_safely() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"error": {"code": "model_not_found", "message": "private provider payload"}},
            request=request,
        )

    backend = make_backend(transport=httpx.MockTransport(handler))
    with pytest.raises(BackendError) as caught:
        await collect(backend, text_request(model="selected-model"))
    assert caught.value.kind is BackendErrorKind.MODEL_NOT_FOUND
    assert "selected-model" in caught.value.detail
    assert "private provider payload" not in caught.value.detail


def test_backend_declares_client_tools_and_usage() -> None:
    from aodev_core.domain import ToolMode

    backend = make_backend()
    assert backend.capabilities.tool_mode is ToolMode.client
    assert backend.capabilities.stateful is False
    assert backend.capabilities.reports_usage is True
    assert isinstance(backend, BackendModelCatalog)


# --- task 2.2: SSE parsing, tool-call assembly, finalization and release


def _chunk(payload: dict) -> str:
    return json.dumps(payload)


def _delta(delta: dict, finish: str | None = None, model: str = "Beam-1.0") -> str:
    return _chunk(
        {
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            "model": model,
        }
    )


USAGE_CHUNK = _chunk(
    {
        "choices": [],
        "model": "Beam-1.0",
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }
)


async def test_usage_after_finish_is_collected_in_final_chunk() -> None:
    payloads = [
        _delta({"content": "hello "}),
        _delta({"content": "world"}),
        _delta({"reasoning_content": "thinking "}),
        _delta({}, finish="stop"),
        USAGE_CHUNK,
        "[DONE]",
    ]
    backend = make_backend(transport=streaming_response(payloads))

    chunks = await collect(backend, text_request())

    from aodev_core.domain import Done, ReasoningDelta, TextDelta

    deltas = [chunk for chunk in chunks if isinstance(chunk, (TextDelta, ReasoningDelta))]
    assert [(type(c).__name__, c.text) for c in deltas] == [
        ("TextDelta", "hello "),
        ("TextDelta", "world"),
        ("ReasoningDelta", "thinking "),
    ]
    assert all(c.incremental for c in deltas)
    done = chunks[-1]
    assert isinstance(done, Done)
    assert done.finish_reason == "stop"
    assert done.model == "Beam-1.0"
    assert done.usage is not None
    assert done.usage.prompt_tokens == 11
    assert done.usage.completion_tokens == 7
    assert sum(isinstance(c, Done) for c in chunks) == 1


async def test_interleaved_tool_call_fragments_assemble_by_index() -> None:
    payloads = [
        _delta({"content": "checking "}),
        _delta(
            {
                "tool_calls": [
                    {
                        "index": 1,
                        "id": "call-b",
                        "type": "function",
                        "function": {"name": "second", "arguments": '{"n":'},
                    },
                ]
            }
        ),
        _delta(
            {
                "tool_calls": [
                    {"index": 0, "id": "call-a", "type": "function", "function": {"name": "fir"}},
                ]
            }
        ),
        _delta(
            {
                "tool_calls": [
                    {"index": 0, "function": {"name": "st", "arguments": '{"x":'}},
                    {"index": 1, "function": {"arguments": " 2}"}},
                ]
            }
        ),
        _delta(
            {"tool_calls": [{"index": 0, "function": {"arguments": " 1}"}}]},
            finish="tool_calls",
        ),
        USAGE_CHUNK,
        "[DONE]",
    ]
    backend = make_backend(transport=streaming_response(payloads))

    from aodev_core.domain import Done, TextDelta, ToolCallChunk

    chunks = await collect(backend, text_request())

    text = "".join(c.text for c in chunks if isinstance(c, TextDelta))
    assert text == "checking "
    calls = [c.call for c in chunks if isinstance(c, ToolCallChunk)]
    # Ascending index order with original ids and decoded object arguments.
    assert [call.id for call in calls] == ["call-a", "call-b"]
    assert [call.name for call in calls] == ["first", "second"]
    assert [dict(call.arguments) for call in calls] == [{"x": 1}, {"n": 2}]
    done = chunks[-1]
    assert isinstance(done, Done)
    assert done.finish_reason == "tool_calls"
    # Tool calls are emitted after streaming but before the final chunk.
    last_call_index = max(i for i, c in enumerate(chunks) if isinstance(c, ToolCallChunk))
    assert all(isinstance(c, Done) for c in chunks[last_call_index + 1 :])


async def test_invalid_tool_arguments_fail_before_any_call_is_exposed() -> None:
    payloads = [
        _delta(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call-a",
                        "type": "function",
                        "function": {"name": "broken", "arguments": "{not json"},
                    },
                ]
            },
            finish="tool_calls",
        ),
        "[DONE]",
    ]
    backend = make_backend(transport=streaming_response(payloads))

    from aodev_core.domain import ToolCallChunk

    seen = []
    with pytest.raises(BackendError) as excinfo:
        seen = [chunk async for chunk in backend.stream(text_request())]

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert not any(isinstance(c, ToolCallChunk) for c in seen)


async def test_non_object_tool_arguments_fail() -> None:
    payloads = [
        _delta(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call-a",
                        "type": "function",
                        "function": {"name": "list", "arguments": "[1, 2]"},
                    },
                ]
            },
            finish="tool_calls",
        ),
        "[DONE]",
    ]
    backend = make_backend(transport=streaming_response(payloads))

    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_tool_call_missing_id_or_name_fails() -> None:
    payloads = [
        _delta(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "type": "function",
                        "function": {"name": "anon", "arguments": "{}"},
                    },
                ]
            },
            finish="tool_calls",
        ),
        "[DONE]",
    ]
    backend = make_backend(transport=streaming_response(payloads))

    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_truncated_stream_without_done_fails_without_final_chunk() -> None:
    payloads = [
        _delta({"content": "partial"}),
        _delta({}, finish="stop"),
    ]
    backend = make_backend(transport=streaming_response(payloads))

    from aodev_core.domain import Done

    seen = []
    with pytest.raises(BackendError) as excinfo:
        seen = [chunk async for chunk in backend.stream(text_request())]

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert not any(isinstance(c, Done) for c in seen)


async def test_stream_without_finish_reason_fails() -> None:
    payloads = [_delta({"content": "text"}), "[DONE]"]
    backend = make_backend(transport=streaming_response(payloads))

    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_malformed_event_json_fails() -> None:
    backend = make_backend(transport=streaming_response(["{broken json", "[DONE]"]))

    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_in_stream_error_event_maps_to_unavailable() -> None:
    error = _chunk(
        {"error": {"code": None, "type": "upstream_unavailable_error", "message": "later"}}
    )
    backend = make_backend(transport=streaming_response([error]))

    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.UNAVAILABLE
    assert "later" not in excinfo.value.detail


async def test_cancellation_releases_the_http_response() -> None:
    lines = [
        _delta({"content": "delta-1 "}),
        _delta({"content": "delta-2 "}),
        _delta({}, finish="stop"),
        "[DONE]",
    ]
    content = _sse(*lines)
    tracker = _TrackingStream(content)

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=tracker, request=request)

    backend = make_backend(transport=httpx.MockTransport(handler))
    stream = backend.stream(text_request())

    from aodev_core.domain import TextDelta

    first = await anext(stream)
    assert isinstance(first, TextDelta)
    assert tracker.closed is False

    await stream.aclose()

    assert tracker.closed is True
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


class _TrackingStream(httpx.AsyncByteStream):
    """A response body that records whether httpx released it."""

    def __init__(self, content: bytes) -> None:
        self._content = content
        self.closed = False

    async def __aiter__(self):
        # Split into two chunks so the consumer pauses mid-stream.
        middle = len(self._content) // 2
        yield self._content[:middle]
        yield self._content[middle:]

    async def aclose(self) -> None:
        self.closed = True
