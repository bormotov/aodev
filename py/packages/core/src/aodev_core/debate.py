"""Domain records and rules for fixed Debate runs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass, replace
from enum import StrEnum

from aodev_core.review import ReviewMember
from aodev_core.scenario_runs import ScenarioPhase, ScenarioValidationError


class DebateIdeaStatus(StrEnum):
    OPEN = "open"
    REVISED = "revised"
    DISPUTED = "disputed"
    WITHDRAWN = "withdrawn"


class DebateObjectionStatus(StrEnum):
    OUTSTANDING = "outstanding"
    RESOLVED = "resolved"
    ARCHIVED = "archived"


class DebateExchangeKind(StrEnum):
    REPLY = "reply"
    RESOLVED = "resolved"
    DISPUTED = "disputed"


class DebateStopReason(StrEnum):
    ROUND_LIMIT = "round_limit"
    NO_NEW_ARGUMENTS_OR_IDEAS = "no_new_arguments_or_ideas"


@dataclass(frozen=True, slots=True)
class DebateWithdrawal:
    round: int
    actor_kind: str
    actor_id: str
    actor_name: str
    reason: str


@dataclass(frozen=True, slots=True)
class DebateRevision:
    round: int
    author: ReviewMember
    text: str


@dataclass(frozen=True, slots=True)
class DebateExchange:
    round: int
    actor: ReviewMember
    kind: DebateExchangeKind
    reason: str
    argument: str | None


@dataclass(frozen=True, slots=True)
class DebateObjection:
    id: str
    idea_id: str
    critic: ReviewMember
    round: int
    argument: str
    criterion: str
    exchanges: tuple[DebateExchange, ...] = ()
    status: DebateObjectionStatus = DebateObjectionStatus.OUTSTANDING


@dataclass(frozen=True, slots=True)
class DebateIdea:
    id: str
    author: ReviewMember
    original_text: str
    text: str
    introduced_round: int
    unexamined: bool = True
    status: DebateIdeaStatus = DebateIdeaStatus.OPEN
    revisions: tuple[DebateRevision, ...] = ()
    withdrawal: DebateWithdrawal | None = None


@dataclass(frozen=True, slots=True)
class DebateAnswer:
    author: ReviewMember
    text: str


@dataclass(frozen=True, slots=True)
class DebateQuestion:
    id: str
    text: str
    answers: tuple[DebateAnswer, ...] = ()


@dataclass(frozen=True, slots=True)
class DebateInput:
    round: int
    actor_id: str
    actor_name: str
    constraints: tuple[str, ...]
    questions: tuple[DebateQuestion, ...]


@dataclass(frozen=True, slots=True)
class DebateProgress:
    round: int
    max_rounds: int
    ideas: tuple[DebateIdea, ...] = ()
    objections: tuple[DebateObjection, ...] = ()
    user_input: tuple[DebateInput, ...] = ()
    failures: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 1 <= self.round <= self.max_rounds <= 10:
            raise ValueError("Debate round and limit are inconsistent")


@dataclass(frozen=True, slots=True)
class DebateResult:
    rounds: int
    stop_reason: DebateStopReason
    survivors: tuple[DebateIdea, ...]
    withdrawals: tuple[DebateIdea, ...]
    disputes: tuple[str, ...]
    objections: tuple[DebateObjection, ...]
    user_input: tuple[DebateInput, ...]


@dataclass(frozen=True, slots=True)
class DebateContinuation:
    round: int
    closures: tuple[tuple[str, str], ...] = ()
    constraints: tuple[str, ...] = ()
    questions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.round) is not int or not 1 <= self.round <= 10:
            raise ScenarioValidationError("Debate continuation requires a valid completed round")
        closures = tuple((_text(idea_id), _text(reason)) for idea_id, reason in self.closures)
        if len({idea_id for idea_id, _ in closures}) != len(closures):
            raise ScenarioValidationError("Debate continuation repeats an idea closure")
        object.__setattr__(self, "closures", closures)
        object.__setattr__(self, "constraints", tuple(_text(item) for item in self.constraints))
        object.__setattr__(self, "questions", tuple(_text(item) for item in self.questions))


def advance_debate(
    progress: DebateProgress, request: DebateContinuation, actor_id: str, actor_name: str
) -> DebateProgress:
    if request.round != progress.round or progress.round >= progress.max_rounds:
        raise ScenarioValidationError("Debate continuation is outside the current pause")
    closures = dict(request.closures)
    active = {idea.id for idea in progress.ideas if idea.withdrawal is None}
    if closures.keys() - active:
        raise ScenarioValidationError("Debate continuation can withdraw only active ideas")
    ideas = tuple(
        replace(
            idea,
            withdrawal=DebateWithdrawal(
                progress.round, "user", actor_id, actor_name, closures[idea.id]
            ),
        )
        if idea.id in closures
        else idea
        for idea in progress.ideas
    )
    user_input = DebateInput(
        progress.round,
        actor_id,
        actor_name,
        request.constraints,
        tuple(
            DebateQuestion(f"question-{progress.round}-{index}", text)
            for index, text in enumerate(request.questions, 1)
        ),
    )
    return derive_debate_status(
        replace(
            progress,
            round=progress.round + 1,
            ideas=ideas,
            user_input=progress.user_input + (user_input,),
        )
    )


@dataclass(frozen=True, slots=True)
class DebateAssignment:
    member: ReviewMember
    idea_ids: tuple[str, ...] = ()
    objection_ids: tuple[str, ...] = ()
    question_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DebateBatch:
    progress: DebateProgress
    failed: bool


def debate_assignments(
    progress: DebateProgress, phase: ScenarioPhase, members: tuple[ReviewMember, ...]
) -> tuple[DebateAssignment, ...]:
    """Derive each membership's assignment from the shared phase snapshot."""
    if len({member.membership_id for member in members}) != len(members):
        raise ValueError("Debate membership IDs must be unique")
    if phase in (ScenarioPhase.SEED, ScenarioPhase.NEW_IDEAS):
        return tuple(DebateAssignment(member) for member in members)
    active = {idea.id: idea for idea in progress.ideas if idea.withdrawal is None}
    outstanding = tuple(
        objection
        for objection in progress.objections
        if objection.idea_id in active and objection.status == DebateObjectionStatus.OUTSTANDING
    )
    questions = tuple(
        question.id
        for user_input in progress.user_input
        if user_input.round + 1 == progress.round
        for question in user_input.questions
    )
    assignments: list[DebateAssignment] = []
    for member in members:
        if phase == ScenarioPhase.CRITIQUE:
            ideas = tuple(
                idea.id
                for idea in active.values()
                if idea.author.membership_id != member.membership_id
            )
            if ideas or questions:
                assignments.append(DebateAssignment(member, idea_ids=ideas, question_ids=questions))
        elif phase == ScenarioPhase.REPLY:
            assigned = tuple(
                item
                for item in outstanding
                if active[item.idea_id].author.membership_id == member.membership_id
            )
            if assigned:
                assignments.append(
                    DebateAssignment(
                        member,
                        idea_ids=tuple(dict.fromkeys(item.idea_id for item in assigned)),
                        objection_ids=tuple(item.id for item in assigned),
                    )
                )
        elif phase == ScenarioPhase.VERDICT:
            objections = tuple(
                item.id
                for item in outstanding
                if item.critic.membership_id == member.membership_id
                and item.exchanges
                and item.exchanges[-1].kind == DebateExchangeKind.REPLY
                and item.exchanges[-1].round == progress.round
            )
            if objections:
                assignments.append(DebateAssignment(member, objection_ids=objections))
        else:
            raise ValueError("Debate assignments require a model phase")
    return tuple(assignments)


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ScenarioValidationError("Debate responses require nonblank text")
    return value


