"""Pure domain types and validation for fixed scenario runs."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from fractions import Fraction
from typing import TYPE_CHECKING

from aodev_core.review import ReviewProgress

if TYPE_CHECKING:
    from aodev_core.debate import DebateProgress


class ScenarioPhase(StrEnum):
    PROPOSAL = "proposal"
    GROUPING = "grouping"
    SCORING = "scoring"
    REVIEW = "review"
    REVISION = "revision"
    DECISION = "decision"
    SEED = "seed"
    CRITIQUE = "critique"
    REPLY = "reply"
    VERDICT = "verdict"
    NEW_IDEAS = "new_ideas"
    WAITING = "waiting"
    PUBLICATION = "publication"


class ScenarioStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ScenarioValidationError(ValueError):
    """A structured scenario response does not satisfy its phase contract."""


@dataclass(frozen=True, slots=True)
class ScenarioProposal:
    id: str
    text: str
    author_membership_id: str

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.author_membership_id.strip():
            raise ValueError("scenario proposal identifiers must be nonblank")
        if not self.text.strip():
            raise ValueError("scenario proposal text must be nonblank")


@dataclass(frozen=True, slots=True)
class ScenarioOption:
    """One grouped option, preserving every original and its membership author."""

    id: str
    originals: tuple[ScenarioProposal, ...]

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.originals:
            raise ValueError("scenario option requires an ID and at least one original")
        if len({proposal.id for proposal in self.originals}) != len(self.originals):
            raise ValueError("scenario option originals must have unique IDs")

    @property
    def text(self) -> str:
        return self.originals[0].text

    @property
    def author_membership_ids(self) -> frozenset[str]:
        return frozenset(proposal.author_membership_id for proposal in self.originals)


@dataclass(frozen=True, slots=True)
class ScenarioVote:
    option_id: str
    membership_id: str
    score: int
    objection: str | None = None

    def __post_init__(self) -> None:
        if not self.option_id.strip() or not self.membership_id.strip():
            raise ValueError("scenario vote identifiers must be nonblank")
        if not 1 <= self.score <= 5:
            raise ValueError("scenario vote score must be between one and five")


@dataclass(frozen=True, slots=True)
class ScenarioBallot:
    membership_id: str
    votes: tuple[ScenarioVote, ...]

    def __post_init__(self) -> None:
        if not self.membership_id.strip():
            raise ValueError("scenario ballot membership ID must be nonblank")
        if any(vote.membership_id != self.membership_id for vote in self.votes):
            raise ValueError("scenario ballot votes must share the ballot membership")


@dataclass(frozen=True, slots=True)
class ScenarioRankedOption:
    id: str
    text: str
    originals: tuple[str, ...]
    author_membership_ids: tuple[str, ...]
    rank: int | None
    vote_count: int
    mean: float | None
    minimum: int | None
    maximum: int | None
    objections: tuple[str, ...]
    unscored_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ScenarioProgress:
    message_id: str
    phase: ScenarioPhase
    completed_steps: int
    total_steps: int
    failure_count: int
    status: ScenarioStatus
    result_id: str | None = None
    review: ReviewProgress | None = None
    debate: DebateProgress | None = None

    def __post_init__(self) -> None:
        if not self.message_id.strip():
            raise ValueError("scenario progress requires a message ID")
        if self.completed_steps < 0 or self.total_steps < 1:
            raise ValueError("scenario progress step counts are invalid")
        if self.completed_steps > self.total_steps or self.failure_count < 0:
            raise ValueError("scenario progress counts are inconsistent")


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    id: str
    card_id: str
    launch_id: str
    options: tuple[ScenarioRankedOption, ...]
    failures: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.card_id.strip() or not self.launch_id.strip():
            raise ValueError("scenario result identifiers must be nonblank")
        if len({option.id for option in self.options}) != len(self.options):
            raise ValueError("scenario result option IDs must be unique")


def validate_proposals(
    response: object,
    *,
    membership_id: str,
    proposal_limit: int,
    id_prefix: str,
) -> tuple[ScenarioProposal, ...]:
    """Validate one participant's complete proposal array or reject it entirely."""
    if not 1 <= proposal_limit <= 10:
        raise ValueError("proposal limit must be between one and ten")
    if not membership_id.strip() or not id_prefix.strip():
        raise ValueError("proposal membership and ID prefix must be nonblank")
    if not isinstance(response, list) or len(response) > proposal_limit:
        raise ScenarioValidationError("proposal response is not an allowed bounded array")
    if any(not isinstance(text, str) or not text.strip() for text in response):
        raise ScenarioValidationError("proposal response contains blank or non-text options")
    return tuple(
        ScenarioProposal(f"{id_prefix}-{index + 1}", text, membership_id)
        for index, text in enumerate(response)
    )


