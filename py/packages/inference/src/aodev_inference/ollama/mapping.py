"""Pure mapping between domain objects and Ollama's chat format."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from aodev_core.domain import (
    AssistantMessage,
    CompletionChunk,
    Done,
    Message,
    ReasoningDelta,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolSpec,
    Usage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import IdGenerator


def messages_to_ollama(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert domain messages to Ollama chat messages."""

    tool_names = _tool_call_names(messages)
    converted: list[dict[str, Any]] = []
    for message in messages:
        entry: dict[str, Any] = {"role": message.role, "content": message.text}
        if isinstance(message, AssistantMessage) and message.tool_calls:
            entry["tool_calls"] = [
                {
                    "id": call.id,
                    "function": {
                        "name": call.name,
                        "arguments": dict(call.arguments),
                    },
                }
                for call in message.tool_calls
            ]
        if message.role == "tool":
            entry["tool_call_id"] = message.tool_call_id
            if message.tool_call_id is not None and message.tool_call_id in tool_names:
                entry["tool_name"] = tool_names[message.tool_call_id]
        converted.append(entry)
    return converted


def tools_to_ollama(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    """Convert domain tool specs to Ollama's function schema."""

    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": dict(tool.parameters),
            },
        }
        for tool in tools
    ]


def chunks_from_message(
    message: Mapping[str, Any],
    ids: IdGenerator,
    *,
    incremental: bool = False,
) -> list[CompletionChunk]:
    """Convert one Ollama response message to text and tool-call chunks.

    ``incremental`` marks fragments that arrived while generation was still
    in progress; completed-response callers leave it unset.
    """

    chunks: list[CompletionChunk] = []
    thinking = message.get("thinking")
    if isinstance(thinking, str) and thinking:
        chunks.append(ReasoningDelta(thinking, incremental=incremental))
    content = message.get("content")
    if isinstance(content, str) and content:
        chunks.append(TextDelta(content, incremental=incremental))
    raw_calls = message.get("tool_calls")
    if raw_calls is not None:
        if not isinstance(raw_calls, list):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "response message.tool_calls must be a list",
            )
        for raw_call in raw_calls:
            chunks.append(ToolCallChunk(_tool_call_from_ollama(raw_call, ids)))
    return chunks


def done_from_response(data: Mapping[str, Any]) -> Done:
    """Build the final chunk from an Ollama done response."""

    reason = data.get("done_reason")
    finish_reason = reason if isinstance(reason, str) and reason else "stop"
    return Done(
        finish_reason=finish_reason,
        usage=_usage_from_response(data),
        model=data.get("model") if isinstance(data.get("model"), str) else None,
    )


def _tool_call_names(messages: Sequence[Message]) -> dict[str, str]:
    names: dict[str, str] = {}
    for message in messages:
        if isinstance(message, AssistantMessage):
            for call in message.tool_calls:
                names[call.id] = call.name
    return names


def _tool_call_from_ollama(raw_call: Any, ids: IdGenerator) -> ToolCall:
    if not isinstance(raw_call, Mapping):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, "tool call must be an object")
    function = raw_call.get("function")
    if not isinstance(function, Mapping):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool call is missing its function",
        )
    name = function.get("name")
    if not isinstance(name, str) or not name:
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool call is missing its function name",
        )
    arguments = function.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, Mapping):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool call arguments must be an object",
        )
    call_id = raw_call.get("id")
    if not isinstance(call_id, str) or not call_id:
        call_id = ids.new_id()
    return ToolCall(id=call_id, name=name, arguments=dict(arguments))


def _usage_from_response(data: Mapping[str, Any]) -> Usage | None:
    prompt_tokens = data.get("prompt_eval_count")
    completion_tokens = data.get("eval_count")
    if prompt_tokens is None and completion_tokens is None:
        return None
    return Usage(
        prompt_tokens=int(prompt_tokens or 0),
        completion_tokens=int(completion_tokens or 0),
    )