def _items(value: object) -> list:
    if not isinstance(value, list):
        raise ScenarioValidationError("Debate response must be a list")
    return value


def _fields(value: object, required: set[str], optional: Set[str] = frozenset()) -> dict:
    if not isinstance(value, dict) or not required <= value.keys() <= required | optional:
        raise ScenarioValidationError("Debate response contains unexpected or missing fields")
    return value


def _cover(values: Iterable[str], assigned: tuple[str, ...]) -> None:
    actual = tuple(values)
    if len(actual) != len(assigned) or set(actual) != set(assigned):
        raise ScenarioValidationError("Debate response must cover every assignment exactly once")


def _ideas(
    progress: DebateProgress, assignment: DebateAssignment, response: object, seed: bool
) -> DebateProgress:
    texts = [_text(item) for item in _items(response)]
    if not seed:
        seen = {idea.original_text.strip() for idea in progress.ideas}
        additions = []
        for text in texts:
            normalized = text.strip()
            if normalized not in seen:
                seen.add(normalized)
                additions.append(text)
        texts = additions
    ideas = tuple(
        DebateIdea(f"idea-{index}", assignment.member, text, text, 0 if seed else progress.round)
        for index, text in enumerate(texts, len(progress.ideas) + 1)
    )
    return replace(progress, ideas=progress.ideas + ideas)


