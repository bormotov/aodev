import dataclasses

import pytest
from aodev_core.domain import (
    AssistantMessage,
    Completion,
    MemoryRecord,
    TextPart,
    ToolCall,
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

EVENTS = [
    TurnStarted(turn_id="turn-1", session_id="session-1", agent_id="agent-1"),
    MemoryRecalled(records=(MemoryRecord(id="memory-1", text="fact"),)),
    ModelRequested(step=1, message_count=2),
    ModelDelta(step=1, text="hel"),
    ModelResponded(step=1, completion=Completion(content=(TextPart("reply"),)), duration_ms=3),
    ToolCalled(call=ToolCall(id="call-1", name="echo")),
    ToolReturned(result=ToolResult(tool_call_id="call-1", content="done")),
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
    assert isinstance(ModelDelta(step=2, text="world"), AgentEvent)


def test_model_delta_fields_are_order_independent() -> None:
    delta = ModelDelta(text="hello", step=3)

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
        "server_shutdown",
        "server_restarted",
    }