def validate_grouping(
    response: object, proposals: tuple[ScenarioProposal, ...]
) -> tuple[ScenarioOption, ...]:
    """Validate a complete partition of proposal IDs and build stable options."""
    if not isinstance(response, list) or not response:
        raise ScenarioValidationError("grouping must be a nonempty array of groups")
    by_id = {proposal.id: proposal for proposal in proposals}
    flattened: list[str] = []
    groups: list[list[str]] = []
    for group in response:
        if not isinstance(group, list) or not group:
            raise ScenarioValidationError("grouping contains an empty or invalid group")
        if any(not isinstance(proposal_id, str) for proposal_id in group):
            raise ScenarioValidationError("grouping contains a non-text proposal ID")
        groups.append(group)
        flattened.extend(group)
    if len(flattened) != len(set(flattened)) or set(flattened) != set(by_id):
        raise ScenarioValidationError("grouping must cover each proposal ID exactly once")

    stable_index = {proposal.id: index for index, proposal in enumerate(proposals)}
    return tuple(
        ScenarioOption(
            id=min(group, key=stable_index.__getitem__),
            originals=tuple(
                by_id[proposal_id] for proposal_id in sorted(group, key=stable_index.__getitem__)
            ),
        )
        for group in groups
    )


def singleton_options(proposals: tuple[ScenarioProposal, ...]) -> tuple[ScenarioOption, ...]:
    """Keep each original separate when model grouping is invalid or unavailable."""
    return tuple(ScenarioOption(proposal.id, (proposal,)) for proposal in proposals)


def eligible_memberships(
    option: ScenarioOption, participant_membership_ids: tuple[str, ...]
) -> tuple[str, ...]:
    """Return ordered memberships that did not author any original in an option."""
    if len(set(participant_membership_ids)) != len(participant_membership_ids):
        raise ValueError("participant membership IDs must be unique")
    return tuple(
        membership_id
        for membership_id in participant_membership_ids
        if membership_id not in option.author_membership_ids
    )


def validate_ballot(
    response: object,
    *,
    membership_id: str,
    eligible_option_ids: tuple[str, ...],
) -> ScenarioBallot:
    """Validate an all-or-nothing ballot with exactly one score per eligible option."""
    if not membership_id.strip() or len(set(eligible_option_ids)) != len(eligible_option_ids):
        raise ValueError("ballot membership and eligible option IDs must be valid")
    if not isinstance(response, list):
        raise ScenarioValidationError("ballot must be an array")
    if len(response) != len(eligible_option_ids):
        raise ScenarioValidationError("ballot must score every eligible option exactly once")
    expected = set(eligible_option_ids)
    votes: list[ScenarioVote] = []
    seen: set[str] = set()
    for item in response:
        if not isinstance(item, dict) or set(item) - {"option_id", "score", "objection"}:
            raise ScenarioValidationError("ballot vote has invalid fields")
        option_id = item.get("option_id")
        score = item.get("score")
        objection = item.get("objection")
        if (
            not isinstance(option_id, str)
            or option_id not in expected
            or option_id in seen
            or isinstance(score, bool)
            or not isinstance(score, int)
            or not 1 <= score <= 5
            or (objection is not None and not isinstance(objection, str))
        ):
            raise ScenarioValidationError("ballot contains an invalid or repeated vote")
        seen.add(option_id)
        votes.append(ScenarioVote(option_id, membership_id, score, objection))
    if seen != expected:
        raise ScenarioValidationError("ballot is missing eligible options")
    return ScenarioBallot(membership_id, tuple(votes))