def _critique(
    progress: DebateProgress, assignment: DebateAssignment, response: object
) -> DebateProgress:
    data = _fields(response, {"objections", "answers"})
    objections = []
    for index, value in enumerate(_items(data["objections"]), len(progress.objections) + 1):
        item = _fields(value, {"idea_id", "argument", "criterion"})
        idea_id = _text(item["idea_id"])
        if idea_id not in assignment.idea_ids:
            raise ScenarioValidationError("Debate critique targets an ineligible idea")
        objections.append(
            DebateObjection(
                f"objection-{index}",
                idea_id,
                assignment.member,
                progress.round,
                _text(item["argument"]),
                _text(item["criterion"]),
            )
        )
    answers = []
    for value in _items(data["answers"]):
        item = _fields(value, {"question_id", "text"})
        answers.append(
            (_text(item["question_id"]), DebateAnswer(assignment.member, _text(item["text"])))
        )
    _cover((question_id for question_id, _ in answers), assignment.question_ids)
    by_id = dict(answers)
    user_input = tuple(
        replace(
            item,
            questions=tuple(
                replace(question, answers=question.answers + (by_id[question.id],))
                if question.id in by_id
                else question
                for question in item.questions
            ),
        )
        for item in progress.user_input
    )
    return replace(
        progress, objections=progress.objections + tuple(objections), user_input=user_input
    )


def _exchanges(
    progress: DebateProgress, member: ReviewMember, responses: object, *, verdicts: bool
) -> dict[str, DebateExchange]:
    entries = []
    required = {"objection_id", "reason", "outcome"} if verdicts else {"objection_id", "reason"}
    for value in _items(responses):
        item = _fields(value, required, {"argument"})
        kind = DebateExchangeKind.REPLY
        if verdicts:
            outcome = item["outcome"]
            if outcome not in ("resolved", "disputed"):
                raise ScenarioValidationError("Debate verdict must resolve or dispute")
            kind = DebateExchangeKind(outcome)
        entries.append(
            (
                _text(item["objection_id"]),
                DebateExchange(
                    progress.round,
                    member,
                    kind,
                    _text(item["reason"]),
                    _text(item["argument"]) if "argument" in item else None,
                ),
            )
        )
    if len(entries) != len(dict(entries)):
        raise ScenarioValidationError("Debate exchanges must identify distinct objections")
    return dict(entries)


def _replies(
    progress: DebateProgress, assignment: DebateAssignment, response: object
) -> DebateProgress:
    member = assignment.member
    data = _fields(response, {"replies", "revisions", "withdrawals"})
    replies = _exchanges(progress, member, data["replies"], verdicts=False)
    revisions: dict[str, DebateRevision] = {}
    withdrawals: dict[str, DebateWithdrawal] = {}
    for value in _items(data["revisions"]):
        item = _fields(value, {"idea_id", "text"})
        idea_id = _text(item["idea_id"])
        if idea_id not in assignment.idea_ids or idea_id in revisions:
            raise ScenarioValidationError("Debate revision targets an ineligible or repeated idea")
        revisions[idea_id] = DebateRevision(progress.round, member, _text(item["text"]))
    for value in _items(data["withdrawals"]):
        item = _fields(value, {"idea_id", "reason"})
        idea_id = _text(item["idea_id"])
        if idea_id not in assignment.idea_ids or idea_id in withdrawals or idea_id in revisions:
            raise ScenarioValidationError(
                "Debate withdrawal targets an ineligible or repeated idea"
            )
        withdrawals[idea_id] = DebateWithdrawal(
            progress.round, "agent", member.membership_id, member.name, _text(item["reason"])
        )
    assigned = tuple(
        item.id
        for item in progress.objections
        if item.id in assignment.objection_ids and item.idea_id not in withdrawals
    )
    _cover(replies, assigned)
    ideas = []
    for idea in progress.ideas:
        if idea.id in withdrawals:
            idea = replace(idea, withdrawal=withdrawals[idea.id])
        if (revision := revisions.get(idea.id)) is not None and idea.text != revision.text:
            idea = replace(idea, text=revision.text, revisions=idea.revisions + (revision,))
        ideas.append(idea)
    return replace(
        progress,
        ideas=tuple(ideas),
        objections=tuple(
            replace(item, exchanges=item.exchanges + (replies[item.id],))
            if item.id in replies
            else item
            for item in progress.objections
        ),
    )


def _verdicts(
    progress: DebateProgress, assignment: DebateAssignment, response: object
) -> DebateProgress:
    exchanges = _exchanges(progress, assignment.member, response, verdicts=True)
    _cover(exchanges, assignment.objection_ids)
    objections = []
    for item in progress.objections:
        if exchange := exchanges.get(item.id):
            status = (
                DebateObjectionStatus.RESOLVED
                if exchange.kind == DebateExchangeKind.RESOLVED
                else DebateObjectionStatus.OUTSTANDING
            )
            item = replace(item, exchanges=item.exchanges + (exchange,), status=status)
        objections.append(item)
    return replace(progress, objections=tuple(objections))


