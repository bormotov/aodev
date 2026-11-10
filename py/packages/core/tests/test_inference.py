from collections.abc import AsyncIterator

import pytest
from aodev_core.domain import (
    CompletionChunk,
    Done,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    Usage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.inference import CompletionAccumulator, collect_completion


async def stream_of(*chunks: CompletionChunk) -> AsyncIterator[CompletionChunk]:
    for chunk in chunks:
        yield chunk


async def test_collects_text_in_order() -> None:
    completion = await collect_completion(
        stream_of(TextDelta("hello"), TextDelta(" "), TextDelta("world"), Done())
    )

    assert completion.content == "hello world"
    assert completion.tool_calls == ()
    assert completion.finish_reason == "stop"
    assert completion.usage is None


async def test_content_is_none_without_text() -> None:
    completion = await collect_completion(stream_of(Done()))

    assert completion.content is None


async def test_collects_tool_calls_in_order() -> None:
    first = ToolCall(id="call-1", name="echo", arguments={"text": "a"})
    second = ToolCall(id="call-2", name="echo", arguments={"text": "b"})

    completion = await collect_completion(
        stream_of(ToolCallChunk(first), ToolCallChunk(second), Done())
    )

    assert completion.tool_calls == (first, second)
    assert completion.content is None


async def test_keeps_finish_reason_and_usage() -> None:
    usage = Usage(prompt_tokens=4, completion_tokens=7)

    completion = await collect_completion(
        stream_of(TextDelta("hi"), Done(finish_reason="length", usage=usage))
    )

    assert completion.finish_reason == "length"
    assert completion.usage == usage


async def test_chunk_after_done_is_bad_response() -> None:
    with pytest.raises(BackendError) as excinfo:
        await collect_completion(stream_of(Done(), TextDelta("late")))

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


async def test_stream_without_done_is_bad_response() -> None:
    with pytest.raises(BackendError) as excinfo:
        await collect_completion(stream_of(TextDelta("partial")))

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert "Done" in str(excinfo.value)


def test_accumulator_rejects_a_second_done() -> None:
    accumulator = CompletionAccumulator()
    accumulator.add(Done())

    with pytest.raises(BackendError) as excinfo:
        accumulator.add(Done())

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