def rank_options(
    options: tuple[ScenarioOption, ...],
    ballots: tuple[ScenarioBallot, ...],
    eligible_memberships_by_option: dict[str, tuple[str, ...]],
) -> tuple[ScenarioRankedOption, ...]:
    """Build a stable scored/unscored result using exact mean comparisons."""
    option_ids = {option.id for option in options}
    if len(option_ids) != len(options):
        raise ValueError("scenario option IDs must be unique")
    if set(eligible_memberships_by_option) - option_ids:
        raise ValueError("eligible membership map references an unknown option")
    seen_ballots: set[str] = set()
    votes_by_option: dict[str, list[ScenarioVote]] = {option.id: [] for option in options}
    for ballot in ballots:
        if ballot.membership_id in seen_ballots:
            raise ValueError("scenario membership may submit only one ballot")
        seen_ballots.add(ballot.membership_id)
        for vote in ballot.votes:
            if vote.option_id not in votes_by_option:
                raise ValueError("scenario ballot references an unknown option")
            if ballot.membership_id not in eligible_memberships_by_option.get(vote.option_id, ()):
                raise ValueError("scenario ballot includes an ineligible membership")
            votes_by_option[vote.option_id].append(vote)

    ranked: list[tuple[ScenarioOption, ScenarioRankedOption, Fraction | None]] = []
    for option in options:
        votes = votes_by_option[option.id]
        score_values = [vote.score for vote in votes]
        exact_mean = Fraction(sum(score_values), len(score_values)) if score_values else None
        objected = [vote for vote in votes if vote.objection and vote.objection.strip()]
        lowest_objected_score = min((vote.score for vote in objected), default=None)
        objections = tuple(
            vote.objection.strip()
            for vote in objected
            if vote.score == lowest_objected_score and vote.objection is not None
        )
        eligible = eligible_memberships_by_option.get(option.id, ())
        reason = None
        if not votes:
            reason = "no_eligible_voters" if not eligible else "no_valid_ballots"
        ranked_option = ScenarioRankedOption(
            id=option.id,
            text=option.text,
            originals=tuple(proposal.text for proposal in option.originals),
            author_membership_ids=tuple(
                dict.fromkeys(proposal.author_membership_id for proposal in option.originals)
            ),
            rank=None,
            vote_count=len(votes),
            mean=float(exact_mean) if exact_mean is not None else None,
            minimum=min(score_values) if score_values else None,
            maximum=max(score_values) if score_values else None,
            objections=objections,
            unscored_reason=reason,
        )
        ranked.append((option, ranked_option, exact_mean))

    scored = sorted(
        (item for item in ranked if item[2] is not None),
        key=lambda item: (-item[2], item[0].id),
    )
    unscored = sorted((item for item in ranked if item[2] is None), key=lambda item: item[0].id)
    ranked_with_places: list[ScenarioRankedOption] = []
    last_mean: Fraction | None = None
    last_rank = 0
    for index, (_, option, exact_mean) in enumerate(scored, start=1):
        assert exact_mean is not None
        if exact_mean != last_mean:
            last_rank = index
            last_mean = exact_mean
        ranked_with_places.append(replace(option, rank=last_rank))
    ranked_with_places.extend(option for _, option, _ in unscored)
    return tuple(ranked_with_places)
