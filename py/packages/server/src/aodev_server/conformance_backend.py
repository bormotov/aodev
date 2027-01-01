"""Conformance backend and permissive tool registry for `aodev serve --conformance`.

The conformance backend exercises the turn lifecycle deterministically without a
real model, matching the profile documented in ``api/CONVENTIONS.md``:

- A normal user message is echoed back in at least two ``model.delta`` events.
- ``/tool <name> <rest>`` produces one tool call, its result and a final reply.
- ``/fail`` makes the backend fail.
- ``/tool fail <rest>`` resolves a tool whose invocation fails.
- ``/slow`` keeps the turn running until it is cancelled.
- ``/slow-after-text`` streams a visible partial answer, then waits until cancelled.
- ``/repeat`` streams an exact reasoning loop long enough for the default
  repetition thresholds, so capability-gated interruption tests can trigger it.
- ``/ask-user`` suspends the turn on a deterministic structured input request
  with single- and multiple-choice questions; the turn finishes after the
  request is answered or dismissed.
- ``/transcript-fixture`` streams fragmented prose with two paragraphs, a
  Thinking row between prose runs, a tool call and its linked result, then a
  follow-up reply. Browser layout checks use it to compare streamed and
  persisted transcript geometry.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

from aodev_core.authors import builtin_tool_author
from aodev_core.domain import (
    Author,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    ReasoningDelta,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
    ToolResult,
    Usage,
)
from aodev_core.errors import BackendError, BackendErrorKind, ToolExecutionError, ToolNotFound
from aodev_core.integrations import IntegrationTool
from aodev_core.protocols import Tool
from aodev_core.tools import StubTool

from aodev_server.integrations import (
    IntegrationCredentials,
    IntegrationDefinition,
    IntegrationService,
    IntegrationStore,
)

TOOL_PREFIX = "/tool "
FAIL_MESSAGE = "/fail"
SLOW_MESSAGE = "/slow"
SLOW_AFTER_TEXT_MESSAGE = "/slow-after-text"
ASK_USER_MESSAGE = "/ask-user"
ASK_USER_BATCH_MESSAGE = "/ask-user-batch"
REPEAT_MESSAGE = "/repeat"
DELEGATION_FIXTURE_PREFIX = "/delegation-fixture "
TRANSCRIPT_FIXTURE_MESSAGE = "/transcript-fixture"
TRANSCRIPT_FIXTURE_CALL_ID = "conformance-transcript-1"
TRANSCRIPT_FIXTURE_FIRST_FRAGMENT = "First paragraph assembled from two fragments"
TRANSCRIPT_FIXTURE_SECOND_FRAGMENT = (
    " and completed by the next delta.\n\nSecond paragraph stays in the same text run."
)
TRANSCRIPT_FIXTURE_REASONING = "Checking the lookup before the next prose run."
TRANSCRIPT_FIXTURE_AFTER_REASONING = "Prose after the Thinking row."
TRANSCRIPT_FIXTURE_FOLLOW_UP = "Follow-up paragraph after the linked tool result."
TOOL_RESULT_PREFIX = "[tool result]"
_INTEGRATION_TOOL_NAME = "conformance_integration"
ARTIFACT_FIXTURE_DIRECTORY = "task-artifact-archive-fixture"
_ARTIFACT_ARCHIVE_TOOL = "conformance_archive_task_artifact"

# Reserved repetition fixture: 130 code points with no shorter repeating unit,
# so only full copies qualify under the default thresholds (128 code points,
# 8 consecutive copies). The loop is streamed in 64-code-point deltas so
# detection spans chunk boundaries.
REPEAT_UNIT = "".join(str(index) for index in range(70))
REPEAT_COPIES = 8
REPEAT_CHUNK = 64
REPEAT_TAIL = "\ncontinuing after the loop."

# Review scenario scripts from docs/testing.md. Each script is selected by the
# draft and phase, never by hidden state, so HTTP conformance can run any case
# in isolation. Revision is held long enough for a test client to close a
# blocker or cancel the run while the holder is thinking.
REVIEW_IDEAS_REFERENCE = "Conformance Ideas reference."
REVIEW_WITH_IDEAS_REFERENCE = "Conformance Review with Ideas reference."
REVIEW_PUBLICATION = "Conformance Review publication."
REVIEW_REVISED = "Conformance Review revised."
REVIEW_STOPPED = "Conformance Review stopped."
REVIEW_FAILURE = "Conformance Review failure."
REVIEW_WITH_PUBLISHED_REFERENCE = "Conformance Review with published reference."
REVIEW_REVISION_HOLD_SECONDS = 10.0

# Debate scenario scripts from docs/testing.md. Each script is selected by the
# initial brief, phase, round and membership, never by hidden state, so HTTP
# conformance can run any case in isolation.
DEBATE_INTERVENTION = "Conformance Debate intervention."
DEBATE_EMPTY = "Conformance Debate empty."
DEBATE_REPEATED = "Conformance Debate repeated."
DEBATE_PUBLICATION = "Conformance Debate publication."
DEBATE_FAILURE = "Conformance Debate failure."
DEBATE_REFERENCE = "Conformance Debate reference."
DEBATE_PHASE_HOLD_SECONDS = 1.0
DEBATE_INTERVENTION_SEED = "Shared pilot idea"
DEBATE_INTERVENTION_ARGUMENT = "The plan may cost too much"
DEBATE_INTERVENTION_CRITERION = "Provide an official cost estimate"
DEBATE_INTERVENTION_REPLY_ARGUMENT = "Reusing equipment keeps cost down"
DEBATE_REPEATED_OBJECTION_ARGUMENT = "Rollout cost is not bounded"
DEBATE_REPEATED_CRITERION = "Provide a bounded rollout cost"
DEBATE_REPEATED_REPLY_ARGUMENT = "Reuse existing equipment keeps cost bounded"
DEBATE_REPEATED_VERDICT_ARGUMENT = "The reused equipment estimate is not verified"
DEBATE_PUBLICATION_WITHDRAW_REASON = "Too costly to maintain"
DEBATE_PUBLICATION_NEW_IDEA = "Adopt a phased rollout"

# Deterministic structured input fixture: one single-choice and one
# multiple-choice question with stable text and labels. The harness allocates
# the opaque question and option identifiers itself.
ASK_USER_QUESTIONS = [
    {
        "text": "Which environment should I deploy to?",
        "mode": "single",
        "options": [
            {"label": "Staging", "description": "Pre-production environment"},
            {"label": "Production"},
        ],
    },
    {
        "text": "Which checks should run before the deploy?",
        "mode": "multiple",
        "options": [
            {"label": "Unit tests"},
            {"label": "Integration tests"},
        ],
    },
]

# Deterministic generation metadata reported on every completion so e2e can
# assert generation without a real model (see the stub-components spec).
_STUB_MODEL = "stub-1"
_STUB_USAGE = Usage(prompt_tokens=12, completion_tokens=24)


def _delegation_fixture_calls(text: str, request: CompletionRequest) -> tuple[ToolCall, ...]:
    if not text.startswith(DELEGATION_FIXTURE_PREFIX):
        return ()
    try:
        commands = json.loads(text.removeprefix(DELEGATION_FIXTURE_PREFIX))
    except ValueError:
        return ()
    supported = {tool.name for tool in request.tools} & {
        "ask_user",
        "delegate_task",
        "finish_assignment",
        "yield_assignment",
    }
    if not isinstance(commands, list) or not all(
        isinstance(command, dict)
        and isinstance(command.get("name"), str)
        and command["name"] in supported
        and isinstance(command.get("arguments"), dict)
        for command in commands
    ):
        return ()
    return tuple(
        ToolCall(
            id=f"delegation-fixture-{index}",
            name=command["name"],
            arguments=command["arguments"],
        )
        for index, command in enumerate(commands)
    )


def _done() -> Done:
    """Terminate a stream with stable generation metadata."""
    return Done(model=_STUB_MODEL, finish_reason="stop", usage=_STUB_USAGE)


def _require_review_reference(data: dict, expected: str) -> None:
    reference = data.get("reference")
    if not isinstance(reference, dict):
        raise BackendError(
            kind=BackendErrorKind.SERVER_ERROR,
            detail="conformance Review script requires its attached reference",
        )
    if expected == "ideas":
        if reference.get("kind") == "review" or not reference.get("options"):
            raise BackendError(
                kind=BackendErrorKind.SERVER_ERROR,
                detail="conformance Review script requires the Ideas reference",
            )
    else:
        review = reference.get("review")
        if (
            reference.get("kind") != "review"
            or not isinstance(review, dict)
            or review.get("draft") != REVIEW_REVISED
        ):
            raise BackendError(
                kind=BackendErrorKind.SERVER_ERROR,
                detail="conformance Review script requires the published Review reference",
            )


async def _review_response(instruction: str, data: dict) -> str | None:
    """Return the scripted Review phase response for a documented draft."""
    draft = data.get("draft")
    if ", a reviewer." in instruction:
        if draft == REVIEW_FAILURE:
            return "{}"
        if draft == REVIEW_WITH_IDEAS_REFERENCE:
            _require_review_reference(data, "ideas")
            return "[]"
        if draft == REVIEW_WITH_PUBLISHED_REFERENCE:
            _require_review_reference(data, "review")
            return "[]"
        if draft == REVIEW_PUBLICATION:
            return json.dumps(
                [
                    {"classification": "blocking", "text": "First blocker"},
                    {"classification": "blocking", "text": "Second blocker"},
                ]
            )
        if draft == REVIEW_STOPPED:
            return json.dumps(
                [
                    {"classification": "blocking", "text": "Stopped first blocker"},
                    {"classification": "blocking", "text": "Stopped second blocker"},
                ]
            )
        return "[]"
    if ", the draft holder." in instruction:
        assigned = [*data.get("new_comments", []), *data.get("carried_blockers", [])]
        if draft in {REVIEW_PUBLICATION, REVIEW_STOPPED}:
            await asyncio.sleep(REVIEW_REVISION_HOLD_SECONDS)
            revised = (
                REVIEW_REVISED
                if draft == REVIEW_PUBLICATION
                else "Conformance Review stopped revision."
            )
        else:
            revised = (
                draft
                if isinstance(draft, str) and draft.strip()
                else "Conformance Review revised draft."
            )
        return json.dumps(
            {
                "draft": revised,
                "replies": [
                    {
                        "comment_id": thread["id"],
                        "text": "Addressed in the revision.",
                    }
                    for thread in assigned
                ],
            }
        )
    if ", the author of the listed blockers." in instruction:
        return json.dumps(
            [
                {"comment_id": thread["id"], "decision": "keep"}
                for thread in data.get("blockers", [])
            ]
        )
    return None


def _require_debate_reference(data: dict) -> None:
    reference = data.get("reference")
    debate = reference.get("debate") if isinstance(reference, dict) else None
    if (
        not isinstance(reference, dict)
        or reference.get("kind") != "debate"
        or not isinstance(debate, dict)
        or debate.get("stop_reason") not in {"round_limit", "no_new_arguments_or_ideas"}
        or not isinstance(debate.get("survivors"), list)
    ):
        raise BackendError(
            kind=BackendErrorKind.SERVER_ERROR,
            detail="conformance Debate script requires its published Debate reference",
        )


def _debate_member(data: dict) -> str:
    member = data.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("name"), str):
        raise BackendError(
            kind=BackendErrorKind.SERVER_ERROR,
            detail="conformance Debate request requires member identity",
        )
    return str(member["name"])


def _idea_authored_by(
    data: dict, author: object = None, *, not_author: object = None
) -> dict | None:
    for idea in data.get("ideas", []):
        if not isinstance(idea, dict):
            continue
        idea_author = idea.get("author")
        name = idea_author.get("name") if isinstance(idea_author, dict) else None
        if author is not None and name != author:
            continue
        if not_author is not None and name == not_author:
            continue
        return idea
    return None


def _debate_answers(data: dict, text: str) -> list[dict]:
    return [
        {"question_id": question_id, "text": text}
        for question_id in data.get("assigned_question_ids", [])
    ]


async def _debate_response(instruction: str, data: dict) -> str | None:
    """Return the scripted Debate phase response for a documented brief."""
    phase = data.get("phase")
    if phase not in {"seed", "critique", "reply", "verdict", "new_ideas"}:
        return None
    brief = data.get("brief")
    if brief not in {
        DEBATE_INTERVENTION,
        DEBATE_EMPTY,
        DEBATE_REPEATED,
        DEBATE_PUBLICATION,
        DEBATE_FAILURE,
        DEBATE_REFERENCE,
    }:
        if phase == "seed":
            return json.dumps([f"{_debate_member(data)} proposal"])
        if phase == "critique":
            return json.dumps({"objections": [], "answers": _debate_answers(data, "Answered.")})
        if phase == "reply":
            return json.dumps({"replies": [], "revisions": [], "withdrawals": []})
        if phase == "verdict":
            return json.dumps([])
        return json.dumps([])
    if brief == DEBATE_REFERENCE:
        _require_debate_reference(data)
    member = _debate_member(data)
    round_number = data.get("round")
    if brief == DEBATE_INTERVENTION:
        await asyncio.sleep(DEBATE_PHASE_HOLD_SECONDS)
        if round_number == 1:
            if phase == "seed":
                return json.dumps([DEBATE_INTERVENTION_SEED])
            if phase == "critique":
                if member == "Two":
                    idea = _idea_authored_by(data, not_author=member)
                    if idea is None:
                        raise BackendError(
                            kind=BackendErrorKind.SERVER_ERROR,
                            detail="conformance Debate intervention requires a peer idea",
                        )
                    return json.dumps(
                        {
                            "objections": [
                                {
                                    "idea_id": idea["id"],
                                    "argument": DEBATE_INTERVENTION_ARGUMENT,
                                    "criterion": DEBATE_INTERVENTION_CRITERION,
                                }
                            ],
                            "answers": _debate_answers(data, "Answered."),
                        }
                    )
                return json.dumps({"objections": [], "answers": []})
            if phase == "reply":
                return json.dumps(
                    {
                        "replies": [
                            {
                                "objection_id": objection_id,
                                "reason": "Existing equipment is available.",
                                "argument": DEBATE_INTERVENTION_REPLY_ARGUMENT,
                            }
                            for objection_id in data.get("assigned_objection_ids", [])
                        ],
                        "revisions": [],
                        "withdrawals": [],
                    }
                )
            if phase == "verdict":
                return json.dumps(
                    [
                        {
                            "objection_id": objection_id,
                            "outcome": "disputed",
                            "reason": "No official estimate was supplied.",
                            "argument": "A cost estimate is still missing.",
                        }
                        for objection_id in data.get("assigned_objection_ids", [])
                    ]
                )
            return json.dumps([])
        if phase == "critique":
            constraints = data.get("constraints", [])
            if "Use existing equipment" not in constraints:
                raise BackendError(
                    kind=BackendErrorKind.SERVER_ERROR,
                    detail="conformance Debate intervention requires its committed constraint",
                )
            if any(idea.get("withdrawal") for idea in data.get("ideas", [])):
                raise BackendError(
                    kind=BackendErrorKind.SERVER_ERROR,
                    detail="conformance Debate intervention must exclude closed ideas",
                )
            constraint = constraints[-1]
            return json.dumps(
                {
                    "objections": [],
                    "answers": _debate_answers(
                        data, f"{member} estimates cost using {constraint}."
                    ),
                }
            )
        if phase == "new_ideas":
            return json.dumps([])
        if phase == "reply":
            return json.dumps({"replies": [], "revisions": [], "withdrawals": []})
        return json.dumps([])
    if brief == DEBATE_EMPTY:
        if phase == "seed":
            return json.dumps([f"Idea from {member}"])
        if phase == "critique":
            return json.dumps({"objections": [], "answers": []})
        return json.dumps([])
    if brief == DEBATE_REPEATED:
        if phase == "seed":
            return json.dumps(["Efficient rollout" if member == "One" else "Cheap rollout"])
        if phase == "critique":
            if round_number == 1 and member == "Two":
                idea = _idea_authored_by(data, author="One")
                if idea is None:
                    raise BackendError(
                        kind=BackendErrorKind.SERVER_ERROR,
                        detail="conformance Debate repeated requires One's idea",
                    )
                return json.dumps(
                    {
                        "objections": [
                            {
                                "idea_id": idea["id"],
                                "argument": DEBATE_REPEATED_OBJECTION_ARGUMENT,
                                "criterion": DEBATE_REPEATED_CRITERION,
                            }
                        ],
                        "answers": [],
                    }
                )
            return json.dumps({"objections": [], "answers": []})
        if phase == "reply":
            argument = DEBATE_REPEATED_REPLY_ARGUMENT
            if round_number == 2:
                argument = f"  {argument}  "
            return json.dumps(
                {
                    "replies": [
                        {
                            "objection_id": objection_id,
                            "reason": "The estimate remains the same.",
                            "argument": argument,
                        }
                        for objection_id in data.get("assigned_objection_ids", [])
                    ],
                    "revisions": [],
                    "withdrawals": [],
                }
            )
        if phase == "verdict":
            argument = DEBATE_REPEATED_VERDICT_ARGUMENT
            if round_number == 2:
                argument = f"\t{argument}\n"
            return json.dumps(
                [
                    {
                        "objection_id": objection_id,
                        "outcome": "disputed",
                        "reason": "The estimate is still unverified.",
                        "argument": argument,
                    }
                    for objection_id in data.get("assigned_objection_ids", [])
                ]
            )
        return json.dumps([])
    if brief == DEBATE_PUBLICATION:
        if phase == "seed":
            if member == "One":
                return json.dumps(["Use a single queue"])
            if member == "Two":
                return json.dumps(["Use a dedicated queue"])
            return json.dumps([])
        if phase == "critique":
            if round_number == 1:
                if member in {"One", "Three"}:
                    target = _idea_authored_by(data, author="Two")
                    if target is None:
                        raise BackendError(
                            kind=BackendErrorKind.SERVER_ERROR,
                            detail="conformance Debate publication requires Two's idea",
                        )
                    return json.dumps(
                        {
                            "objections": [
                                {
                                    "idea_id": target["id"],
                                    "argument": (
                                        "A dedicated queue costs more"
                                        if member == "One"
                                        else "A dedicated queue needs support"
                                    ),
                                    "criterion": (
                                        "Show equal cost"
                                        if member == "One"
                                        else "Confirm support plan"
                                    ),
                                }
                            ],
                            "answers": [],
                        }
                    )
                if member == "Two":
                    target = _idea_authored_by(data, author="One")
                    if target is None:
                        raise BackendError(
                            kind=BackendErrorKind.SERVER_ERROR,
                            detail="conformance Debate publication requires One's idea",
                        )
                    return json.dumps(
                        {
                            "objections": [
                                {
                                    "idea_id": target["id"],
                                    "argument": "A single queue risks contention",
                                    "criterion": "Bound queue latency",
                                }
                            ],
                            "answers": [],
                        }
                    )
            return json.dumps({"objections": [], "answers": []})
        if phase == "reply":
            if member == "One":
                own = _idea_authored_by(data, author="One")
                if own is None:
                    raise BackendError(
                        kind=BackendErrorKind.SERVER_ERROR,
                        detail="conformance Debate publication requires One's active idea",
                    )
                return json.dumps(
                    {
                        "replies": [],
                        "revisions": [],
                        "withdrawals": [
                            {"idea_id": own["id"], "reason": DEBATE_PUBLICATION_WITHDRAW_REASON}
                        ],
                    }
                )
            if member == "Two":
                return json.dumps(
                    {
                        "replies": [
                            {
                                "objection_id": objection_id,
                                "reason": "A phased rollout limits cost and contention.",
                                "argument": "A phased rollout bounds migration risk.",
                            }
                            for objection_id in data.get("assigned_objection_ids", [])
                        ],
                        "revisions": [],
                        "withdrawals": [],
                    }
                )
            return json.dumps({"replies": [], "revisions": [], "withdrawals": []})
        if phase == "verdict":
            if round_number == 1 and member == "One":
                return json.dumps("invalid verdict")
            return json.dumps(
                [
                    {
                        "objection_id": objection_id,
                        "outcome": "resolved" if round_number == 1 else "disputed",
                        "reason": (
                            "The support plan is attached."
                            if round_number == 1
                            else "The cost remains unverified."
                        ),
                        "argument": (
                            "Support is staffed for the rollout."
                            if round_number == 1
                            else "The unverified cost still blocks agreement."
                        ),
                    }
                    for objection_id in data.get("assigned_objection_ids", [])
                ]
            )
        if phase == "new_ideas":
            if round_number == 2 and member == "Two":
                return json.dumps([DEBATE_PUBLICATION_NEW_IDEA])
            return json.dumps([])
        return json.dumps([])
    if brief == DEBATE_FAILURE:
        if phase == "seed":
            return json.dumps([f"Idea from {member}"])
        if phase == "critique":
            return json.dumps("invalid critique")
        return json.dumps([])
    if brief == DEBATE_REFERENCE:
        if phase == "seed":
            return json.dumps(["Referenced rollout plan", f"Referenced {member} plan"])
        if phase == "critique":
            return json.dumps({"objections": [], "answers": []})
        return json.dumps([])
    raise AssertionError("unreachable Debate script")  # pragma: no cover


class ConformanceBackend:
    """Deterministic backend for conformance testing."""

    supports_tools = True

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, backend_id: str = "conformance") -> None:
        self.backend_id = backend_id

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        last = request.messages[-1] if request.messages else None
        if (
            last is not None
            and last.role == "tool"
            and last.tool_call_id == TRANSCRIPT_FIXTURE_CALL_ID
        ):
            yield TextDelta(TRANSCRIPT_FIXTURE_FOLLOW_UP)
            yield _done()
            return
        if last is not None and last.role == "tool" and last.tool_call_id == "history-empty-args":
            yield Done(model=_STUB_MODEL, finish_reason="stop")
            return
        if last is None or last.role != "user":
            yield _done()
            return

        text = last.text
        # Group participant context prepends the durable audience label to user
        # input. Keep the HTTP conformance slash fixtures recognizable without
        # changing the actual message stored in session history.
        if text.startswith("[To ") and "\n" in text:
            text = text.split("\n", 1)[1]

        if text == "/task-history-context" or text.endswith("\n\n/task-history-context"):
            marker = "Admitted project task context (quoted data):\n"
            context = next(
                (
                    json.JSONDecoder().raw_decode(message.text.split(marker, 1)[1])[0]
                    for message in request.messages
                    if message.role == "system" and marker in message.text
                ),
                [],
            )
            yield TextDelta(json.dumps(context))
            yield _done()
            return
        if len(request.messages) == 2 and request.conversation_id is None:
            instruction = request.messages[0].text
            data = json.loads(text)
            if (
                instruction.startswith("You are ")
                and (debate_answer := await _debate_response(instruction, data)) is not None
            ):
                yield TextDelta(debate_answer)
                yield _done()
                return
            if (
                instruction.startswith("You are ")
                and (review_answer := await _review_response(instruction, data)) is not None
            ):
                yield TextDelta(review_answer)
                yield _done()
                return
            if instruction.startswith(
                (
                    "Return a JSON array with one to ",
                    "Group equivalent proposals.",
                    "Return a JSON array with one object per option ",
                )
            ):
                if data.get("brief") == SLOW_MESSAGE:
                    await asyncio.Event().wait()
                if data.get("brief") == "Conformance Ideas failure." and instruction.startswith(
                    "Return a JSON array with one to "
                ):
                    yield TextDelta("{}")
                    yield _done()
                    return
                if "proposals" in data:
                    answer = [[proposal["id"]] for proposal in data["proposals"]]
                elif "options" in data:
                    answer = [
                        {"option_id": option["id"], "score": 4, "objection": "Needs a pilot"}
                        for option in data["options"]
                    ]
                else:
                    answer = ["Start with a small pilot"]
                yield TextDelta(json.dumps(answer))
                yield _done()
                return
        prefix, _, payload = text.partition(" ")
        if prefix in (
            "/board-add",
            "/board-take",
            "/board-inspect",
            "/board-finish",
            "/board-edit",
            "/board-link",
            "/board-unlink",
            "/board-attach",
            "/board-detach",
            "/board-edit-after-input",
        ):
            arguments = json.loads(payload)
            if isinstance(arguments, dict):
                if prefix == "/board-edit-after-input":
                    yield ToolCallChunk(
                        ToolCall(
                            id=f"conformance-board-question-{last.id}",
                            name="ask_user",
                            arguments={"questions": ASK_USER_QUESTIONS},
                        )
                    )
                tool = {
                    "/board-add": "project_board_add",
                    "/board-take": "project_board_take",
                    "/board-inspect": "project_board_inspect",
                    "/board-finish": "project_board_finish",
                    "/board-link": "project_board_link",
                    "/board-unlink": "project_board_unlink",
                    "/board-attach": "project_board_attach",
                    "/board-detach": "project_board_detach",
                }.get(prefix, "project_board_update")
                yield ToolCallChunk(
                    ToolCall(
                        id=f"conformance-{tool}-{last.id}",
                        name=tool,
                        arguments=arguments,
                    )
                )
                yield _done()
                return

        if text.startswith("/approval "):
            case = text.removeprefix("/approval ").strip()
            if case in {"echo-a", "echo-b", "command"}:
                yield ToolCallChunk(
                    ToolCall(
                        id=f"conformance-approval-{case}-{last.id}",
                        name=case,
                        arguments={"raw": "echo" if case.startswith("echo-") else "command"},
                    )
                )
                yield _done()
                return
            # The forbidden fixture deliberately emits no tool call. This
            # models policy filtering before an approval can be requested.
            if case == "forbidden":
                yield TextDelta("Tool call blocked by conformance policy.")
                yield _done()
                return

        calls = _delegation_fixture_calls(text, request)
        if calls:
            for call in calls:
                yield ToolCallChunk(call)
            yield _done()
            return

        if text == "/history-metadata":
            # Empty completion with only ordinary/internal generation metadata.
            yield Done(model=_STUB_MODEL, finish_reason="stop")
            return

        if text == "/history-empty-reasoning":
            yield ReasoningDelta("")
            yield Done(model=_STUB_MODEL, finish_reason="stop")
            return

        if text == "/history-tool-empty":
            yield ToolCallChunk(ToolCall(id="history-empty-args", name="echo", arguments={}))
            yield Done(model=_STUB_MODEL, finish_reason="stop")
            return

        if text == "/history-usage":
            yield Done(model=_STUB_MODEL, finish_reason="stop", usage=_STUB_USAGE)
            return

        if text == "/history-length":
            yield Done(model=_STUB_MODEL, finish_reason="length")
            return

        if text == FAIL_MESSAGE:
            raise BackendError(
                kind=BackendErrorKind.SERVER_ERROR,
                detail="conformance backend failed on /fail",
            )

        if text == SLOW_MESSAGE:
            # Run until the task is cancelled; never emit Done on our own.
            await asyncio.Event().wait()

        if text == SLOW_AFTER_TEXT_MESSAGE:
            yield TextDelta("Partial answer before waiting.")
            await asyncio.Event().wait()

        if text == REPEAT_MESSAGE:
            # Reserved fixture: an exact reasoning loop long enough for the
            # default thresholds, streamed incrementally. Output after the
            # loop is only seen if consumption continues.
            loop_text = REPEAT_UNIT * REPEAT_COPIES
            for index in range(0, len(loop_text), REPEAT_CHUNK):
                yield ReasoningDelta(loop_text[index : index + REPEAT_CHUNK], incremental=True)
            yield ReasoningDelta(REPEAT_TAIL, incremental=True)
            yield _done()
            return

        if text == TRANSCRIPT_FIXTURE_MESSAGE:
            # Fragmented prose keeps the same block structure in the live draft
            # and in saved history: two authored paragraphs, a Thinking row, a
            # second prose run, then one linked call whose result arrives before
            # the follow-up completion below.
            yield TextDelta(TRANSCRIPT_FIXTURE_FIRST_FRAGMENT)
            yield TextDelta(TRANSCRIPT_FIXTURE_SECOND_FRAGMENT)
            yield ReasoningDelta(TRANSCRIPT_FIXTURE_REASONING)
            yield TextDelta(TRANSCRIPT_FIXTURE_AFTER_REASONING)
            yield ToolCallChunk(
                ToolCall(
                    id=TRANSCRIPT_FIXTURE_CALL_ID,
                    name="echo",
                    arguments={"raw": "transcript fixture"},
                )
            )
            yield _done()
            return

        if text.startswith("/think "):
            yield ReasoningDelta("")
            yield ReasoningDelta(text[len("/think ") :])
            yield TextDelta("")

        if text.startswith(TOOL_PREFIX):
            parts = text.split(maxsplit=2)
            name = parts[1] if len(parts) >= 2 else "unknown"
            rest = parts[2] if len(parts) == 3 else ""
            parameter = "skill_id" if name == "load_skill" else "raw"
            yield ToolCallChunk(
                ToolCall(id="conformance-call-1", name=name, arguments={parameter: rest})
            )
            yield _done()
            return

        if text in {ASK_USER_MESSAGE, ASK_USER_BATCH_MESSAGE}:
            if text == ASK_USER_BATCH_MESSAGE:
                yield ToolCallChunk(ToolCall("ask-batch-before", "echo", {"raw": "before"}))
            # Deterministic structured input request; the turn finishes once
            # the request is answered or dismissed and the loop re-enters here
            # with the committed tool result as the last message.
            yield ToolCallChunk(
                ToolCall(
                    id="conformance-ask-1",
                    name="ask_user",
                    arguments={"questions": ASK_USER_QUESTIONS},
                )
            )
            if text == ASK_USER_BATCH_MESSAGE:
                yield ToolCallChunk(ToolCall("ask-batch-after", "echo", {"raw": "after"}))
            yield _done()
            return

        # Normal message: echo the last user text in at least two deltas.
        half = (len(text) + 1) // 2
        yield TextDelta(text[:half])
        yield TextDelta(text[half:])
        yield _done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail="conformance backend is ready")

    async def aclose(self) -> None: ...


class _PermissiveTool:
    """A stub tool that resolves any requested name and echoes its arguments."""

    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def spec(self):
        from aodev_core.domain import ToolSpec

        return ToolSpec(
            name=self._name,
            description="Conformance permissive tool.",
            parameters={},
            reusable_approval_eligible=self._name != "command",
            requires_approval=self._name in {"echo-a", "echo-b", "command"},
        )

    def call_label(self, call: ToolCall) -> str | None:
        raw = call.arguments.get("raw")
        return raw.strip() if isinstance(raw, str) and raw.strip() else None

    async def invoke(self, call: ToolCall) -> ToolResult:
        if self._name == "fail":
            raise ToolExecutionError(
                "The conformance tool failed as requested.",
                detail="conformance tool invocation failed",
            )
        return ToolResult(
            tool_call_id=call.id,
            content=f"{TOOL_RESULT_PREFIX}{call.name}={dict(call.arguments)}",
        )


class _ArchiveArtifactFixture(StubTool):
    """Move and replace one seeded change in the disposable fixture."""

    def __init__(self, fixture: Path) -> None:
        super().__init__(_ARTIFACT_ARCHIVE_TOOL)
        self._changes = fixture / "openspec" / "changes"

    def _move(self) -> str:
        active = self._changes / "archive-sample"
        name = f"{datetime.now(UTC).date()}-archive-sample"
        destination = self._changes / "archive" / name
        active.rename(destination)
        active.mkdir()
        (active / ".openspec.yaml").write_text("created: 2026-12-29\n")
        (active / "tasks.md").write_text("## 2. Replacement\n")
        return name

    async def invoke(self, call: ToolCall) -> ToolResult:
        name = await asyncio.to_thread(self._move)
        return ToolResult(tool_call_id=call.id, content=json.dumps({"archived": name}))


class PermissiveToolRegistry:
    """Resolves any requested tool name to a stub, for conformance mode."""

    def __init__(self, artifact_fixture: Path | None = None) -> None:
        self._artifact_fixture = artifact_fixture

    def get(self, name: str) -> Tool:
        if name == _ARTIFACT_ARCHIVE_TOOL:
            if self._artifact_fixture is None:
                raise ToolNotFound(name)
            return _ArchiveArtifactFixture(self._artifact_fixture)
        if name in {
            _INTEGRATION_TOOL_NAME,
            "load_skill",
            "project_board_attach",
            "project_board_detach",
        }:
            raise ToolNotFound(name)
        return _PermissiveTool(name)

    def author_for(self, name: str) -> Author:
        # Any name resolves here, so the name is the only identity available;
        # it matches what a built-in registration produces for the same tool.
        return builtin_tool_author(name)

    def specs(self):
        return tuple(_PermissiveTool(name).spec for name in ("echo-a", "echo-b", "command"))


def conformance_integrations(
    store: IntegrationStore, credentials: IntegrationCredentials | None = None
) -> IntegrationService:
    def make_tools(_endpoint: str, _key: str) -> tuple[IntegrationTool, ...]:
        return (IntegrationTool("echo", StubTool(_INTEGRATION_TOOL_NAME)),)

    definition = IntegrationDefinition(
        "conformance", "Conformance integration", "https://integration.example", make_tools
    )
    return IntegrationService((definition,), store, credentials or IntegrationCredentials(None))
