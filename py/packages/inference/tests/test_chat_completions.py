"""Regression tests for provider-facing message conversion."""

from __future__ import annotations

import json

from aodev_core.authors import agent_author, local_human_author
from aodev_core.domain import (
    AssistantMessage,
    ReasoningPart,
    SessionParticipant,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from aodev_core.participant_context import LogSnapshot, view
from aodev_inference.chat_completions import chat_messages
from aodev_inference.llamacpp.mapping import messages_to_llamacpp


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


def test_participant_history_maps_complete_batches_before_buffered_input() -> None:
    a = SessionParticipant("a", "agent", agent_id="alpha")
    b = SessionParticipant("b", "agent", agent_id="beta")
    log = LogSnapshot(
        (
            UserMessage(
                "u1", (TextPart("first"),), author=local_human_author(), participant_id="u"
            ),
            AssistantMessage(
                "a1",
                (TextPart("checking"), ReasoningPart("hidden reasoning")),
                (
                    ToolCall("same", "read_alpha", {"path": "alpha"}, participant_id=a.id),
                    ToolCall("second", "list_alpha", participant_id=a.id),
                    ToolCall("missing", "unanswered_alpha", participant_id=a.id),
                ),
                participant_id=a.id,
            ),
            AssistantMessage(
                "b1",
                (TextPart("meanwhile"), ReasoningPart("beta reasoning")),
                (ToolCall("same", "read_beta", {"path": "beta private"}, participant_id=b.id),),
                author=agent_author("beta"),
                participant_id=b.id,
            ),
            ToolMessage("bt", "same", (TextPart("beta result"),), participant_id=b.id),
            ToolMessage("at2", "second", (TextPart("second result"),), participant_id=a.id),
            UserMessage(
                "u2", (TextPart("also this"),), author=local_human_author(), participant_id="u"
            ),
            ToolMessage("at1", "same", (TextPart("first result"),), participant_id=a.id),
            ToolMessage("duplicate", "same", (TextPart("duplicate result"),), participant_id=a.id),
            ToolMessage("orphan", "orphan", (TextPart("orphan result"),), participant_id=a.id),
            AssistantMessage(
                "incomplete",
                (TextPart("visible without a result"),),
                (ToolCall("missing-again", "unanswered_alpha"),),
                participant_id=a.id,
            ),
        )
    )
    alpha_view = view(log, a)
    messages = tuple(entry.message for entry in alpha_view)
    payload = chat_messages(messages)
    assert [entry.source_positions for entry in alpha_view] == [
        (0,),
        (1,),
        (6,),
        (4,),
        (2, 5),
        (9,),
    ]
    assert [message["role"] for message in payload] == [
        "user",
        "assistant",
        "tool",
        "tool",
        "user",
        "assistant",
    ]
    assert payload[1]["content"] == "checking"
    assert [call["id"] for call in payload[1]["tool_calls"]] == ["same", "second"]
    assert [(message["tool_call_id"], message["content"]) for message in payload[2:4]] == [
        ("same", "first result"),
        ("second", "second result"),
    ]
    assert payload[4]["content"].splitlines() == [
        '{"kind":"agent","id":"beta"} meanwhile',
        r'{"kind":"human","id":"local\u002dhuman"} also this',
    ]
    assert payload[5] == {"role": "assistant", "content": "visible without a result"}
    assert [message["name"] for message in messages_to_llamacpp(messages)[2:4]] == [
        "read_alpha",
        "list_alpha",
    ]
    beta_payload = chat_messages(tuple(entry.message for entry in view(log, b)))
    beta_calls = [item for item in beta_payload if "tool_calls" in item]
    assert [call["function"]["name"] for item in beta_calls for call in item["tool_calls"]] == [
        "read_beta"
    ]
    assert [item["content"] for item in beta_payload if item["role"] == "tool"] == ["beta result"]
    assert "beta private" not in json.dumps(payload)
    assert "reasoning" not in json.dumps(payload + beta_payload)
