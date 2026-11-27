import dataclasses

import pytest
from aodev_core.authors import agent_author, builtin_tool_author
from aodev_core.domain import (
    AssistantMessage,
    Completion,
    MemoryRecord,
    TextPart,
    ToolCall,
    ToolMessage,
    ToolResult,
)
from aodev_core.errors import BackendErrorKind
from aodev_core.events import (
    AgentEvent,
    MemoryRecalled,
    ModelDelta,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFailed,
    TurnFailureReason,
    TurnFinished,
    TurnStarted,
)

AUTHOR = agent_author("agent-1")

EVENTS = [
    TurnStarted(turn_id="turn-1", session_id="session-1", agent_id="agent-1"),
    MemoryRecalled(
        records=(
            MemoryRecord(
                id="memory-1",
                text="fact",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
        ),
        author=AUTHOR,
    ),
    ModelRequested(step=1, message_count=2, author=AUTHOR),
    ModelDelta(step=1, text="hel", author=AUTHOR),
    ModelResponded(
        step=1,
        completion=Completion(content=(TextPart("reply"),)),
        duration_ms=3,
        message=AssistantMessage(id="msg-1", content=(TextPart("reply"),), author=AUTHOR),
    ),
    ToolCalled(call=ToolCall(id="call-1", name="echo"), author=AUTHOR),
    ToolReturned(
        result=ToolResult(tool_call_id="call-1", content="done"),
        message=ToolMessage(
            id="tool-message",
            tool_call_id="call-1",
            content=(TextPart("done"),),
            author=builtin_tool_author("echo"),
        ),
    ),
    TurnFinished(message=AssistantMessage(id="msg-1", content=(TextPart("reply"),))),
    TurnFailed(reason=TurnFailureReason.BACKEND_ERROR, detail="boom"),
]


@pytest.mark.parametrize("event", EVENTS, ids=lambda event: type(event).__name__)
def test_every_event_type_is_constructible_and_immutable(event: object) -> None:
    assert isinstance(event, AgentEvent)
    field_name = dataclasses.fields(event)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(event, field_name, "changed")


def test_model_delta_is_in_the_event_union() -> None:
    assert isinstance(ModelDelta(step=2, text="world", author=AUTHOR), AgentEvent)


def test_model_delta_fields_are_order_independent() -> None:
    delta = ModelDelta(text="hello", step=3, author=AUTHOR)

    assert delta.step == 3
    assert delta.text == "hello"
    assert dataclasses.fields(delta)[0].name == "step"


def test_turn_failed_error_kind_defaults_to_none() -> None:
    event = TurnFailed(reason=TurnFailureReason.BACKEND_ERROR, detail="boom")

    assert event.error_kind is None


def test_turn_failed_keeps_a_backend_error_kind() -> None:
    event = TurnFailed(
        reason=TurnFailureReason.BACKEND_ERROR,
        detail="read timeout",
        error_kind=BackendErrorKind.TIMEOUT,
    )

    assert event.error_kind is BackendErrorKind.TIMEOUT


def test_failure_reasons_are_exact() -> None:
    assert {reason.value for reason in TurnFailureReason} == {
        "backend_error",
        "tool_error",
        "session_not_found",
        "max_steps_exceeded",
        "session_conflict",
        "storage_error",
        "event_limit_exceeded",
        "repetition_detected",
        "server_shutdown",
        "server_restarted",
    }
