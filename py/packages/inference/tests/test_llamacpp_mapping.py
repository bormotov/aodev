"""Pure mapping between domain objects and llama.cpp chat format."""

import asyncio

from aodev_core.domain import (
    AssistantMessage,
    Done,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolMessage,
    ToolSpec,
    UserMessage,
)
from aodev_core.inference import collect_completion
from aodev_core.protocols import IdGenerator
from aodev_inference.llamacpp.mapping import (
    chunks_from_message,
    done_from_response,
    messages_to_llamacpp,
    tools_to_llamacpp,
)


class SequentialIds(IdGenerator):
    def __init__(self, prefix: str = "call") -> None:
        self._prefix = prefix
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"{self._prefix}-{self._count}"


def test_messages_to_llamacpp_converts_roles_and_content() -> None:
    messages = [
        SystemMessage(id="m1", content=(TextPart("Be nice."),)),
        UserMessage(id="m2", content=(TextPart("hello"),)),
        AssistantMessage(id="m3", content=(TextPart("hi there"),)),
    ]

    result = messages_to_llamacpp(messages)

    assert result == [
        {"role": "system", "content": "Be nice."},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]


def test_assistant_tool_calls_map_to_llamacpp() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-1", name="echo", arguments={"raw": "a"}),),
        ),
    ]

    result = messages_to_llamacpp(messages)

    assert result == [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call-1",
                    "function": {
                        "name": "echo",
                        "arguments": {"raw": "a"},
                    },
                }
            ],
        }
    ]


def test_tool_result_carries_tool_call_id_and_tool_name() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-1", name="echo", arguments={}),),
        ),
        ToolMessage(id="m2", content=(TextPart("ok"),), tool_call_id="call-1"),
    ]

    result = messages_to_llamacpp(messages)

    assert result[1] == {
        "role": "tool",
        "content": "ok",
        "tool_call_id": "call-1",
        "tool_name": "echo",
    }


def test_tool_result_without_known_call_omits_tool_name() -> None:
    messages = [ToolMessage(id="m1", content=(TextPart("ok"),), tool_call_id="unknown")]

    result = messages_to_llamacpp(messages)

    assert result[0] == {
        "role": "tool",
        "content": "ok",
        "tool_call_id": "unknown",
    }


def test_tools_to_llamacpp_maps_name_description_and_parameters() -> None:
    tools = (ToolSpec(name="echo", description="say something", parameters={"x": "str"}),)

    result = tools_to_llamacpp(tools)

    assert result == [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "description": "say something",
                "parameters": {"x": "str"},
            },
        }
    ]


def test_chunks_from_message_extracts_text_delta() -> None:
    chunks = chunks_from_message({"content": "hello world"}, SequentialIds())

    assert chunks == [TextDelta("hello world")]


def test_chunks_from_message_extracts_tool_calls() -> None:
    chunks = chunks_from_message(
        {
            "content": "doing it",
            "tool_calls": [
                {"id": "call-1", "function": {"name": "echo", "arguments": {"raw": "a"}}},
            ],
        },
        SequentialIds(),
    )

    assert len(chunks) == 2
    assert chunks[0].text == "doing it"
    assert chunks[1].call.id == "call-1"
    assert chunks[1].call.name == "echo"
    assert chunks[1].call.arguments == {"raw": "a"}


def test_missing_tool_call_id_is_generated() -> None:
    ids = SequentialIds()
    chunks = chunks_from_message(
        {
            "content": "running",
            "tool_calls": [{"function": {"name": "echo", "arguments": {}}}],
        },
        ids,
    )

    assert chunks[1].call.id == "call-1"


def test_done_from_response_uses_done_reason_and_usage() -> None:
    done = done_from_response(
        {"done": True, "done_reason": "stop", "prompt_eval_count": 4, "eval_count": 7}
    )

    assert done.finish_reason == "stop"
    assert done.usage is not None
    assert done.usage.prompt_tokens == 4
    assert done.usage.completion_tokens == 7


def test_done_from_response_defaults_to_stop() -> None:
    done = done_from_response({"done": True})

    assert done.finish_reason == "stop"
    assert done.usage is None


def test_collect_completion_round_trip_maps_tool_calls() -> None:
    message = {
        "content": "running",
        "tool_calls": [
            {"id": "call-1", "function": {"name": "echo", "arguments": {"raw": "a"}}},
            {
                "function": {"name": "echo", "arguments": {"raw": "b"}},
            },
        ],
    }

    async def chunks():
        for chunk in chunks_from_message(message, SequentialIds(prefix="gen")):
            yield chunk
        yield Done()

    completion = asyncio.run(collect_completion(chunks()))

    assert completion.text == "running"
    ids_out = [call.id for call in completion.tool_calls]
    assert ids_out[0] == "call-1"
    assert ids_out[1] != ""
    assert ids_out[1] != ids_out[0]


def test_prompt_omits_reasoning_and_unknown_parts():
    from aodev_core.domain import AssistantMessage, ReasoningPart, TextPart, UnknownPart

    message = AssistantMessage(
        id="m",
        content=(
            ReasoningPart("secret"),
            TextPart("visible"),
            UnknownPart("future", {"type": "future", "data": "hidden"}),
        ),
        allow_unknown=True,
    )
    assert messages_to_llamacpp([message]) == [{"role": "assistant", "content": "visible"}]
