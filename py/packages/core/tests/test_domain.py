import dataclasses

import pytest
from aodev_core.domain import (
    ROLES,
    AgentConfig,
    Completion,
    CompletionRequest,
    MemoryRecord,
    Message,
    Session,
    ToolCall,
    ToolResult,
    ToolSpec,
)

DOMAIN_OBJECTS = [
    ToolCall(id="call-1", name="echo"),
    Message(id="msg-1", role="user", content="hello"),
    ToolSpec(name="echo"),
    ToolResult(tool_call_id="call-1", content="done"),
    Completion(content="reply"),
    CompletionRequest(messages=()),
    AgentConfig(id="agent-1", name="default"),
    Session(id="session-1"),
    MemoryRecord(id="memory-1", text="a fact"),
]


@pytest.mark.parametrize("obj", DOMAIN_OBJECTS, ids=lambda obj: type(obj).__name__)
def test_domain_objects_are_frozen_and_slotted(obj: object) -> None:
    field_name = dataclasses.fields(obj)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(obj, field_name, "changed")
    assert "__slots__" in type(obj).__dict__
    assert not hasattr(obj, "__dict__")


def test_messages_support_four_roles() -> None:
    assert ROLES == ("system", "user", "assistant", "tool")
    for role in ROLES:
        message = Message(id="msg", role=role, content="text")
        assert message.role == role
        assert message.content == "text"


def test_agent_config_defaults_to_eight_steps() -> None:
    assert AgentConfig(id="agent-1", name="default").max_steps == 8


def test_identifiers_are_opaque_strings() -> None:
    session = Session(id="not-a-uuid-and-not-a-path")
    assert session.id == "not-a-uuid-and-not-a-path"
