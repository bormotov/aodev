"""Regression tests for provider-facing message conversion."""

from __future__ import annotations

import json

from aodev_core.domain import AssistantMessage, ToolCall
from aodev_inference.chat_completions import chat_messages


def test_labeled_tool_call_omits_the_label_from_the_provider_payload() -> None:
    message = AssistantMessage(
        id="m-1",
        content=(),
        tool_calls=(
            ToolCall(
                id="call-1",
                name="load_skill",
                arguments={"skill_id": "skill-1"},
                label="python",
            ),
        ),
    )

    payload = chat_messages([message])

    call = payload[0]["tool_calls"][0]
    assert set(call) == {"id", "type", "function"}
    assert set(call["function"]) == {"name", "arguments"}
    assert call["function"]["name"] == "load_skill"
    assert json.loads(call["function"]["arguments"]) == {"skill_id": "skill-1"}
    assert "label" not in json.dumps(payload)
