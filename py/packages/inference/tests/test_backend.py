from aodev_core.domain import (
    CompletionRequest,
    Done,
    Message,
    TextDelta,
    ToolCall,
    ToolCallChunk,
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
        Message(id="m1", role="system", content="Be nice."),
        Message(id="m2", role="user", content="hello"),
        Message(id="m3", role="assistant", content="hi"),
    )

    completion = await collect(backend, request)

    assert completion.tool_calls == ()
    assert completion.content is not None
    assert "[stub-inference backend=test-backend]" in completion.content
    assert "model received 3 message(s) as the prompt:" in completion.content
    assert "system: Be nice." in completion.content
    assert "user: hello" in completion.content
    assert "assistant: hi" in completion.content
    assert "No real inference was performed." in completion.content


async def test_replies_are_deterministic() -> None:
    backend = StubInferenceBackend("test-backend")
    request = request_with(Message(id="m1", role="user", content="hello"))

    first = await collect(backend, request)
    second = await collect(backend, request)

    assert first == second


async def test_tool_directive_returns_one_tool_call() -> None:
    backend = StubInferenceBackend()
    request = request_with(
        Message(id="m1", role="user", content="/tool echo hello world"),
    )

    completion = await collect(backend, request)

    assert completion.content is None
    assert completion.tool_calls == (
        ToolCall(id="stub-call-1", name="echo", arguments={"raw": "hello world"}),
    )


async def test_tool_directive_without_rest_uses_an_empty_string() -> None:
    backend = StubInferenceBackend()
    request = request_with(Message(id="m1", role="user", content="/tool echo"))

    completion = await collect(backend, request)

    assert completion.tool_calls == (
        ToolCall(id="stub-call-1", name="echo", arguments={"raw": ""}),
    )


async def test_reply_after_a_tool_result_quotes_the_prompt() -> None:
    backend = StubInferenceBackend()
    request = request_with(
        Message(id="m1", role="user", content="/tool echo hello"),
        Message(id="m2", role="tool", content="result text"),
    )

    completion = await collect(backend, request)

    assert completion.tool_calls == ()
    assert completion.content is not None
    assert "tool: result text" in completion.content


async def test_streams_line_by_line_and_ends_with_one_done() -> None:
    backend = StubInferenceBackend()
    request = request_with(Message(id="m1", role="user", content="hello"))

    chunks = [chunk async for chunk in backend.stream(request)]

    assert all(isinstance(chunk, TextDelta) for chunk in chunks[:-1])
    assert len(chunks) > 2
    assert isinstance(chunks[-1], Done)
    assert chunks[-1].finish_reason == "stop"
    assert "".join(chunk.text for chunk in chunks[:-1]) == (await collect(backend, request)).content


async def test_tool_directive_streams_one_tool_call_then_done() -> None:
    backend = StubInferenceBackend()
    request = request_with(Message(id="m1", role="user", content="/tool echo hi"))

    chunks = [chunk async for chunk in backend.stream(request)]

    assert len(chunks) == 2
    assert isinstance(chunks[0], ToolCallChunk)
    assert chunks[0].call.name == "echo"
    assert isinstance(chunks[1], Done)


async def test_check_reports_ready() -> None:
    status = await StubInferenceBackend("test-backend").check()

    assert status.ok is True
    assert "test-backend" in status.detail
