"""Pure request mapping between domain objects and Reflection's chat format."""

from aodev_core.domain import (
    AssistantMessage,
    ReasoningPart,
    SystemMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    ToolSpec,
    UnknownPart,
    UserMessage,
)
from aodev_inference.reflection.mapping import (
    has_assistant_history,
    messages_to_reflection,
    tools_to_reflection,
)


def test_messages_to_reflection_converts_roles_and_content() -> None:
    messages = [
        SystemMessage(id="m1", content=(TextPart("Be nice."),)),
        UserMessage(id="m2", content=(TextPart("hello"),)),
        AssistantMessage(id="m3", content=(TextPart("hi there"),)),
    ]

    result = messages_to_reflection(messages)

    assert result == [
        {"role": "system", "content": "Be nice."},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]


def test_assistant_tool_calls_keep_ids_and_json_arguments() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-7", name="echo", arguments={"raw": "a"}),),
        ),
    ]

    (entry,) = messages_to_reflection(messages)

    assert entry["role"] == "assistant"
    assert entry["tool_calls"] == [
        {
            "id": "call-7",
            "type": "function",
            "function": {"name": "echo", "arguments": '{"raw": "a"}'},
        }
    ]


def test_tool_result_links_to_original_call_id() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-9", name="echo"),),
        ),
        ToolMessage(id="m2", tool_call_id="call-9", content=(TextPart('{"ok": true}'),)),
    ]

    result = messages_to_reflection(messages)

    assert result[1] == {
        "role": "tool",
        "content": '{"ok": true}',
        "tool_call_id": "call-9",
    }


def test_history_is_text_only_reasoning_parts_dropped() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(
                ReasoningPart("private chain of thought"),
                TextPart("the visible answer"),
            ),
        ),
        UserMessage(id="m2", content=(TextPart("visible question"),)),
    ]

    result = messages_to_reflection(messages)

    assert result[0]["content"] == "the visible answer"
    assert "private chain of thought" not in str(result)


def test_unknown_parts_are_not_projected_into_content() -> None:
    message = AssistantMessage(
        id="m1",
        content=(TextPart("visible"), UnknownPart("citations", {"type": "citations", "data": 1})),
        allow_unknown=True,
    )

    (entry,) = messages_to_reflection([message])

    assert entry["content"] == "visible"
    assert "citations" not in str(entry)


def test_missing_reasoning_header_tracks_assistant_history() -> None:
    user_only = [UserMessage(id="m1", content=(TextPart("q"),))]
    assert has_assistant_history(user_only) is False

    with_assistant = user_only + [
        AssistantMessage(id="m2", content=(TextPart("a"),)),
    ]
    assert has_assistant_history(with_assistant) is True


def test_tools_to_reflection_declares_function_schema() -> None:
    tools = [
        ToolSpec(
            name="lookup",
            description="Look something up",
            parameters={"type": "object", "properties": {"q": {"type": "string"}}},
        ),
    ]

    assert tools_to_reflection(tools) == [
        {
            "type": "function",
            "function": {
                "name": "lookup",
                "description": "Look something up",
                "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
            },
        }
    ]
