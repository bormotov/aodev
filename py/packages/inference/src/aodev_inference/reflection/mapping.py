"""Pure mapping between domain objects and Reflection's chat format."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from aodev_core.domain import (
    AssistantMessage,
    Message,
    ToolSpec,
)


def messages_to_reflection(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert domain messages to Reflection chat messages.

    Only text content is projected: stored reasoning and unknown transcript
    parts never reach the provider, and tool results keep the id of the call
    they answer.
    """

    converted: list[dict[str, Any]] = []
    for message in messages:
        entry: dict[str, Any] = {"role": message.role, "content": message.text}
        if isinstance(message, AssistantMessage) and message.tool_calls:
            entry["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(dict(call.arguments)),
                    },
                }
                for call in message.tool_calls
            ]
        if message.role == "tool":
            entry["tool_call_id"] = message.tool_call_id
        converted.append(entry)
    return converted


def tools_to_reflection(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    """Convert domain tool specs to Reflection function declarations."""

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


def has_assistant_history(messages: Sequence[Message]) -> bool:
    """Report whether the prompt replays prior assistant turns."""

    return any(isinstance(message, AssistantMessage) for message in messages)
