"""Tests for the conformance backend and permissive tool registry."""

from __future__ import annotations

import asyncio

import pytest
from aodev_core.domain import (
    CompletionRequest,
    Done,
    ReasoningDelta,
    TextDelta,
    TextPart,
    ToolCall,
    ToolMessage,
    Usage,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_server.conformance_backend import (
    TRANSCRIPT_FIXTURE_AFTER_REASONING,
    TRANSCRIPT_FIXTURE_CALL_ID,
    TRANSCRIPT_FIXTURE_FIRST_FRAGMENT,
    TRANSCRIPT_FIXTURE_FOLLOW_UP,
    TRANSCRIPT_FIXTURE_REASONING,
    TRANSCRIPT_FIXTURE_SECOND_FRAGMENT,
    ConformanceBackend,
    PermissiveToolRegistry,
)


async def _chunks(backend, text: str):
    return [
        c
        async for c in backend.stream(
            CompletionRequest(messages=(UserMessage(id="m-1", content=(TextPart(text),)),))
        )
    ]


def test_conformance_echo_is_at_least_two_deltas() -> None:
    backend = ConformanceBackend()
    chunks = asyncio.run(_chunks(backend, "hello world"))
    deltas = [c for c in chunks if type(c).__name__ == "TextDelta"]
    assert len(deltas) >= 2
    assert "".join(c.text for c in deltas) == "hello world"
    assert any(type(c).__name__ == "Done" for c in chunks)


def test_conformance_echo_deltas_bypass_repetition_detection() -> None:
    """The echo reply is computed up front, so it never reaches the detector."""
    chunks = asyncio.run(_chunks(ConformanceBackend(), "hello world"))
    deltas = [c for c in chunks if isinstance(c, TextDelta)]
    assert deltas
    assert all(delta.incremental is False for delta in deltas)

    thinking = asyncio.run(_chunks(ConformanceBackend(), "/think private"))
    reasoning = [c for c in thinking if isinstance(c, ReasoningDelta)]
    assert reasoning
    assert all(delta.incremental is False for delta in reasoning)


def test_conformance_thinking_precedes_reply() -> None:
    chunks = asyncio.run(_chunks(ConformanceBackend(), "/think private"))
    assert chunks[:2] == [ReasoningDelta(""), ReasoningDelta("private")]
    assert any(type(chunk).__name__ == "TextDelta" and chunk.text for chunk in chunks[2:])


def test_conformance_fail_raises_backend_error() -> None:
    backend = ConformanceBackend()
    with pytest.raises(BackendError) as exc:
        asyncio.run(_chunks(backend, "/fail"))
    assert exc.value.kind == BackendErrorKind.SERVER_ERROR


def test_conformance_slow_runs_until_cancelled() -> None:
    backend = ConformanceBackend()

    async def run_slow() -> None:
        async for _ in backend.stream(
            CompletionRequest(messages=(UserMessage(id="m-1", content=(TextPart("/slow"),)),))
        ):
            pass

    async def cancel_after() -> None:
        task = asyncio.create_task(run_slow())
        await asyncio.sleep(0.2)
        assert not task.done()  # running until cancelled
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_after())


def test_conformance_tool_yields_call_and_done() -> None:
    backend = ConformanceBackend()
    chunks = asyncio.run(_chunks(backend, "/tool echo hello there"))
    calls = [c for c in chunks if type(c).__name__ == "ToolCallChunk"]
    assert len(calls) == 1
    assert calls[0].call.name == "echo"
    assert calls[0].call.arguments == {"raw": "hello there"}
    assert any(type(c).__name__ == "Done" for c in chunks)


def test_permissive_tool_registry_labels_a_raw_argument() -> None:
    from aodev_core.protocols import LabeledTool

    tool = PermissiveToolRegistry().get("echo")
    assert isinstance(tool, LabeledTool)
    assert tool.call_label(ToolCall(id="c-1", name="echo", arguments={"raw": " hello "})) == "hello"
    assert tool.call_label(ToolCall(id="c-2", name="echo", arguments={})) is None


