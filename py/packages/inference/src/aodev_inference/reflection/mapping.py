"""Mapping helpers for Reflection chat requests."""

from __future__ import annotations

from collections.abc import Sequence

from aodev_core.domain import AssistantMessage, Message

from aodev_inference.chat_completions import chat_messages as messages_to_reflection
from aodev_inference.chat_completions import chat_tools as tools_to_reflection

__all__ = ["has_assistant_history", "messages_to_reflection", "tools_to_reflection"]


def has_assistant_history(messages: Sequence[Message]) -> bool:
    """Report whether the prompt replays prior assistant turns."""

    return any(isinstance(message, AssistantMessage) for message in messages)
