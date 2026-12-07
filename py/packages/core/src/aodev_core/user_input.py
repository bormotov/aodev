"""Typed user-input requests, answers, and the ``ask_user`` tool schema.

Agent-supplied question text, option labels and descriptions are literal,
untrusted display data: they are validated for structure only, kept verbatim,
and grant no permission or approval. The harness allocates opaque request,
question and option identifiers, keeps them stable for the lifetime of the
request, and offers a free-text answer path for every question in addition to
the supplied options. Requests and submissions are validated as a whole before
any value is built.

The tool is turn-scoped: it exists only for an explicitly interactive turn with
a :class:`HumanInputAdapter` and a resumable client-mode tool execution path.
The shared tool registry and memory-save tool selection never carry it, so
subagent, background and memory-save execution cannot reach a human.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from aodev_core.domain import Author, ToolCall, ToolMode, ToolResult, ToolSpec
from aodev_core.errors import ToolArgumentError

if TYPE_CHECKING:
    from aodev_core.protocols import IdGenerator

ASK_USER_TOOL_NAME = "ask_user"


class ChoiceMode(StrEnum):
    """How many supplied options a question accepts."""

    single = "single"
    multiple = "multiple"


def _require_text(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"invalid ask_user argument: {what} must be nonblank text")
    return value


def _require_id(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ToolArgumentError(f"invalid ask_user argument: {what} must be an identifier")
    return value


@dataclass(frozen=True, slots=True)
class QuestionOption:
    """One selectable option. ``label`` and ``description`` are display data."""

    id: str
    label: str
    description: str | None = None

    def __post_init__(self) -> None:
        _require_id(self.id, "option id")
        _require_text(self.label, "option label")
        if self.description is not None and not isinstance(self.description, str):
            raise ToolArgumentError("invalid ask_user argument: option description must be text")


@dataclass(frozen=True, slots=True)
class UserQuestion:
    """One ordered question with its ordered options and choice mode."""

    id: str
    text: str
    mode: ChoiceMode
    options: tuple[QuestionOption, ...]

    def __post_init__(self) -> None:
        _require_id(self.id, "question id")
        _require_text(self.text, "question text")
        if not isinstance(self.mode, ChoiceMode):
            raise ToolArgumentError(
                "invalid ask_user argument: question mode must be single or multiple"
            )
        if not isinstance(self.options, tuple) or not self.options:
            raise ToolArgumentError("invalid ask_user argument: question needs at least one option")
        option_ids = [option.id for option in self.options]
        if len(set(option_ids)) != len(option_ids):
            raise ToolArgumentError("invalid ask_user argument: option ids must be distinct")


@dataclass(frozen=True, slots=True)
class UserInputRequest:
    """One pending request: ordered questions with stable identifiers."""

    id: str
    questions: tuple[UserQuestion, ...]

    def __post_init__(self) -> None:
        _require_id(self.id, "request id")
        if not isinstance(self.questions, tuple) or not self.questions:
            raise ToolArgumentError(
                "invalid ask_user argument: request needs at least one question"
            )
        question_ids = [question.id for question in self.questions]
        if len(set(question_ids)) != len(question_ids):
            raise ToolArgumentError("invalid ask_user argument: question ids must be distinct")

    def question(self, question_id: str) -> UserQuestion:
        for question in self.questions:
            if question.id == question_id:
                return question
        raise ValueError("invalid user input submission: unknown question id")


@dataclass(frozen=True, slots=True)
class OptionAnswer:
    """A selected-option answer: one option in single-choice mode, more in multiple."""

    question_id: str
    option_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TextAnswer:
    """A free-text answer for one question."""

    question_id: str
    text: str


UserAnswer = OptionAnswer | TextAnswer


@dataclass(frozen=True, slots=True)
class UserInputAnswer:
    """The accepted submission: every request question answered exactly once."""

    request_id: str
    answers: tuple[UserAnswer, ...]

    def for_question(self, question_id: str) -> UserAnswer:
        for answer in self.answers:
            if answer.question_id == question_id:
                return answer
        raise ValueError("invalid user input submission: question is not answered")


class UserInputPhase(StrEnum):
    """Lifecycle phase of a durable user-input continuation."""

    pending = "pending"
    ready = "ready"


class UserInputOutcome(StrEnum):
    """Accepted resolution of a pending request.

    ``cancelled`` records that the wait was cancelled rather than answered or
    dismissed; it never appears on a live checkpoint, which cancellation
    invalidates, only on the stored resolution identity.
    """

    answered = "answered"
    dismissed = "dismissed"
    cancelled = "cancelled"


USER_INPUT_DECLINED_RESULT = '{"declined": true}'


def render_user_input_declined() -> str:
    """The machine-readable declined tool result for a dismissed request."""
    return USER_INPUT_DECLINED_RESULT


@dataclass(frozen=True, slots=True)
class UserInputResolutionRecord:
    """Compact identity of a resolved request, kept while its session exists.

    Keyed by session and request so a retry can be distinguished from an
    unknown request after the consumable checkpoint has been consumed or
    replaced. It carries no submitted answer text and follows session
    deletion.
    """

    session_id: str
    request_id: str
    turn_id: str
    actor: Author
    outcome: UserInputOutcome
    created_at: str | None = None

    def __post_init__(self) -> None:
        _require_id(self.session_id, "resolution session id")
        _require_id(self.request_id, "resolution request id")
        _require_id(self.turn_id, "resolution turn id")
        if not isinstance(self.actor, Author):
            raise ValueError("resolution actor must be an Author")
        if not isinstance(self.outcome, UserInputOutcome):
            raise ValueError("resolution outcome must be a typed outcome")


@dataclass(frozen=True, slots=True)
class UserInputCheckpoint:
    """A durable user-input continuation keyed by its original turn.

    ``phase`` is ``pending`` while the request waits for the user and ``ready``
    once its resolution is committed and awaiting handoff to execution. A
    ``ready`` continuation carries a typed ``outcome``: ``answered`` with the
    accepted answer, or ``dismissed`` with the declined result instead.
    ``actor`` is the human bound to the interaction; ``history_position`` is the
    guarded message count at publication. ``continuation`` is the versioned
    resume payload the execution runtime attaches; it carries no credentials or
    live provider objects.
    """

    turn_id: str
    session_id: str
    request_id: str
    call_id: str
    request: UserInputRequest
    phase: UserInputPhase
    actor: Author
    history_position: int
    answer: UserInputAnswer | None = None
    outcome: UserInputOutcome | None = None
    continuation: Mapping[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self) -> None:
        _require_id(self.turn_id, "checkpoint turn id")
        _require_id(self.session_id, "checkpoint session id")
        _require_id(self.call_id, "checkpoint call id")
        if self.request_id != self.request.id:
            raise ValueError("invalid user input checkpoint: request id does not match")
        if not isinstance(self.phase, UserInputPhase):
            raise ValueError("invalid user input checkpoint: unknown phase")
        if not isinstance(self.actor, Author):
            raise ValueError("invalid user input checkpoint: actor must be an Author")
        if not isinstance(self.history_position, int) or self.history_position < 0:
            raise ValueError("invalid user input checkpoint: history position must be a count")
        if self.outcome is not None and not isinstance(self.outcome, UserInputOutcome):
            raise ValueError("invalid user input checkpoint: unknown outcome")
        if self.phase is UserInputPhase.pending and (
            self.answer is not None or self.outcome is not None
        ):
            raise ValueError("invalid user input checkpoint: pending request has no resolution")
        if self.phase is UserInputPhase.ready:
            if self.outcome is UserInputOutcome.answered:
                if self.answer is None:
                    raise ValueError(
                        "invalid user input checkpoint: answered continuation needs an answer"
                    )
            elif self.outcome is UserInputOutcome.dismissed:
                if self.answer is not None:
                    raise ValueError(
                        "invalid user input checkpoint: dismissed continuation carries no answer"
                    )
            else:
                raise ValueError(
                    "invalid user input checkpoint: ready continuation needs an answered "
                    "or dismissed outcome"
                )
        if self.answer is not None and self.answer.request_id != self.request.id:
            raise ValueError("invalid user input checkpoint: answer does not match the request")


ASK_USER_TOOL_SPEC = ToolSpec(
    name=ASK_USER_TOOL_NAME,
    description=(
        "Use this tool whenever you need a decision from the user or missing "
        "information to proceed. If uncertainty could materially affect scope, "
        "externally observable behavior, compatibility, or acceptance criteria, "
        "you must ask through this tool before continuing. Pausing execution "
        "and waiting for the user's response is a normal and expected part of "
        "the workflow, not an error. Do not make material decisions on the "
        "user's behalf and do not guess. For minor details you may make "
        "reasonable assumptions (record them); for anything material — ask. "
        "Each question is single- or multiple-choice with short option labels, "
        "and the user may also answer any question in free text."
    ),
    parameters={
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "minItems": 1,
                "description": "Ordered questions to ask.",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "minLength": 1, "description": "Question."},
                        "mode": {
                            "type": "string",
                            "enum": [ChoiceMode.single.value, ChoiceMode.multiple.value],
                            "description": "How many options may be selected.",
                        },
                        "options": {
                            "type": "array",
                            "minItems": 1,
                            "description": "Ordered answer options.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {
                                        "type": "string",
                                        "minLength": 1,
                                        "description": "Short option label.",
                                    },
                                    "description": {
                                        "type": "string",
                                        "description": "Optional option detail.",
                                    },
                                },
                                "required": ["label"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["text", "mode", "options"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["questions"],
        "additionalProperties": False,
    },
)


def _parse_option(payload: Any) -> tuple[str, str | None]:
    if not isinstance(payload, Mapping) or not payload.keys() <= {"label", "description"}:
        raise ToolArgumentError(
            "invalid ask_user argument: option must carry label and description"
        )
    label = _require_text(payload.get("label"), "option label")
    description = payload.get("description")
    if description is not None and not isinstance(description, str):
        raise ToolArgumentError("invalid ask_user argument: option description must be text")
    return label, description


def _parse_question(payload: Any) -> tuple[str, ChoiceMode, tuple[tuple[str, str | None], ...]]:
    if not isinstance(payload, Mapping) or not payload.keys() <= {"text", "mode", "options"}:
        raise ToolArgumentError(
            "invalid ask_user argument: question must carry text, mode and options"
        )
    text = _require_text(payload.get("text"), "question text")
    mode = payload.get("mode")
    if mode not in (ChoiceMode.single.value, ChoiceMode.multiple.value):
        raise ToolArgumentError(
            "invalid ask_user argument: question mode must be single or multiple"
        )
    options = payload.get("options")
    if not isinstance(options, Sequence) or isinstance(options, (str, bytes)) or not options:
        raise ToolArgumentError("invalid ask_user argument: question needs at least one option")
    return text, ChoiceMode(mode), tuple(_parse_option(option) for option in options)


def build_user_input_request(
    arguments: Mapping[str, Any], *, request_id: str, ids: IdGenerator
) -> UserInputRequest:
    """Validate a whole ``ask_user`` call payload, then allocate stable identifiers.

    Questions and options keep the supplied order and receive opaque ids while
    walking that order (each question before its options). The entire payload is
    validated before any identifier is allocated, so a malformed call yields no
    partial request.
    """
    if not isinstance(arguments, Mapping) or not arguments.keys() <= {"questions"}:
        raise ToolArgumentError("invalid ask_user argument: only questions are accepted")
    questions = arguments.get("questions")
    if not isinstance(questions, Sequence) or isinstance(questions, (str, bytes)) or not questions:
        raise ToolArgumentError("invalid ask_user argument: at least one question is required")
    parsed = tuple(_parse_question(question) for question in questions)
    return UserInputRequest(
        id=_require_id(request_id, "request id"),
        questions=tuple(
            UserQuestion(
                id=ids.new_id(),
                text=text,
                mode=mode,
                options=tuple(
                    QuestionOption(id=ids.new_id(), label=label, description=description)
                    for label, description in option_payloads
                ),
            )
            for text, mode, option_payloads in parsed
        ),
    )


def _parse_answer(request: UserInputRequest, payload: Any) -> UserAnswer:
    if not isinstance(payload, Mapping) or not payload.keys() <= {
        "question_id",
        "text",
        "option_ids",
    }:
        raise ValueError("invalid user input submission: answer shape is not recognized")
    question_id = _require_id(payload.get("question_id"), "answer question id")
    question = request.question(question_id)
    has_text = "text" in payload
    has_options = "option_ids" in payload
    if has_text == has_options:
        raise ValueError(
            "invalid user input submission: answer needs exactly one of text or option_ids"
        )
    if has_text:
        text = _require_text(payload["text"], "answer text")
        return TextAnswer(question_id=question_id, text=text)
    option_ids = payload["option_ids"]
    if (
        not isinstance(option_ids, Sequence)
        or isinstance(option_ids, (str, bytes))
        or not option_ids
    ):
        raise ValueError("invalid user input submission: option_ids must be a nonempty list")
    ids = tuple(_require_id(option_id, "option id") for option_id in option_ids)
    if len(set(ids)) != len(ids):
        raise ValueError("invalid user input submission: option ids must be distinct")
    known = {option.id for option in question.options}
    if not set(ids) <= known:
        raise ValueError("invalid user input submission: foreign option id")
    if question.mode is ChoiceMode.single and len(ids) != 1:
        raise ValueError("invalid user input submission: single-choice answer needs one option")
    return OptionAnswer(question_id=question_id, option_ids=ids)


def parse_user_input_submission(
    request: UserInputRequest, payload: Mapping[str, Any]
) -> UserInputAnswer:
    """Validate a whole submission against its pending request.

    Every question is answered exactly once, either with one nonblank free-text
    response or with distinct option identifiers from that question. The entire
    submission is validated before an answer value is built, so a malformed
    submission is rejected as a whole.
    """
    if not isinstance(payload, Mapping) or not payload.keys() <= {"request_id", "answers"}:
        raise ValueError("invalid user input submission: unexpected fields")
    request_id = _require_id(payload.get("request_id"), "submission request id")
    if request_id != request.id:
        raise ValueError("invalid user input submission: request id does not match")
    answers = payload.get("answers")
    if (
        not isinstance(answers, Sequence)
        or isinstance(answers, (str, bytes))
        or len(answers) != len(request.questions)
    ):
        raise ValueError("invalid user input submission: every question must be answered")
    parsed = tuple(_parse_answer(request, answer) for answer in answers)
    answered = [answer.question_id for answer in parsed]
    if len(set(answered)) != len(answered) or set(answered) != {
        question.id for question in request.questions
    }:
        raise ValueError("invalid user input submission: every question must be answered once")
    return UserInputAnswer(request_id=request_id, answers=parsed)


def render_user_input_answer(request: UserInputRequest, answer: UserInputAnswer) -> str:
    """Encode the accepted answers as structured text for the linked tool result.

    The answer must cover the request's questions exactly once. Question text
    and selected option labels are passed through as literal display data.
    """
    if answer.request_id != request.id:
        raise ValueError("invalid user input answer: request id does not match")
    if len(answer.answers) != len(request.questions):
        raise ValueError("invalid user input answer: every question must be answered once")
    entries = []
    for question in request.questions:
        item = answer.for_question(question.id)
        entry: dict[str, Any] = {"question_id": question.id, "question": question.text}
        if isinstance(item, OptionAnswer):
            labels = {option.id: option.label for option in question.options}
            entry["selected"] = [labels[option_id] for option_id in item.option_ids]
        else:
            entry["answer"] = item.text
        entries.append(entry)
    return json.dumps(entries, ensure_ascii=False)


@runtime_checkable
class HumanInputAdapter(Protocol):
    """Turn-scoped harness capability for structured user input.

    The harness provides it only for explicitly interactive turns whose tool
    execution can resume from durable state. It binds each request to its
    session, turn, assistant call and intended human, and exposes internal
    operations to discover the wait, submit answers and cancel.
    """

    async def request_answer(self, call: ToolCall, request: UserInputRequest) -> UserInputAnswer:
        """Publish the request bound to ``call`` and return its accepted answer."""
        ...


def ask_user_available(adapter: HumanInputAdapter | None, mode: ToolMode | None) -> bool:
    """Whether a turn may advertise and execute ``ask_user``.

    Requires an explicitly interactive turn with a turn-scoped human input
    adapter and a resumable client-mode tool execution path. Native and no-tool
    modes cannot resume from durable state, and execution contexts that do not
    inject the adapter (subagents, background runs, memory-save passes) are
    never eligible.
    """
    return adapter is not None and mode is ToolMode.client


class AskUserTool:
    """Execute ``ask_user`` for one eligible interactive turn."""

    spec = ASK_USER_TOOL_SPEC

    def __init__(self, adapter: HumanInputAdapter, ids: IdGenerator) -> None:
        self._adapter = adapter
        self._ids = ids

    async def invoke(self, call: ToolCall) -> ToolResult:
        # Validate the whole payload before any request exists: a malformed
        # call reports a tool error and never reaches the harness.
        request = build_user_input_request(
            call.arguments, request_id=self._ids.new_id(), ids=self._ids
        )
        answer = await self._adapter.request_answer(call, request)
        return ToolResult(tool_call_id=call.id, content=render_user_input_answer(request, answer))


def session_ask_user_tool(
    adapter: HumanInputAdapter | None, ids: IdGenerator, mode: ToolMode | None
) -> AskUserTool | None:
    """Build the turn-scoped tool when the turn is eligible for user input."""
    if not ask_user_available(adapter, mode):
        return None
    return AskUserTool(adapter, ids)
