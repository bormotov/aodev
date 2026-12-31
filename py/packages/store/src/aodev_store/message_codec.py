"""Private serialization for persisted messages."""

from __future__ import annotations

import json
from dataclasses import asdict, replace

from aodev_core.delegation import DelegatedAssignment
from aodev_core.domain import (
    AssistantMessage,
    Author,
    CommandArgumentRange,
    CommandDisplay,
    CommandProvenance,
    GenerationInfo,
    Interruption,
    Message,
    ReasoningPart,
    SystemMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    Turn,
    UnknownPart,
    Usage,
    UserMessage,
)


def stored_message(message: Message, timestamp: str) -> Message:
    if isinstance(message, SystemMessage):
        raise ValueError("system messages cannot be stored in sessions")
    return replace(message, created_at=message.created_at or timestamp, allow_unknown=True)


def bind_turn_input(turn: Turn, message: UserMessage) -> UserMessage:
    if turn.status != "running" or turn.input_message_id != message.id:
        raise ValueError("admission requires a running turn and its input message")
    if message.turn_id not in (None, turn.id):
        raise ValueError("admitted input must belong to its own turn")
    return replace(message, turn_id=turn.id, allow_unknown=True)


def link_interrupted_message(message: AssistantMessage, turn_id: str) -> AssistantMessage:
    if not isinstance(message, AssistantMessage):
        raise ValueError("an interrupted generation must store an assistant message")
    generation = message.generation
    interruption = generation.interruption if generation else None
    if message.turn_id not in (None, turn_id) or (
        interruption is not None and interruption.turn_id not in (None, turn_id)
    ):
        raise ValueError("interrupted message must belong to the failing turn")
    if generation is not None and interruption is not None:
        generation = replace(generation, interruption=replace(interruption, turn_id=turn_id))
    return replace(message, turn_id=turn_id, generation=generation, allow_unknown=True)


def message_is_visible(message: Message) -> bool:
    """Return whether a message belongs in the user-facing session history."""
    if not isinstance(message, AssistantMessage):
        return True
    if message.tool_calls or any(
        not isinstance(part, (TextPart, ReasoningPart)) or part.text.strip()
        for part in message.content
    ):
        return True
    generation = message.generation
    if generation is None:
        return False
    usage = generation.usage
    if usage is not None and any(
        count is not None and count > 0 for count in (usage.prompt_tokens, usage.completion_tokens)
    ):
        return True
    reason = generation.finish_reason
    return bool(reason and reason.strip() and reason.strip() != "stop")


def author_to_json(author: Author | None) -> str | None:
    """Serialize an author identity, or ``None`` when the message has none."""
    if author is None:
        return None
    return json.dumps({"kind": author.kind, "id": author.id}, ensure_ascii=False)


def author_from_json(text: str | None) -> Author | None:
    """Read back an author identity, or ``None`` when the row carries none."""
    if not text:
        return None
    data = json.loads(text)
    return Author(kind=data["kind"], id=data["id"])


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
        data = asdict(message.generation)
        # Ordinary generations keep their legacy shape: the optional
        # interruption key is written only when an interruption is recorded.
        if data.get("interruption") is None:
            data.pop("interruption", None)
        return json.dumps(data, ensure_ascii=False)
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
        "author": author_from_json(row["author_json"]),
        "participant_id": row["participant_id"] if "participant_id" in row.keys() else None,
        "turn_id": row["turn_id"] if "turn_id" in row.keys() else None,
        "addressed_participant_ids": (
            tuple(json.loads(row["addressed_participant_ids_json"]))
            if "addressed_participant_ids_json" in row.keys()
            and row["addressed_participant_ids_json"] is not None
            else None
        ),
        "mentions_applied": (
            bool(row["mentions_applied"])
            if "mentions_applied" in row.keys() and row["mentions_applied"] is not None
            else None
        ),
        "allow_unknown": True,
    }
    if row["role"] == "user":
        command = row["command_json"] if "command_json" in row.keys() else None
        provenance = None
        if command:
            data = json.loads(command)
            display = data.pop("display", None)
            if display is not None:
                data["display"] = CommandDisplay(
                    display["command_line"],
                    tuple(CommandArgumentRange(**span) for span in display["argument_ranges"]),
                    tuple(display["default_positions"]),
                )
            provenance = CommandProvenance(**data)
        delegation = row["delegation_json"] if "delegation_json" in row.keys() else None
        return UserMessage(
            **kwargs,
            command=provenance,
            delegation=DelegatedAssignment.from_record(json.loads(delegation))
            if delegation
            else None,
        )
    if row["role"] == "assistant":
        calls = tuple(
            ToolCall(
                id=call["id"],
                name=call["name"],
                arguments=call.get("arguments", {}),
                label=call.get("label"),
                participant_id=call.get("participant_id"),
                approval_id=call.get("approval_id"),
            )
            for call in json.loads(row["tool_calls"] or "[]")
        )
        data = json.loads(row["generation_json"]) if row["generation_json"] else None
        if data is not None and data.get("usage") is not None:
            data["usage"] = Usage(**data["usage"])
        # Legacy rows carry no interruption key; interrupted rows decode it
        # back into the structured record.
        if data is not None and data.get("interruption") is not None:
            data["interruption"] = Interruption(**data["interruption"])
        assistant_kwargs = dict(kwargs)
        assistant_kwargs.pop("addressed_participant_ids")
        assistant_kwargs.pop("mentions_applied")
        assistant_kwargs["needs_user_attention"] = (
            bool(row["needs_user_attention"])
            if "needs_user_attention" in row.keys() and row["needs_user_attention"] is not None
            else None
        )
        return AssistantMessage(
            **assistant_kwargs,
            tool_calls=calls,
            generation=GenerationInfo(**data) if data else None,
        )
    if row["role"] == "tool":
        tool_kwargs = dict(kwargs)
        tool_kwargs.pop("addressed_participant_ids")
        tool_kwargs.pop("mentions_applied")
        return ToolMessage(
            **tool_kwargs,
            tool_call_id=row["tool_call_id"],
            loaded_skill_id=row["loaded_skill_id"] if "loaded_skill_id" in row.keys() else None,
        )
    raise ValueError(f"unsupported stored message role: {row['role']}")
