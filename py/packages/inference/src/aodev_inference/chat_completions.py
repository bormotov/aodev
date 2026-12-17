"""Pure mapping between domain objects and the Chat Completions wire format."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from aodev_core.domain import (
    AssistantMessage,
    Message,
    ToolSpec,
)


def chat_messages(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert domain messages to Chat Completions messages.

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
                        "arguments": json.dumps(dict(call.arguments), ensure_ascii=False),
                    },
                }
                for call in message.tool_calls
            ]
        if message.role == "tool":
            entry["tool_call_id"] = message.tool_call_id
        converted.append(entry)
    return converted


def chat_tools(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    """Convert domain tool specs to Chat Completions function declarations."""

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
