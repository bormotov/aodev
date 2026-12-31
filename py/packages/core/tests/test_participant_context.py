from dataclasses import replace

import pytest
from aodev_core.authors import agent_author, builtin_tool_author, local_human_author, runtime_author
from aodev_core.delegation import AssignmentStatus, DelegatedAssignment
from aodev_core.domain import (
    AssistantMessage,
    ReasoningPart,
    SessionParticipant,
    Skill,
    SystemMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from aodev_core.participant_context import LoadedSkills, LogSnapshot, projection_bytes, view

A = SessionParticipant("member-a", "agent", agent_id="shared-agent")
B = SessionParticipant("member-b", "agent", agent_id="shared-agent")


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("stable-id", True),
        ("old-name", False),
        ("changed-body", False),
        ("same-name-replacement", False),
        ("unknown-owner", False),
        ("spoofed-author", False),
        ("incomplete", False),
        ("wrong-turn", False),
        ("projected-peer", False),
    ],
)
def test_legacy_load_requires_an_attributed_matching_exchange(case, expected) -> None:
    skill = Skill("stable", "planner", "", "Complete planning instructions.")
    call = ToolCall(
        "load", "load_skill", {"skill_id": skill.id}, label=skill.name, participant_id=A.id
    )
    original = ToolMessage(
        "result",
        call.id,
        (TextPart(skill.body),),
        author=builtin_tool_author("load_skill"),
        participant_id=A.id,
        turn_id="turn",
    )
    result = original
    if case == "old-name":
        call = replace(call, arguments={"skill_id": skill.name})
    elif case == "changed-body":
        skill = replace(skill, body="Updated instructions.")
    elif case == "same-name-replacement":
        skill = replace(skill, id="replacement")
    elif case == "unknown-owner":
        result = replace(result, participant_id=None)
    elif case == "spoofed-author":
        result = replace(result, author=runtime_author("pretend"))
    elif case == "wrong-turn":
        result = replace(result, turn_id="other")
    elif case == "projected-peer":
        result = replace(result, skill_load_owner_verified=False, loaded_skill_id=skill.id)
    assistant = AssistantMessage(
        "agent", (), tool_calls=(call,), participant_id=A.id, turn_id="turn"
    )
    messages = (assistant,) if case == "incomplete" else (assistant, result)
    loaded = LoadedSkills.from_history(messages, A, (skill,))
    assert bool(loaded.historical) is expected
    assert LoadedSkills.from_history(messages, B, (skill,)).historical == {}
    assert LoadedSkills.from_history((), A, (skill,)).historical == {}
    assert original.loaded_skill_id is None


def test_skill_projection_weights_current_body_and_marker_once() -> None:
    skill = Skill("id", "planner", "", "Current guide.")
    call = ToolCall("load", "load_skill", {"skill_id": skill.id}, participant_id=A.id)
    assistant = AssistantMessage("agent", (), tool_calls=(call,), participant_id=A.id)
    result = ToolMessage(
        "result",
        call.id,
        (TextPart("Old body " * 1000),),
        author=builtin_tool_author("load_skill"),
        participant_id=A.id,
        loaded_skill_id=skill.id,
    )
    peer_call = replace(call, participant_id=B.id)
    messages = (
        assistant,
        result,
        replace(assistant, id="peer", participant_id=B.id, tool_calls=(peer_call,)),
        replace(result, id="peer-result", participant_id=B.id, content=(TextPart("Private."),)),
    )
    loaded = LoadedSkills.from_history(messages, A, (skill,))
    projection = view(
        LogSnapshot(messages, historical_count=len(messages)), A, loaded_skills=loaded
    )
    assert [item.message.id for item in projection] == ["retained-skill-context", "agent", "result"]
    assert skill.body in projection[0].message.text
    assert projection[-1].message.loaded_skill_id is None
    assert "already present" in projection[-1].message.text
    assert projection[-1].original_text_bytes is None
    assert projection_bytes(projection) < len(result.text)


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


