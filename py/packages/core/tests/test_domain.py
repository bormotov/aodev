import dataclasses

import pytest
from aodev_core.domain import (
    ROLES,
    AgentConfig,
    AssistantMessage,
    Author,
    BackendConfig,
    BackendStatus,
    Completion,
    CompletionRequest,
    Done,
    MemoryRecord,
    Session,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolResult,
    ToolSpec,
    Usage,
    UserMessage,
)

DOMAIN_OBJECTS = [
    ToolCall(id="call-1", name="echo"),
    Author(kind="human", id="local-human"),
    UserMessage(id="msg-1", content=(TextPart("hello"),)),
    ToolSpec(name="echo"),
    ToolResult(tool_call_id="call-1", content="done"),
    Usage(prompt_tokens=1, completion_tokens=2),
    Completion(content=(TextPart("reply"),)),
    CompletionRequest(messages=()),
    TextDelta(text="hello"),
    ToolCallChunk(call=ToolCall(id="call-1", name="echo")),
    Done(finish_reason="stop"),
    BackendStatus(ok=True),
    BackendConfig(id="stub", kind="stub"),
    AgentConfig(id="agent-1", name="default"),
    Session(id="session-1"),
    MemoryRecord(
        id="memory-1",
        text="a fact",
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    ),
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
    messages = (
        SystemMessage("msg", (TextPart("text"),)),
        UserMessage("msg", (TextPart("text"),)),
        AssistantMessage("msg", (TextPart("text"),)),
        ToolMessage("msg", "call", (TextPart("text"),)),
    )
    assert tuple(message.role for message in messages) == ROLES
    assert all(message.text == "text" for message in messages)


def test_agent_config_defaults_to_100_steps() -> None:
    assert AgentConfig(id="agent-1", name="default").max_steps == 100


def test_agent_config_defaults_to_the_stub_backend() -> None:
    assert AgentConfig(id="agent-1", name="default").backend_id == "stub"


def test_completion_and_request_metadata_defaults() -> None:
    completion = Completion(content=(TextPart("reply"),))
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


def test_session_role_ids_default_to_empty_and_stay_ordered() -> None:
    assert Session(id="session-1").role_ids == ()
    roles = Session(id="session-1", role_ids=("role-b", "role-a"))
    assert roles.role_ids == ("role-b", "role-a")
    with pytest.raises(ValueError, match="distinct"):
        Session(id="session-1", role_ids=("role-a", "role-a"))


def test_author_requires_a_kind_and_an_id() -> None:
    with pytest.raises(ValueError, match="kind"):
        Author(kind="", id="local-human")
    with pytest.raises(ValueError, match="id"):
        Author(kind="human", id="")


def test_messages_accept_only_an_author_identity() -> None:
    with pytest.raises(ValueError, match="author"):
        UserMessage(id="msg-1", content=(TextPart("hello"),), author="local-human")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="author"):
        AssistantMessage(id="msg-2", content=(TextPart("hello"),), author=object())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="author"):
        ToolMessage(
            id="msg-3",
            tool_call_id="call-1",
            content=(TextPart("hello"),),
            author="local-human",  # type: ignore[arg-type]
        )


def test_messages_accept_no_author_as_well_as_one() -> None:
    """Producers start supplying authors; a missing one stays valid for now."""

    assert UserMessage(id="msg-1", content=(TextPart("hello"),)).author is None
    authored = Author(kind="agent", id="agent-1")
    assert (
        AssistantMessage(id="msg-2", content=(TextPart("hello"),), author=authored).author
        == authored
    )
