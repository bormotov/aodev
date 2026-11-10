import dataclasses

import pytest
from aodev_core.domain import Completion, MemoryRecord, Message, ToolCall, ToolResult
from aodev_core.events import (
    AgentEvent,
    MemoryRecalled,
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
    ModelResponded(step=1, completion=Completion(content="reply"), duration_ms=3),
    ToolCalled(call=ToolCall(id="call-1", name="echo")),
    ToolReturned(result=ToolResult(tool_call_id="call-1", content="done")),
    TurnFinished(message=Message(id="msg-1", role="assistant", content="reply")),
    TurnFailed(reason=TurnFailureReason.BACKEND_ERROR, detail="boom"),
]


@pytest.mark.parametrize("event", EVENTS, ids=lambda event: type(event).__name__)
def test_every_event_type_is_constructible_and_immutable(event: object) -> None:
    assert isinstance(event, AgentEvent)
    field_name = dataclasses.fields(event)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(event, field_name, "changed")


def test_failure_reasons_are_exact() -> None:
    assert {reason.value for reason in TurnFailureReason} == {
        "backend_error",
        "tool_error",
        "session_not_found",
        "max_steps_exceeded",
    }
