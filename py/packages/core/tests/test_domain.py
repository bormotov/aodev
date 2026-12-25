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
    ParticipantState,
    Session,
    SessionParticipant,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolResult,
    ToolSpec,
    TurnExecution,
    Usage,
    UserMessage,
)
from aodev_core.errors import ParticipantReferenceError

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


def test_turn_links_are_optional_and_independent_of_authorship() -> None:
    author = Author("tool", "executor")
    messages = (
        UserMessage("input", (), turn_id="turn-a"),
        AssistantMessage("reply", (), turn_id="turn-a"),
        ToolMessage("result", "call", (), author=author, participant_id="agent", turn_id="turn-a"),
    )
    for message in messages:
        assert message.turn_id == "turn-a"
        assert dataclasses.replace(message, turn_id=None).turn_id is None
        with pytest.raises(ValueError, match="turn id"):
            dataclasses.replace(message, turn_id="")
    assert messages[-1].author == author
    assert messages[-1].participant_id == "agent"


def test_execution_actor_uses_local_membership_without_altering_session_settings() -> None:
    session = Session(
        "chat",
        title="Working session",
        project_id="project",
        participants=(
            SessionParticipant("person", "user"),
            SessionParticipant("actor", "agent", "configured-agent", ("session-role",)),
        ),
    )
    execution = TurnExecution("actor", role_ids=("agent-role", "session-role"))
    execution.validate_membership(session)
    with pytest.raises(ParticipantReferenceError):
        TurnExecution("configured-agent").validate_membership(session)
    with pytest.raises(ValueError, match="agent participant"):
        TurnExecution("person").validate_membership(session)
    assert execution.model is None
    assert execution.role_values is None
    assert session.title == "Working session"
    assert session.project_id == "project"
    assert session.selected_role_ids == ("session-role",)


def test_participant_state_preserves_unknown_measurements() -> None:
    assert ParticipantState().usage == Usage()
    assert ParticipantState().context_size_bytes is None
    measured = ParticipantState(usage=Usage(prompt_tokens=0), context_size_bytes=0)
    assert measured.usage.prompt_tokens == measured.context_size_bytes == 0
    assert measured.usage.completion_tokens is None
    with pytest.raises(ValueError, match="context size"):
        ParticipantState(context_size_bytes=-1)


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


def test_session_participant_kinds_and_agent_linkage() -> None:
    user = SessionParticipant(id="p-1", kind="user")
    agent = SessionParticipant(id="p-2", kind="agent", agent_id="agent-1", role_ids=("r-1",))
    assert (user.agent_id, user.role_ids) == (None, ())
    assert (agent.agent_id, agent.role_ids) == ("agent-1", ("r-1",))
    for invalid in (
        lambda: SessionParticipant(id="", kind="user"),
        lambda: SessionParticipant(id="p", kind="tool"),  # type: ignore[arg-type]
        lambda: SessionParticipant(id="p", kind="agent"),
        lambda: SessionParticipant(id="p", kind="user", agent_id="agent-1"),
        lambda: SessionParticipant(id="p", kind="user", role_ids=("r-1",)),
        lambda: SessionParticipant(id="p", kind="agent", agent_id="a", role_ids=("r", "r")),
    ):
        with pytest.raises(ValueError):
            invalid()


def test_session_derives_legacy_role_accessor_from_agent_membership() -> None:
    user = SessionParticipant(id="p-1", kind="user")
    agent = SessionParticipant(
        id="p-2", kind="agent", agent_id="agent-1", role_ids=("role-b", "role-a")
    )
    session = Session(id="session-1", agent_id="agent-1", participants=(user, agent))
    assert session.role_ids == ("role-b", "role-a")
    assert session.selected_role_ids == ("role-b", "role-a")
    assert session.agent_participant == agent
    assert session.user_participant == user
    assert Session(id="legacy", role_ids=("role-c",)).selected_role_ids == ("role-c",)

    with pytest.raises(ValueError, match="one user and one to four"):
        Session(id="session-1", participants=(user,))
    with pytest.raises(ValueError, match="distinct"):
        Session(
            id="session-1",
            participants=(
                user,
                SessionParticipant(id=user.id, kind="agent", agent_id="agent-1"),
            ),
        )
    with pytest.raises(ValueError, match="references the session agent"):
        Session(id="session-1", agent_id="other", participants=(user, agent))
    with pytest.raises(ValueError, match="belong to the agent participant"):
        Session(id="session-1", role_ids=("role-c",), participants=(user, agent))


def test_group_memberships_normalize_names_and_keep_independent_roles() -> None:
    user = SessionParticipant(id="user", kind="user")
    first = SessionParticipant(
        id="member-a",
        kind="agent",
        agent_id="same-agent",
        role_ids=("role-a",),
        display_name="  Researcher  ",
    )
    second = SessionParticipant(
        id="member-b",
        kind="agent",
        agent_id="same-agent",
        role_ids=("role-b",),
        display_name="Critic",
    )
    session = Session(
        id="group",
        agent_id="same-agent",
        participants=(user, first, second),
    )
    assert first.display_name == "Researcher"
    assert session.agent_participants == (first, second)
    assert session.agent_participant == first
    assert session.selected_role_ids == ("role-a",)
    assert session.role_ids_for_participant("member-a") == ("role-a",)
    assert session.role_ids_for_participant("member-b") == ("role-b",)
    assert first.id != second.id


def test_group_membership_bounds_and_names_are_validated() -> None:
    user = SessionParticipant(id="user", kind="user")
    agents = tuple(
        SessionParticipant(
            id=f"member-{index}",
            kind="agent",
            agent_id="shared-agent",
            display_name=f"Agent {index}",
        )
        for index in range(1, 5)
    )
    assert len(Session(id="four", participants=(user, *agents)).agent_participants) == 4
    with pytest.raises(ValueError, match="one to four"):
        Session(
            id="five",
            participants=(
                user,
                *agents,
                SessionParticipant(
                    id="member-5", kind="agent", agent_id="shared-agent", display_name="Agent 5"
                ),
            ),
        )
    with pytest.raises(ValueError, match="display names must be distinct"):
        Session(
            id="same-name",
            participants=(
                user,
                SessionParticipant(
                    id="a", kind="agent", agent_id="shared-agent", display_name=" Writer "
                ),
                SessionParticipant(
                    id="b", kind="agent", agent_id="shared-agent", display_name="writer"
                ),
            ),
        )
    with pytest.raises(ValueError, match="display name"):
        SessionParticipant(id="bad", kind="agent", agent_id="agent", display_name=" ")


def test_messages_carry_optional_participant_references() -> None:
    for message in (
        UserMessage(id="m-1", content=(TextPart("hi"),), participant_id="p-1"),
        AssistantMessage(id="m-2", content=(TextPart("hi"),), participant_id="p-2"),
        ToolMessage(id="m-3", content=(TextPart("hi"),), tool_call_id="c-1", participant_id="p-2"),
    ):
        assert message.participant_id in {"p-1", "p-2"}
    call = ToolCall(id="c-1", name="echo", participant_id="p-2")
    assert call.participant_id == "p-2"
    with pytest.raises(ValueError, match="participant"):
        UserMessage(id="m-1", content=(TextPart("hi"),), participant_id="")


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
