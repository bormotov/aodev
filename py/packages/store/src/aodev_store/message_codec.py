"""Private serialization for persisted messages."""

from __future__ import annotations

import json
from dataclasses import asdict, replace

from aodev_core.domain import (
    AssistantMessage,
    GenerationInfo,
    Message,
    ReasoningPart,
    SystemMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    UnknownPart,
    Usage,
    UserMessage,
)


def stored_message(message: Message, timestamp: str) -> Message:
    if isinstance(message, SystemMessage):
        raise ValueError("system messages cannot be stored in sessions")
    return replace(message, created_at=message.created_at or timestamp, allow_unknown=True)


def parts_to_json(message: Message) -> str:
    parts = []
    for part in message.content:
        if isinstance(part, TextPart):
            parts.append({"type": "text", "text": part.text})
        elif isinstance(part, ReasoningPart):
            parts.append({"type": "reasoning", "text": part.text})
        else:
            parts.append(dict(part.data))
    return json.dumps(parts, ensure_ascii=False)


def generation_to_json(message: Message) -> str | None:
    if isinstance(message, AssistantMessage) and message.generation is not None:
        return json.dumps(asdict(message.generation), ensure_ascii=False)
    return None


def row_to_message(row) -> Message:
    parts = []
    for data in json.loads(row["content_json"]):
        kind = data["type"]
        if kind == "text":
            parts.append(TextPart(data["text"]))
        elif kind == "reasoning":
            parts.append(ReasoningPart(data["text"]))
        else:
            parts.append(UnknownPart(kind, data))
    kwargs = {
        "id": row["id"],
        "content": tuple(parts),
        "created_at": row["created_at"],
        "allow_unknown": True,
    }
    if row["role"] == "user":
        return UserMessage(**kwargs)
    if row["role"] == "assistant":
        calls = tuple(
            ToolCall(id=call["id"], name=call["name"], arguments=call.get("arguments", {}))
            for call in json.loads(row["tool_calls"] or "[]")
        )
        data = json.loads(row["generation_json"]) if row["generation_json"] else None
        if data is not None and data.get("usage") is not None:
            data["usage"] = Usage(**data["usage"])
        return AssistantMessage(
            **kwargs, tool_calls=calls, generation=GenerationInfo(**data) if data else None
        )
    if row["role"] == "tool":
        return ToolMessage(**kwargs, tool_call_id=row["tool_call_id"])
    raise ValueError(f"unsupported stored message role: {row['role']}")