def test_permissive_tool_registry_resolves_any_name() -> None:
    registry = PermissiveToolRegistry()
    tool = registry.get("any-name")
    assert tool.spec.name == "any-name"
    result = asyncio.run(tool.invoke(ToolCall(id="c-1", name="any-name", arguments={"x": 1})))
    assert result.content == "[tool result]any-name={'x': 1}"


def test_permissive_tool_registry_cannot_write_to_the_workspace(tmp_path) -> None:
    """The conformance profile resolves names but never touches the filesystem."""

    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    registry = PermissiveToolRegistry()

    result = asyncio.run(
        registry.get("edit").invoke(
            ToolCall(
                id="c-1",
                name="edit",
                arguments={"path": "notes.txt", "old_text": "alpha", "new_text": "beta"},
            )
        )
    )

    assert target.read_text(encoding="utf-8") == "alpha\n"
    assert "beta" in result.content


def test_conformance_reports_deterministic_generation_metadata() -> None:
    """The conformance backend reports generation metadata like the stub family."""

    def terminal(text: str) -> Done:
        chunks = asyncio.run(_chunks(ConformanceBackend(), text))
        return next(chunk for chunk in reversed(chunks) if isinstance(chunk, Done))

    expected = ("stub-1", "stop", Usage(prompt_tokens=12, completion_tokens=24))
    for text in ("hello", "/tool echo hi"):
        first = terminal(text)
        assert (first.model, first.finish_reason, first.usage) == expected
        second = terminal(text)
        assert (second.model, second.finish_reason, second.usage) == expected


def test_conformance_transcript_fixture_orders_prose_reasoning_and_links_result() -> None:
    """The browser geometry fixture keeps prose runs around reasoning and a call."""
    chunks = asyncio.run(_chunks(ConformanceBackend(), "/transcript-fixture"))

    prose = [chunk for chunk in chunks if isinstance(chunk, TextDelta)]
    assert [chunk.text for chunk in prose] == [
        TRANSCRIPT_FIXTURE_FIRST_FRAGMENT,
        TRANSCRIPT_FIXTURE_SECOND_FRAGMENT,
        TRANSCRIPT_FIXTURE_AFTER_REASONING,
    ]
    reasoning = [chunk for chunk in chunks if isinstance(chunk, ReasoningDelta)]
    assert [chunk.text for chunk in reasoning] == [TRANSCRIPT_FIXTURE_REASONING]
    calls = [chunk for chunk in chunks if type(chunk).__name__ == "ToolCallChunk"]
    assert len(calls) == 1
    assert calls[0].call.id == TRANSCRIPT_FIXTURE_CALL_ID
    assert calls[0].call.name == "echo"
    # Reasoning sits between the first prose run and the prose that follows it.
    kinds = [type(chunk).__name__ for chunk in chunks]
    assert kinds.index("ReasoningDelta") == 2
    assert kinds.index("TextDelta", 3) == 3
    assert kinds.index("ToolCallChunk") == 4
    assert isinstance(chunks[-1], Done)

    # After the linked result the loop re-enters and receives the follow-up.
    async def resume_chunks():
        result = ToolMessage(
            id="m-2",
            content=(TextPart("[tool result]echo={'raw': 'transcript fixture'}"),),
            tool_call_id=TRANSCRIPT_FIXTURE_CALL_ID,
        )
        return [
            chunk
            async for chunk in ConformanceBackend().stream(CompletionRequest(messages=(result,)))
        ]

    resumed = asyncio.run(resume_chunks())
    assert isinstance(resumed[0], TextDelta)
    assert resumed[0].text == TRANSCRIPT_FIXTURE_FOLLOW_UP
    assert isinstance(resumed[-1], Done)


