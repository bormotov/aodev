from aodev_core.authors import agent_author, builtin_tool_author, local_human_author, runtime_author
from aodev_core.delegation import AssignmentStatus, DelegatedAssignment
from aodev_core.domain import (
    AssistantMessage,
    ReasoningPart,
    SessionParticipant,
    SystemMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from aodev_core.participant_context import LogSnapshot, view

A = SessionParticipant("member-a", "agent", agent_id="shared-agent")
B = SessionParticipant("member-b", "agent", agent_id="shared-agent")


def _contribution(participant: SessionParticipant) -> tuple[AssistantMessage, ToolMessage]:
    id_ = participant.id
    return (
        AssistantMessage(
            f"{id_}-call",
            (ReasoningPart(f"{id_} reasoning"), TextPart(f"{id_} checking")),
            tool_calls=(ToolCall(f"call-{id_}", "lookup", {"private": id_}, participant_id=id_),),
            author=agent_author("shared-agent"),
            participant_id=id_,
        ),
        ToolMessage(
            f"{id_}-result",
            f"call-{id_}",
            (TextPart(f"{id_} result"),),
            author=builtin_tool_author("lookup"),
            participant_id=id_,
        ),
    )


def test_two_participants_read_the_same_log_without_changing_it() -> None:
    def reply(participant: SessionParticipant) -> AssistantMessage:
        return AssistantMessage(
            f"{participant.id}-reply",
            (TextPart(f"{participant.id} done"),),
            author=agent_author("shared-agent"),
            participant_id=participant.id,
        )

    user = UserMessage(
        "u", (TextPart("start"),), author=local_human_author(), participant_id="user"
    )
    a_call, a_result = _contribution(A)
    b_call, b_result = _contribution(B)
    messages = (user, a_call, a_result, reply(A), b_call, b_result, reply(B))
    log = LogSnapshot(messages, historical_count=len(messages))
    first_view = view(log, A)

    for reader, other, positions in ((A, B, (1, 2, 3)), (B, A, (4, 5, 6))):
        projection = view(log, reader)
        own = [row for row in projection if row.message.role in {"assistant", "tool"}]
        incoming = "\n".join(row.message.text for row in projection if row.message.role == "user")
        assert [row.source_positions for row in own] == [(position,) for position in positions]
        assert [row.message.text for row in own] == [
            f"{reader.id} checking",
            f"{reader.id} result",
            f"{reader.id} done",
        ]
        assert own[0].message.tool_calls[0].participant_id is None
        assert own[0].message.tool_calls[0].arguments == {"private": reader.id}
        assert r'{"kind":"human","id":"local\u002dhuman"} start' in incoming
        assert r'{"kind":"agent","id":"shared\u002dagent"} ' + f"{other.id} checking" in incoming
        assert f"{other.id} done" in incoming
        assert "reasoning" not in repr(projection) and f"{other.id} result" not in repr(projection)

    assert view(log, A) == first_view
    assert log.messages == messages
    assert a_call.content[0] == ReasoningPart("member-a reasoning")
    assert b_call.tool_calls[0].participant_id == B.id
    assert b_result.author == builtin_tool_author("lookup")


def test_system_cross_session_and_foreign_private_only_records_do_not_count_as_speakers() -> None:
    user = UserMessage("u", (TextPart("hello"),), author=local_human_author())
    system = SystemMessage("s", (TextPart("instructions"),))
    assignment = DelegatedAssignment(
        "job",
        "parent-session",
        "child-session",
        "agent",
        1,
        AssignmentStatus.completed,
        result="outcome",
    )
    outcome = UserMessage(
        "delivery",
        (TextPart("outcome"),),
        author=runtime_author("delegation"),
        delegation=assignment,
    )
    launch = UserMessage("launch", (TextPart("assignment"),), author=agent_author("parent"))
    call, result = _contribution(B)
    private_call = AssistantMessage(
        call.id, (ReasoningPart("private"),), call.tool_calls, participant_id=B.id
    )
    projection = view(LogSnapshot((system, user, launch, private_call, result, outcome)), A)
    assert [
        (entry.message.role, entry.message.text, entry.source_positions) for entry in projection
    ] == [
        ("system", "instructions", (0,)),
        ("user", "hello", (1,)),
        ("user", "assignment", (2,)),
        ("user", "outcome", (5,)),
    ]


def test_memberships_disambiguate_incoming_agents_with_the_same_producer() -> None:
    c = SessionParticipant("member-c", "agent", agent_id="shared-agent")
    messages = tuple(
        AssistantMessage(
            participant.id,
            (TextPart(text),),
            author=agent_author("shared-agent"),
            participant_id=participant.id,
        )
        for participant, text in ((B, "first"), (c, "second"))
    )

    [incoming] = view(LogSnapshot(messages), A)
    assert incoming.source_positions == (0, 1)
    assert incoming.message.text.splitlines() == [
        r'{"kind":"agent","id":"shared\u002dagent","participant":"member\u002db"} first',
        r'{"kind":"agent","id":"shared\u002dagent","participant":"member\u002dc"} second',
    ]


def test_ambiguous_unassigned_result_cannot_enter_either_agents_view() -> None:
    messages = (
        AssistantMessage(
            "a", (TextPart("A text"),), (ToolCall("shared", "a"),), participant_id=A.id
        ),
        AssistantMessage(
            "b", (TextPart("B text"),), (ToolCall("shared", "b"),), participant_id=B.id
        ),
        ToolMessage("ambiguous", "shared", (TextPart("unknown owner"),)),
    )
    for participant in (A, B):
        projected = view(LogSnapshot(messages), participant)
        assert [entry.message.text for entry in projected] == ["A text", "B text"]
        assert all(not getattr(entry.message, "tool_calls", ()) for entry in projected)