def derive_debate_status(progress: DebateProgress) -> DebateProgress:
    withdrawn = {idea.id for idea in progress.ideas if idea.withdrawal is not None}
    objections = tuple(
        replace(item, status=DebateObjectionStatus.ARCHIVED)
        if item.idea_id in withdrawn and item.status == DebateObjectionStatus.OUTSTANDING
        else item
        for item in progress.objections
    )
    disputed = {
        item.idea_id for item in objections if item.status == DebateObjectionStatus.OUTSTANDING
    }
    ideas = []
    for idea in progress.ideas:
        if idea.id in withdrawn:
            status = DebateIdeaStatus.WITHDRAWN
        elif idea.id in disputed:
            status = DebateIdeaStatus.DISPUTED
        elif idea.revisions:
            status = DebateIdeaStatus.REVISED
        else:
            status = DebateIdeaStatus.OPEN
        ideas.append(replace(idea, status=status))
    return replace(progress, ideas=tuple(ideas), objections=objections)


def settle_debate_batch(
    snapshot: DebateProgress,
    phase: ScenarioPhase,
    members: tuple[ReviewMember, ...],
    responses: Mapping[str, object],
) -> DebateBatch:
    """Settle one phase in roster order. Each member's response applies atomically."""
    assignments = debate_assignments(snapshot, phase, members)
    if responses.keys() - {assignment.member.membership_id for assignment in assignments}:
        raise ScenarioValidationError("Debate response came from an unscheduled membership")
    progress = snapshot
    successful = 0
    for assignment in assignments:
        member_id = assignment.member.membership_id
        response = responses.get(member_id)
        try:
            match phase:
                case ScenarioPhase.SEED | ScenarioPhase.NEW_IDEAS:
                    progress = _ideas(progress, assignment, response, phase == ScenarioPhase.SEED)
                case ScenarioPhase.CRITIQUE:
                    progress = _critique(progress, assignment, response)
                case ScenarioPhase.REPLY:
                    progress = _replies(progress, assignment, response)
                case ScenarioPhase.VERDICT:
                    progress = _verdicts(progress, assignment, response)
        except ScenarioValidationError:
            failure = (
                f"{assignment.member.name} ({member_id}), round {snapshot.round}, "
                f"{phase.value}: submission failed."
            )
            progress = replace(progress, failures=progress.failures + (failure,))
        else:
            successful += 1
    failed = bool(assignments) and successful == 0
    if phase == ScenarioPhase.SEED and not progress.ideas:
        if not failed:
            progress = replace(
                progress, failures=progress.failures + ("No initial ideas were accepted.",)
            )
        failed = True
    if phase == ScenarioPhase.CRITIQUE and not failed:
        progress = replace(
            progress,
            ideas=tuple(
                replace(idea, unexamined=False) if idea.withdrawal is None else idea
                for idea in progress.ideas
            ),
        )
    return DebateBatch(derive_debate_status(progress), failed)


def debate_stop_reason(progress: DebateProgress) -> DebateStopReason | None:
    if progress.round == progress.max_rounds:
        return DebateStopReason.ROUND_LIMIT
    if any(idea.introduced_round == progress.round for idea in progress.ideas):
        return None
    before: set[tuple[str, str]] = set()
    current: set[tuple[str, str]] = set()
    for item in progress.objections:
        bucket = current if item.round == progress.round else before
        bucket.add((item.idea_id, item.argument.strip()))
        for exchange in item.exchanges:
            if exchange.argument is not None:
                bucket = current if exchange.round == progress.round else before
                bucket.add((item.idea_id, exchange.argument.strip()))
    for user_input in progress.user_input:
        bucket = current if user_input.round + 1 == progress.round else before
        for question in user_input.questions:
            bucket.update((question.id, answer.text.strip()) for answer in question.answers)
    if current - before:
        return None
    return DebateStopReason.NO_NEW_ARGUMENTS_OR_IDEAS


def build_debate_result(progress: DebateProgress) -> DebateResult:
    reason = debate_stop_reason(progress)
    if reason is None:
        raise ValueError("Debate still has new arguments or ideas and rounds remaining")
    progress = derive_debate_status(progress)
    return DebateResult(
        progress.round,
        reason,
        tuple(idea for idea in progress.ideas if idea.withdrawal is None),
        tuple(idea for idea in progress.ideas if idea.withdrawal is not None),
        tuple(
            item.id
            for item in progress.objections
            if item.status == DebateObjectionStatus.OUTSTANDING
        ),
        progress.objections,
        progress.user_input,
    )
