from aodev_core.domain import CompletionRequest, Message, ToolCall
from aodev_inference import StubInferenceBackend


def request_with(*messages: Message) -> CompletionRequest:
    return CompletionRequest(messages=messages)


async def test_reply_names_backend_counts_messages_and_echoes_the_prompt() -> None:
    backend = StubInferenceBackend("test-backend")
    request = request_with(
        Message(id="m1", role="system", content="Be nice."),
        Message(id="m2", role="user", content="hello"),
        Message(id="m3", role="assistant", content="hi"),
    )

    completion = await backend.complete(request)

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

    first = await backend.complete(request)
    second = await backend.complete(request)

    assert first == second


async def test_tool_directive_returns_one_tool_call() -> None:
    backend = StubInferenceBackend()
    request = request_with(
        Message(id="m1", role="user", content="/tool echo hello world"),
    )

    completion = await backend.complete(request)

    assert completion.content is None
    assert completion.tool_calls == (
        ToolCall(id="stub-call-1", name="echo", arguments={"raw": "hello world"}),
    )


async def test_tool_directive_without_rest_uses_an_empty_string() -> None:
    backend = StubInferenceBackend()
    request = request_with(Message(id="m1", role="user", content="/tool echo"))

    completion = await backend.complete(request)

    assert completion.tool_calls == (
        ToolCall(id="stub-call-1", name="echo", arguments={"raw": ""}),
    )


async def test_reply_after_a_tool_result_quotes_the_prompt() -> None:
    backend = StubInferenceBackend()
    request = request_with(
        Message(id="m1", role="user", content="/tool echo hello"),
        Message(id="m2", role="tool", content="result text"),
    )

    completion = await backend.complete(request)

    assert completion.tool_calls == ()
    assert completion.content is not None
    assert "tool: result text" in completion.content
