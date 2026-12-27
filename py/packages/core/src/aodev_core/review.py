"""Validation and immutable records for a Review scenario."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Self


class ReviewValidationError(ValueError):
    """A complete Review response failed phase validation."""


class ReviewClassification(StrEnum):
    BLOCKING = "blocking"
    SUGGESTION = "suggestion"


class ReviewOutcome(StrEnum):
    RESOLVED = "resolved"
    ACCEPTED_RISK = "accepted_risk"


@dataclass(frozen=True, slots=True)
class ReviewMember:
    membership_id: str
    agent_id: str
    name: str


@dataclass(frozen=True, slots=True)
class ReviewReply:
    round: int
    text: str


@dataclass(frozen=True, slots=True)
class ReviewDecision:
    outcome: ReviewOutcome
    actor_id: str
    actor_name: str
    round: int


@dataclass(frozen=True, slots=True)
class ReviewThread:
    id: str
    author: ReviewMember
    round: int
    classification: ReviewClassification
    text: str
    replies: tuple[ReviewReply, ...] = ()
    decision: ReviewDecision | None = None

    @property
    def is_open_blocker(self) -> bool:
        return self.classification is ReviewClassification.BLOCKING and self.decision is None

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["replies"] = list(payload["replies"])
        if self.decision is None:
            del payload["decision"]
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> Self:
        decision = payload.get("decision")
        return cls(
            id=payload["id"],
            author=ReviewMember(**payload["author"]),
            round=payload["round"],
            classification=ReviewClassification(payload["classification"]),
            text=payload["text"],
            replies=tuple(ReviewReply(**reply) for reply in payload["replies"]),
            decision=(
                ReviewDecision(
                    ReviewOutcome(decision["outcome"]),
                    decision["actor_id"],
                    decision["actor_name"],
                    decision["round"],
                )
                if decision is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class ReviewProgress:
    holder: ReviewMember
    round: int
    max_rounds: int
    draft: str
    threads: tuple[ReviewThread, ...] = ()
    failures: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "holder": asdict(self.holder),
            "round": self.round,
            "max_rounds": self.max_rounds,
            "draft": self.draft,
            "threads": [thread.to_dict() for thread in self.threads],
            "failures": list(self.failures),
        }


@dataclass(frozen=True, slots=True)
class ReviewRevision:
    draft: str
    replies: dict[str, str]


def _nonblank(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewValidationError("Review text must be nonblank")
    return value


def _rows(response: object, keys: set[str]) -> list[dict]:
    if not isinstance(response, list) or any(
        not isinstance(item, dict) or item.keys() != keys for item in response
    ):
        raise ReviewValidationError("Review response contains malformed records")
    return response


def validate_review_comments(
    response: object,
    *,
    reviewer: ReviewMember,
    round_number: int,
    new_id: Callable[[], str],
) -> tuple[ReviewThread, ...]:
    comments = []
    for item in _rows(response, {"classification", "text"}):
        try:
            classification = ReviewClassification(item["classification"])
        except ValueError as exc:
            raise ReviewValidationError("invalid Review comment classification") from exc
        comments.append((classification, _nonblank(item["text"])))
    return tuple(
        ReviewThread(new_id(), reviewer, round_number, classification, text)
        for classification, text in comments
    )


def _by_comment_id(
    response: object, value_key: str, assigned: Iterable[ReviewThread]
) -> dict[str, object]:
    rows = _rows(response, {"comment_id", value_key})
    expected = {thread.id for thread in assigned}
    mapped: dict[str, object] = {}
    for item in rows:
        comment_id = item["comment_id"]
        if not isinstance(comment_id, str) or comment_id in mapped or comment_id not in expected:
            raise ReviewValidationError("unexpected or duplicate Review comment ID")
        mapped[comment_id] = item[value_key]
    if mapped.keys() != expected:
        raise ReviewValidationError("Review response is missing assigned comment IDs")
    return mapped


def validate_review_revision(response: object, assigned: Iterable[ReviewThread]) -> ReviewRevision:
    if not isinstance(response, dict) or response.keys() != {"draft", "replies"}:
        raise ReviewValidationError("revision requires a draft and replies")
    draft = _nonblank(response["draft"])
    replies = {
        comment_id: _nonblank(value)
        for comment_id, value in _by_comment_id(response["replies"], "text", assigned).items()
    }
    return ReviewRevision(draft, replies)


def validate_review_decisions(
    response: object, *, reviewer: ReviewMember, assigned: tuple[ReviewThread, ...]
) -> frozenset[str]:
    if any(
        not thread.is_open_blocker or thread.author.membership_id != reviewer.membership_id
        for thread in assigned
    ):
        raise ReviewValidationError("only the author membership can decide assigned open blockers")
    decisions = _by_comment_id(response, "decision", assigned)
    if any(value not in ("close", "keep") for value in decisions.values()):
        raise ReviewValidationError("invalid Review blocker decision")
    return frozenset(comment_id for comment_id, value in decisions.items() if value == "close")


def require_review_submission(successful_reviewers: int) -> None:
    if successful_reviewers < 1:
        raise ReviewValidationError("no reviewer submitted valid comments in this round")


def build_review_result(
    progress: ReviewProgress, *, result_id: str, card_id: str, launch_id: str, created_at: str
) -> dict:
    return {
        "id": result_id,
        "card_id": card_id,
        "launch_id": launch_id,
        "created_at": created_at,
        "kind": "review",
        "options": [],
        "failures": list(progress.failures),
        "unscored_option_ids": [],
        "review": {
            "holder": asdict(progress.holder),
            "rounds": progress.round,
            "draft": _nonblank(progress.draft),
            "threads": [thread.to_dict() for thread in progress.threads],
            "open_disagreement_ids": [
                thread.id for thread in progress.threads if thread.is_open_blocker
            ],
            "accepted_risk_ids": [
                thread.id
                for thread in progress.threads
                if thread.decision is not None
                and thread.decision.outcome is ReviewOutcome.ACCEPTED_RISK
            ],
        },
    }
