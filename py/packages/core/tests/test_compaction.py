"""Deterministic context reduction and prompt projection."""

from aodev_core.compaction import (
    build_summary,
    plan_compaction,
    project_session_messages,
    uncovered_ranges,
)
from aodev_core.domain import (
    AssistantMessage,
    SaveCoverage,
    SessionCompaction,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)


def exchange(index: int, text: str | None = None) -> tuple[UserMessage, AssistantMessage]:
    return (
        UserMessage(f"u{index}", (TextPart(text or f"question {index} " + "q" * 256),)),
        AssistantMessage(f"a{index}", (TextPart(f"answer {index} " + "a" * 256),)),
    )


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
    projected = project_session_messages(
        messages, SessionCompaction(plan.summary, plan.boundary_message_id, "2026-12-05")
    )
    assert [message.id for message in projected[1:]] == ["u3", "a3", "u4", "a4"]
    assert len(projected[0].text.encode("utf-8")) < sum(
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
