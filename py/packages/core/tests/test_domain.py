import dataclasses

import pytest
from aodev_core.domain import (
    ROLES,
    AgentConfig,
    BackendConfig,
    BackendStatus,
    Completion,
    CompletionRequest,
    Done,
    MemoryRecord,
    Message,
    Session,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolResult,
    ToolSpec,
    Usage,
)

DOMAIN_OBJECTS = [
    ToolCall(id="call-1", name="echo"),
    Message(id="msg-1", role="user", content="hello"),
    ToolSpec(name="echo"),
    ToolResult(tool_call_id="call-1", content="done"),
    Usage(prompt_tokens=1, completion_tokens=2),
    Completion(content="reply"),
    CompletionRequest(messages=()),
    TextDelta(text="hello"),
    ToolCallChunk(call=ToolCall(id="call-1", name="echo")),
    Done(finish_reason="stop"),
    BackendStatus(ok=True),
    BackendConfig(id="stub", kind="stub"),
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


def test_agent_config_defaults_to_the_stub_backend() -> None:
    assert AgentConfig(id="agent-1", name="default").backend_id == "stub"


def test_completion_and_request_metadata_defaults() -> None:
    completion = Completion(content="reply")
    request = CompletionRequest(messages=())

    assert completion.finish_reason == "stop"
    assert completion.usage is None
    assert request.temperature is None
    assert request.max_tokens is None


def test_backend_config_params_default_to_an_empty_mapping() -> None:
    config = BackendConfig(id="stub", kind="stub")

    assert dict(config.params) == {}


def test_identifiers_are_opaque_strings() -> None:
    session = Session(id="not-a-uuid-and-not-a-path")
    assert session.id == "not-a-uuid-and-not-a-path"
