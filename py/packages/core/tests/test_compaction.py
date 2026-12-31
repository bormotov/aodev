"""Deterministic context reduction and prompt projection."""

import pytest
from aodev_core.authors import agent_author, builtin_tool_author, local_human_author
from aodev_core.compaction import build_summary, plan_compaction, uncovered_ranges
from aodev_core.domain import (
    AssistantMessage,
    ReasoningPart,
    SaveCoverage,
    SessionCompaction,
    SessionParticipant,
    Skill,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from aodev_core.participant_context import LoadedSkills, LogSnapshot, compaction_prompt, view


def exchange(index: int, text: str | None = None) -> tuple[UserMessage, AssistantMessage]:
    return (
        UserMessage(f"u{index}", (TextPart(text or f"question {index} " + "q" * 256),)),
        AssistantMessage(f"a{index}", (TextPart(f"answer {index} " + "a" * 256),)),
    )


@pytest.mark.parametrize("positions", [(1,), (4,), (1, 4)])
def test_compaction_retains_one_current_body_on_either_side_of_boundary(positions):
    participant = SessionParticipant("member", "agent", agent_id="agent")
    skill = Skill("skill", "planning", "", "Private current instructions. " * 250)
    messages = []
    for index in range(1, 5):
        messages.extend(exchange(index))
        if index in positions:
            call = ToolCall(
                f"load-{index}",
                "load_skill",
                {"skill_id": skill.id},
                participant_id=participant.id,
            )
            messages.extend(
                (
                    AssistantMessage(
                        f"calls-{index}", (), tool_calls=(call,), participant_id=participant.id
                    ),
                    ToolMessage(
                        f"result-{index}",
                        call.id,
                        (TextPart("Original body"),),
                        author=builtin_tool_author("load_skill"),
                        participant_id=participant.id,
                        loaded_skill_id=skill.id,
                    ),
                )
            )
    plan = plan_compaction(messages, None, participant=participant, skills=(skill,))
    assert plan is not None
    assert plan.boundary_message_id == "a2"
    assert plan.removed_positions == tuple(range(len(plan.removed_messages)))
    assert (
        "Original body" not in plan.summary and "Private current instructions" not in plan.summary
    )
    snapshot = LogSnapshot(
        tuple(messages),
        SessionCompaction(plan.summary, plan.boundary_message_id, "2026-12-05"),
        historical_count=len(messages),
    )
    loaded = LoadedSkills.from_history(snapshot.messages, participant, (skill,))
    projected = view(snapshot, participant, loaded_skills=loaded)
    assert sum(item.message.text.count(skill.body) for item in projected) == 1
    assert [
        item.message.tool_call_id for item in projected if isinstance(item.message, ToolMessage)
    ] == [f"load-{position}" for position in positions if position > 2]
    assert (
        plan_compaction(
            messages,
            SessionCompaction("unresolved", "missing", "2026-12-05"),
            participant=participant,
            skills=(skill,),
        )
        is None
    )


def test_a_large_legacy_skill_result_cannot_make_a_short_context_reducible():
    participant = SessionParticipant("member", "agent", agent_id="agent")
    skill = Skill("skill", "planning", "", "Current private instructions.")
    call = ToolCall("load", "load_skill", {"skill_id": skill.id}, participant_id=participant.id)
    messages = (
        UserMessage("u1", (TextPart("x"),)),
        AssistantMessage("calls", (), tool_calls=(call,), participant_id=participant.id),
        ToolMessage(
            "result",
            call.id,
            (TextPart("Previous version. " * 1000),),
            author=builtin_tool_author("load_skill"),
            participant_id=participant.id,
            loaded_skill_id=skill.id,
        ),
        *exchange(2, "x"),
        *exchange(3, "x"),
    )
    assert plan_compaction(messages, None, participant=participant, skills=(skill,)) is None


def test_plan_keeps_recent_exchanges_and_complete_tool_linkage():
    tool = ToolCall("call-1", "echo", {"text": "potato"})
    messages = [
        *exchange(1),
        UserMessage("u-tool", (TextPart("tool question"),)),
        AssistantMessage("a-tool", (TextPart("thinking"),), tool_calls=(tool,)),
        ToolMessage("t-tool", tool.id, (TextPart("tool result"),)),
        AssistantMessage("a-tool-final", (TextPart("tool answer"),)),
        *exchange(2),
        *exchange(3),
        *exchange(4),
    ]

    plan = plan_compaction(messages, None)

    assert plan is not None
    assert plan.boundary_message_id == "a2"
    assert [message.id for message in plan.retained_messages] == ["u3", "a3", "u4", "a4"]
    assert "question 1" in plan.summary and "tool answer" in plan.summary
    assert "tool result" not in plan.summary
    projected = view(
        LogSnapshot(
            tuple(messages), SessionCompaction(plan.summary, plan.boundary_message_id, "2026-12-05")
        ),
        None,
    )
    assert [entry.message.id for entry in projected[1:]] == ["u3", "a3", "u4", "a4"]
    assert len(projected[0].message.text.encode("utf-8")) < sum(
        len(message.text.encode("utf-8")) for message in messages
    )


def test_summary_is_bounded_chronological_and_attributed():
    messages = [
        UserMessage(f"u{i}", (TextPart(f"{i:02d} user " + "x" * 300),)) for i in range(20)
    ] + [
        AssistantMessage(f"a{i}", (TextPart(f"{i:02d} assistant " + "y" * 300),)) for i in range(20)
    ]

    summary = build_summary(None, messages, budget_bytes=512)

    assert summary is not None
    assert len(summary.encode("utf-8")) <= 512
    lines = summary.splitlines()
    assert all(line.startswith(("user: ", "assistant: ")) for line in lines)
    order = [int(line.split(" ", 2)[1]) for line in lines]
    assert order == sorted(order)


def test_successive_compaction_folds_previous_summary():
    messages = [*exchange(1), *exchange(2), *exchange(3), *exchange(4)]
    first = plan_compaction(messages, None)
    assert first is not None
    committed = SessionCompaction(first.summary, first.boundary_message_id, "2026-12-05")

    later = [*messages, *exchange(5), *exchange(6)]
    second = plan_compaction(later, committed)

    assert second is not None
    assert second.previous_summary == first.summary
    assert second.summary.startswith(first.summary)
    assert [message.id for message in second.removed_messages] == ["u3", "a3", "u4", "a4"]


def test_no_plan_without_reducible_exchanges_or_reduction():
    assert plan_compaction([*exchange(1), *exchange(2)], None) is None
    messages = [*exchange(1), *exchange(2), *exchange(3)]
    first = plan_compaction(messages, None)
    assert first is not None
    committed = SessionCompaction(first.summary, first.boundary_message_id, "2026-12-05")
    assert plan_compaction(messages, committed) is None


def test_foreign_private_activity_cannot_make_a_prefix_reducible():
    participant = SessionParticipant("reader", "agent", agent_id="reader-agent")

    def history(question: str, private: str) -> list:
        return [
            UserMessage(
                "u1", (TextPart(question),), author=local_human_author(), participant_id="human"
            ),
            AssistantMessage(
                "foreign",
                (TextPart("Beta visible"), ReasoningPart("REASONING-" + private)),
                tool_calls=(ToolCall("c", "lookup", {"private": "ARGUMENT-" + private}),),
                author=agent_author("beta"),
                participant_id="foreign-member",
            ),
            ToolMessage(
                "result", "c", (TextPart("RESULT-" + private),), participant_id="foreign-member"
            ),
            *exchange(2),
            *exchange(3),
        ]

    assert plan_compaction(history("short", ""), None, participant=participant) is None
    assert plan_compaction(history("short", "x" * 6000), None, participant=participant) is None
    plan = plan_compaction(
        history("old topic", "x" * 6000) + list(exchange(4)), None, participant=participant
    )
    assert plan is not None
    assert '{"kind":"agent","id":"beta"} Beta visible' in plan.summary
    assert not any(marker in plan.summary for marker in ("REASONING-", "ARGUMENT-", "RESULT-"))


def test_compaction_uses_the_participant_view_for_the_current_shared_input():
    participant = SessionParticipant("reader", "agent", agent_id="reader-agent")
    messages = [*exchange(1), *exchange(2), *exchange(3)]
    messages.extend(
        [
            UserMessage("shared-question", (TextPart("current question"),), turn_id="turn-a"),
            AssistantMessage(
                "own-answer",
                (TextPart("own current answer"),),
                participant_id=participant.id,
                turn_id="turn-a",
            ),
            AssistantMessage(
                "sibling-answer",
                (TextPart("hidden sibling answer"),),
                participant_id="sibling",
                turn_id="turn-b",
            ),
        ]
    )
    plan = plan_compaction(
        messages,
        None,
        participant=participant,
        turn_inputs=(("turn-a", "shared-question"), ("turn-b", "shared-question")),
    )
    assert plan is not None
    assert "hidden sibling answer" not in plan.summary
    projected = view(
        LogSnapshot(
            tuple(messages),
            SessionCompaction(plan.summary, plan.boundary_message_id, "2026-12-05"),
            turn_inputs=(("turn-a", "shared-question"), ("turn-b", "shared-question")),
        ),
        participant,
    )
    assert all(item.message.id != "sibling-answer" for item in projected)


def test_single_agent_compaction_keeps_the_original_placeholder_size_threshold():
    user = UserMessage("u1", (TextPart("old"),))
    call = ToolCall("c", "system_list")
    assistant = AssistantMessage("a1", (TextPart("checking"),), tool_calls=(call,))
    summary = "user: old\nassistant: checking"
    old_overhead = 32
    equal_size = (
        len(compaction_prompt(summary).text.encode("utf-8"))
        + old_overhead
        - len(user.text.encode("utf-8"))
        - len(assistant.text.encode("utf-8"))
        - 3 * old_overhead
    )
    assert equal_size > 0

    def history(size: int) -> list:
        return [
            user,
            assistant,
            ToolMessage(
                "result", "c", (TextPart("x" * size),), author=builtin_tool_author(call.name)
            ),
            *exchange(2),
            *exchange(3),
        ]

    assert plan_compaction(history(equal_size), None) is None
    plan = plan_compaction(history(equal_size + 1), None)
    assert plan is not None
    assert plan.summary == summary
    assert plan.boundary_message_id == "result"


def test_missing_committed_boundary_falls_back_for_replay_and_prevents_a_new_plan():
    messages = (*exchange(1), *exchange(2), *exchange(3))
    missing = SessionCompaction("Earlier summary", "missing", "2026-12-05")

    assert plan_compaction(messages, missing) is None
    assert view(LogSnapshot(messages, missing), None) == view(LogSnapshot(messages), None)


def test_boundary_uses_raw_positions_and_does_not_split_an_interleaved_batch():
    participant = SessionParticipant("reader", "agent", agent_id="reader-agent")
    call = ToolCall("crossing", "echo", participant_id=participant.id)
    messages = (
        *exchange(1),
        AssistantMessage(
            "private-call",
            (ReasoningPart("private"),),
            (ToolCall("hidden", "inspect"),),
            participant_id="other",
        ),
        ToolMessage(
            "private-boundary", "hidden", (TextPart("private result"),), participant_id="other"
        ),
        UserMessage("u2", (TextPart("run tool"),)),
        AssistantMessage("a2", (), (call,), participant_id=participant.id),
        UserMessage("u3", (TextPart("arrived during tool"),)),
        ToolMessage("result", call.id, (TextPart("tool finished"),), participant_id=participant.id),
        AssistantMessage("a3", (TextPart("answer"),), participant_id=participant.id),
        *exchange(4),
    )

    plan = plan_compaction(messages, None, participant=participant)
    assert plan is not None
    assert plan.boundary_message_id == "private-boundary"
    assert plan.removed_positions == (0, 1, 2, 3)
    assert plan.removed_messages == messages[:4]
    assert plan.retained_messages == messages[4:]
    assert "private" not in plan.summary
    compacted = SessionCompaction(plan.summary, plan.boundary_message_id, "2026-12-05")
    projected = view(LogSnapshot(messages, compacted), participant)
    assert [entry.message.id for entry in projected] == [
        "compaction-summary",
        "u2",
        "a2",
        "result",
        "u3",
        "a3",
        "u4",
        "a4",
    ]
    assert [entry.source_positions for entry in projected[1:]] == [
        (4,),
        (5,),
        (7,),
        (6,),
        (8,),
        (9,),
        (10,),
    ]


def test_plan_redacts_the_summary_but_keeps_the_transcript():
    secret = "sk-proj-" + "A" * 40
    messages = [
        UserMessage("u1", (TextPart(f"my key {secret}"),)),
        AssistantMessage("a1", (TextPart("noted"),)),
        *exchange(2),
        *exchange(3),
        *exchange(4),
        *exchange(5),
    ]

    plan = plan_compaction(messages, None)

    assert plan is not None
    assert plan.redacted
    assert secret not in plan.summary
    assert secret in messages[0].text


def test_uncovered_ranges_subtract_existing_receipts():
    coverage = (
        SaveCoverage("session", 1, 2, operation_id="lifecycle"),
        SaveCoverage("session", 4, 5, operation_id="compaction"),
    )
    assert uncovered_ranges(range(7), coverage) == ((0, 0), (3, 3), (6, 6))
    assert uncovered_ranges(range(4), coverage) == ((0, 0), (3, 3))
    assert uncovered_ranges(range(1, 3), coverage) == ()
