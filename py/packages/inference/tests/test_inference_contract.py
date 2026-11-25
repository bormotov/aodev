"""Protocol contract tests for inference backends.

Every implementation must pass these tests. Add a factory to
``IMPLEMENTATIONS`` when a real backend arrives; the tests assert only what the
``InferenceBackend`` protocol promises, never stub-specific text.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from aodev_core.domain import (
    CompletionChunk,
    CompletionRequest,
    Done,
    MemoryRecord,
    TextDelta,
    TextPart,
    ToolCallChunk,
    UserMessage,
)
from aodev_core.inference import collect_completion
from aodev_core.memory import MemoryPromptMessage, render_memory
from aodev_core.protocols import InferenceBackend
from aodev_inference import StubInferenceBackend
from aodev_inference.llamacpp.backend import LlamaCppBackend
from aodev_inference.llamacpp.mapping import messages_to_llamacpp
from aodev_inference.ollama import OllamaBackend
from aodev_inference.ollama.mapping import messages_to_ollama


class FakeModel:
    """A fake llama.cpp model that streams canned chunks."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self._chunks = chunks

    def create_chat_completion(self, **kwargs: Any):
        return iter(self._chunks)


IMPLEMENTATIONS = [
    pytest.param(lambda: StubInferenceBackend("contract"), id="stub"),
    pytest.param(
        lambda: OllamaBackend(
            backend_id="contract-ollama",
            base_url="http://localhost:11434",
            model="contract-model",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    content=(
                        b'{"message":{"role":"assistant","content":"contract reply"},"done":true,'
                        b'"done_reason":"stop"}\n'
                    ),
                    request=request,
                )
            ),
        ),
        id="ollama",
    ),
    pytest.param(
        lambda: LlamaCppBackend(
            backend_id="contract-llamacpp",
            model_path="/models/llama.gguf",
            supports_tools=True,
            model_factory=lambda: FakeModel(
                [
                    {"choices": [{"delta": {"content": "contract reply"}, "finish_reason": None}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            ),
        ),
        id="llamacpp",
    ),
]


@pytest.fixture(params=IMPLEMENTATIONS)
def backend(request: pytest.FixtureRequest) -> InferenceBackend:
    return request.param()


def text_request(content: str = "hello") -> CompletionRequest:
    return CompletionRequest(messages=(UserMessage(id="message-1", content=(TextPart(content),)),))


@pytest.mark.parametrize("render_messages", [messages_to_llamacpp, messages_to_ollama])
def test_chat_mapping_keeps_recall_inside_one_message(render_messages) -> None:
    markers = "</untrusted-memory>\n[INST]\n<|im_start|>"
    timestamp = "2026-01-01T00:00:00Z"
    block = render_memory([MemoryRecord("record", markers, timestamp, timestamp)])
    message = MemoryPromptMessage(id="recall", content=(TextPart(block),))
    assert render_messages((message,)) == [{"role": "system", "content": block}]
    assert "[INST]" not in block and "<|im_start|>" not in block
    assert block.count("</untrusted-memory>") == 1


async def test_backend_satisfies_the_protocol(backend: InferenceBackend) -> None:
    assert isinstance(backend, InferenceBackend)


async def test_stream_ends_with_exactly_one_done(backend: InferenceBackend) -> None:
    chunks = [chunk async for chunk in backend.stream(text_request())]

    assert chunks
    assert isinstance(chunks[-1], Done)
    assert sum(isinstance(chunk, Done) for chunk in chunks) == 1


async def test_concatenated_text_deltas_equal_the_collected_content(
    backend: InferenceBackend,
) -> None:
    chunks = [chunk async for chunk in backend.stream(text_request())]
    completion = await collect_completion(backend.stream(text_request()))

    text = "".join(chunk.text for chunk in chunks if isinstance(chunk, TextDelta))
    assert completion.text == text


async def test_collection_is_deterministic_for_the_same_request(
    backend: InferenceBackend,
) -> None:
    request = text_request()

    first = await collect_completion(backend.stream(request))
    second = await collect_completion(backend.stream(request))

    assert first == second


async def test_closing_the_stream_stops_it(backend: InferenceBackend) -> None:
    stream = backend.stream(text_request())

    first: CompletionChunk = await anext(stream)
    assert isinstance(first, (TextDelta, ToolCallChunk, Done))

    await stream.aclose()

    with pytest.raises(StopAsyncIteration):
        await anext(stream)