def test_sibling_turns_for_current_input_are_hidden_before_author_labeling() -> None:
    question = UserMessage(
        "question", (TextPart("Compare these"),), participant_id="user", turn_id="turn-a"
    )
    a_call = AssistantMessage(
        "a-call",
        (TextPart("A's private answer"),),
        (ToolCall("a-tool", "lookup", {}, participant_id=A.id),),
        participant_id=A.id,
        turn_id="turn-a",
    )
    a_result = ToolMessage(
        "a-result", "a-tool", (TextPart("A's tool result"),), participant_id=A.id, turn_id="turn-a"
    )
    b_reply = AssistantMessage(
        "b-reply", (TextPart("B's own continuation"),), participant_id=B.id, turn_id="turn-b"
    )
    log = LogSnapshot(
        (question, a_call, a_result, b_reply),
        turn_inputs=(("turn-a", question.id), ("turn-b", question.id)),
    )

    projected = view(log, B)

    assert [item.message.text for item in projected] == ["Compare these", "B's own continuation"]
    assert all("A's" not in item.message.text for item in projected)


def test_previous_group_answers_become_visible_after_a_new_question() -> None:
    first_question = UserMessage(
        "question-one", (TextPart("First question"),), participant_id="user", turn_id="turn-a"
    )
    first_answer = AssistantMessage(
        "answer-a", (TextPart("A answered"),), participant_id=A.id, turn_id="turn-a"
    )
    second_answer = AssistantMessage(
        "answer-b", (TextPart("B answered"),), participant_id=B.id, turn_id="turn-b"
    )
    second_question = UserMessage(
        "question-two", (TextPart("Second question"),), participant_id="user", turn_id="turn-c"
    )
    log = LogSnapshot(
        (first_question, first_answer, second_answer, second_question),
        turn_inputs=(
            ("turn-a", first_question.id),
            ("turn-b", first_question.id),
            ("turn-c", second_question.id),
        ),
    )

    projected = view(log, A)
    incoming = [item.message.text for item in projected if item.message.role == "user"]
    all_text = [item.message.text for item in projected]

    assert any("A answered" in text for text in all_text)
    assert any("B answered" in text for text in incoming)
    assert incoming[-1].endswith("Second question")


def test_group_audiences_are_projected_after_peer_filtering() -> None:
    writer = SessionParticipant("writer", "agent", "agent-w", display_name="Writer")
    reviewer = SessionParticipant("reviewer", "agent", "agent-r", display_name="Reviewer")
    question = UserMessage(
        "question-1",
        (TextPart("Compare these"),),
        participant_id="user",
        addressed_participant_ids=(writer.id, reviewer.id),
        mentions_applied=True,
        turn_id="turn-1",
    )
    messages = (
        question,
        AssistantMessage(
            "writer-answer",
            (TextPart("Writer answer"),),
            participant_id=writer.id,
            turn_id="turn-1",
        ),
        AssistantMessage(
            "reviewer-answer",
            (TextPart("Reviewer answer"),),
            participant_id=reviewer.id,
            turn_id="turn-2",
        ),
        UserMessage(
            "question-2",
            (TextPart("Review this"),),
            participant_id="user",
            addressed_participant_ids=(writer.id,),
            mentions_applied=False,
            turn_id="turn-3",
        ),
    )
    projected = view(
        LogSnapshot(
            messages,
            turn_inputs=(("turn-1", question.id), ("turn-2", question.id)),
            group_participants=(writer, reviewer),
            mentions_enabled=True,
        ),
        reviewer,
    )
    text = "\n".join(item.message.text for item in projected)
    assert "[To Writer, Reviewer]" in text
    assert "[Reviewer to user]" in text
    assert "[To Writer]" in text
    assert "Writer answer" in text
    assert "Reviewer answer" in text
    isolated = view(
        LogSnapshot(
            messages[:3],
            turn_inputs=(("turn-1", question.id), ("turn-2", question.id)),
            group_participants=(writer, reviewer),
            mentions_enabled=True,
        ),
        reviewer,
    )
    assert all("Writer answer" not in item.message.text for item in isolated)


def test_old_eligible_group_input_with_unknown_audience_is_marked_unknown() -> None:
    writer = SessionParticipant("writer", "agent", "agent-w", display_name="Writer")
    reviewer = SessionParticipant("reviewer", "agent", "agent-r", display_name="Reviewer")
    [projected] = view(
        LogSnapshot(
            (UserMessage("old", (TextPart("Old question"),), participant_id="user"),),
            group_participants=(writer, reviewer),
            mentions_enabled=True,
        ),
        reviewer,
    )
    assert projected.message.text.startswith("[To unknown]")