def test_conformance_ask_user_emits_deterministic_questions() -> None:
    from aodev_server.conformance_backend import ASK_USER_QUESTIONS

    chunks = asyncio.run(_chunks(ConformanceBackend(), "/ask-user"))
    calls = [c for c in chunks if type(c).__name__ == "ToolCallChunk"]
    assert len(calls) == 1
    call = calls[0].call
    assert call.name == "ask_user"
    questions = call.arguments["questions"]
    assert questions == ASK_USER_QUESTIONS
    # One single-choice and one multiple-choice question with stable display data.
    assert [question["mode"] for question in questions] == ["single", "multiple"]
    assert questions[0]["options"][0]["label"] == "Staging"
    assert questions[1]["options"][1]["label"] == "Integration tests"
    assert any(type(c).__name__ == "Done" for c in chunks)

    # After resolution the loop re-enters with the committed result as the
    # last message; the backend finishes the turn instead of asking again.
    async def resume_chunks():
        result = ToolMessage(
            id="m-2",
            content=(TextPart("staging"),),
            tool_call_id="conformance-ask-1",
        )
        return [
            chunk
            async for chunk in ConformanceBackend().stream(CompletionRequest(messages=(result,)))
        ]

    resumed = asyncio.run(resume_chunks())
    assert resumed and all(type(c).__name__ == "Done" for c in resumed)


def _review_chunks(monkeypatch, instruction: str, data: dict):
    import json

    import aodev_server.conformance_backend as conformance_backend

    monkeypatch.setattr(conformance_backend, "REVIEW_REVISION_HOLD_SECONDS", 0)
    backend = ConformanceBackend()
    request = CompletionRequest(
        messages=(
            UserMessage(id="i-1", content=(TextPart(instruction),)),
            UserMessage(id="m-1", content=(TextPart(json.dumps(data)),)),
        )
    )

    async def collect():
        return [chunk async for chunk in backend.stream(request)]

    return "".join(chunk.text for chunk in asyncio.run(collect()) if isinstance(chunk, TextDelta))


def test_conformance_review_publication_scripts_each_phase(monkeypatch) -> None:
    import json

    comments = json.loads(
        _review_chunks(
            monkeypatch,
            "You are Reviewer, a reviewer. Read the current draft and return comments.",
            {"draft": "Conformance Review publication.", "round": 1, "max_rounds": 1},
        )
    )
    assert [item["classification"] for item in comments] == ["blocking", "blocking"]
    assert all(set(item) == {"classification", "text"} for item in comments)
    draft = json.loads(
        _review_chunks(
            monkeypatch,
            "You are Holder, the draft holder. Read the draft and comments.",
            {
                "draft": "Conformance Review publication.",
                "new_comments": [{"id": "c-1"}, {"id": "c-2"}],
                "carried_blockers": [],
            },
        )
    )
    assert draft["draft"] == "Conformance Review revised."
    assert [reply["comment_id"] for reply in draft["replies"]] == ["c-1", "c-2"]
    decisions = json.loads(
        _review_chunks(
            monkeypatch,
            "You are Reviewer, the author of the listed blockers. Check the revision.",
            {"draft": "Conformance Review revised.", "blockers": [{"id": "c-2"}]},
        )
    )
    assert decisions == [{"comment_id": "c-2", "decision": "keep"}]


def test_conformance_review_reference_scripts_require_attachment(monkeypatch) -> None:
    import json

    instruction = "You are Reviewer, a reviewer. Read the current draft and return comments."
    ideas_draft = {"draft": "Conformance Review with Ideas reference.", "round": 1}
    with pytest.raises(BackendError):
        _review_chunks(monkeypatch, instruction, ideas_draft)
    assert (
        _review_chunks(
            monkeypatch,
            instruction,
            {**ideas_draft, "reference": {"options": [{"id": "o-1"}]}},
        )
        == "[]"
    )
    review_draft = {"draft": "Conformance Review with published reference.", "round": 1}
    with pytest.raises(BackendError):
        _review_chunks(monkeypatch, instruction, review_draft)
    assert (
        _review_chunks(
            monkeypatch,
            instruction,
            {
                **review_draft,
                "reference": {
                    "kind": "review",
                    "review": {"draft": "Conformance Review revised."},
                },
            },
        )
        == "[]"
    )
    assert (
        json.loads(
            _review_chunks(monkeypatch, instruction, {"draft": "Unknown draft.", "round": 1})
        )
        == []
    )
