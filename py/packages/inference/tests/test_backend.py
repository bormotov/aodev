from aodev_core.domain import (
    AssistantMessage,
    CompletionRequest,
    Done,
    Message,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    Usage,
    UserMessage,
)
from aodev_core.inference import collect_completion
from aodev_inference import StubInferenceBackend


def request_with(*messages: Message) -> CompletionRequest:
    return CompletionRequest(messages=messages)


async def collect(backend: StubInferenceBackend, request: CompletionRequest):
    return await collect_completion(backend.stream(request))


async def test_reply_names_backend_counts_messages_and_echoes_the_prompt() -> None:
    backend = StubInferenceBackend("test-backend")
    request = request_with(
        SystemMessage(id="m1", content=(TextPart("Be nice."),)),
        UserMessage(id="m2", content=(TextPart("hello"),)),
        AssistantMessage(id="m3", content=(TextPart("hi"),)),
    )

    completion = await collect(backend, request)

    assert completion.tool_calls == ()
    assert completion.content
    assert "[stub-inference backend=test-backend]" in completion.text
    assert "model received 3 message(s) as the prompt:" in completion.text
    assert "system: Be nice." in completion.text
    assert "user: hello" in completion.text
    assert "assistant: hi" in completion.text
    assert "No real inference was performed." in completion.text


async def test_replies_are_deterministic() -> None:
    backend = StubInferenceBackend("test-backend")
    request = request_with(UserMessage(id="m1", content=(TextPart("hello"),)))

    first = await collect(backend, request)
    second = await collect(backend, request)

    assert first == second


async def test_tool_directive_returns_one_tool_call() -> None:
    backend = StubInferenceBackend()
    request = request_with(
        UserMessage(id="m1", content=(TextPart("/tool echo hello world"),)),
    )

    completion = await collect(backend, request)

    assert completion.content == ()
    assert completion.tool_calls == (
        ToolCall(id="stub-call-1", name="echo", arguments={"raw": "hello world"}),
    )


async def test_tool_directive_without_rest_uses_an_empty_string() -> None:
    backend = StubInferenceBackend()
    request = request_with(UserMessage(id="m1", content=(TextPart("/tool echo"),)))

    completion = await collect(backend, request)

    assert completion.tool_calls == (
        ToolCall(id="stub-call-1", name="echo", arguments={"raw": ""}),
    )


async def test_reply_after_a_tool_result_quotes_the_prompt() -> None:
    backend = StubInferenceBackend()
    request = request_with(
        UserMessage(id="m1", content=(TextPart("/tool echo hello"),)),
        ToolMessage(id="m2", content=(TextPart("result text"),), tool_call_id="call-1"),
    )

    completion = await collect(backend, request)

    assert completion.tool_calls == ()
    assert completion.content
    assert "tool: result text" in completion.text


async def test_streams_line_by_line_and_ends_with_one_done() -> None:
    backend = StubInferenceBackend()
    request = request_with(UserMessage(id="m1", content=(TextPart("hello"),)))

    chunks = [chunk async for chunk in backend.stream(request)]

    assert all(isinstance(chunk, TextDelta) for chunk in chunks[:-1])
    assert len(chunks) > 2
    assert isinstance(chunks[-1], Done)
    assert chunks[-1].finish_reason == "stop"
    assert "".join(chunk.text for chunk in chunks[:-1]) == (await collect(backend, request)).text


async def test_batched_reply_deltas_bypass_repetition_detection() -> None:
    """The stub's reply is computed up front: its deltas stay non-incremental
    so the repetition detector never sees batch output wrapped as deltas."""
    backend = StubInferenceBackend()
    request = request_with(UserMessage(id="m1", content=(TextPart("hello"),)))

    chunks = [chunk async for chunk in backend.stream(request)]

    deltas = [chunk for chunk in chunks if isinstance(chunk, TextDelta)]
    assert deltas
    assert all(delta.incremental is False for delta in deltas)


async def test_tool_directive_streams_one_tool_call_then_done() -> None:
    backend = StubInferenceBackend()
    request = request_with(UserMessage(id="m1", content=(TextPart("/tool echo hi"),)))

    chunks = [chunk async for chunk in backend.stream(request)]

    assert len(chunks) == 2
    assert isinstance(chunks[0], ToolCallChunk)
    assert chunks[0].call.name == "echo"
    assert isinstance(chunks[1], Done)


async def test_check_reports_ready() -> None:
    status = await StubInferenceBackend("test-backend").check()

    assert status.ok is True
    assert "test-backend" in status.detail


async def test_thinking_directive_precedes_normal_reply() -> None:
    backend = StubInferenceBackend()
    chunks = [
        chunk
        async for chunk in backend.stream(
            request_with(UserMessage("u", (TextPart("/think private"),)))
        )
    ]
    assert type(chunks[0]).__name__ == "ReasoningDelta"
    assert chunks[0].text == "private"
    assert any(isinstance(chunk, TextDelta) for chunk in chunks[1:])


async def test_reply_reports_generation_metadata() -> None:
    """Spec scenario: generation metadata is present on a reply."""
    backend = StubInferenceBackend("test-backend")
    request = request_with(UserMessage(id="m1", content=(TextPart("hello"),)))

    completion = await collect(backend, request)

    assert completion.model == "stub-1"
    assert completion.finish_reason == "stop"
    assert completion.usage == Usage(prompt_tokens=12, completion_tokens=24)


async def test_generation_metadata_is_reproducible() -> None:
    """Spec scenario: generation metadata is deterministic."""
    backend = StubInferenceBackend("test-backend")
    request = request_with(UserMessage(id="m1", content=(TextPart("hello"),)))

    first = await collect(backend, request)
    second = await collect(backend, request)

    assert (first.model, first.finish_reason, first.usage) == (
        second.model,
        second.finish_reason,
        second.usage,
    )


async def test_tool_call_stream_reports_generation_metadata() -> None:
    backend = StubInferenceBackend()
    request = request_with(UserMessage(id="m1", content=(TextPart("/tool echo hi"),)))

    completion = await collect(backend, request)

    assert completion.tool_calls
    assert completion.model == "stub-1"
    assert completion.finish_reason == "stop"
    assert completion.usage == Usage(prompt_tokens=12, completion_tokens=24)
