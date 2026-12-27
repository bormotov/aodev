"""SQLite snapshot encoding for Debate records."""

from dataclasses import asdict
from typing import Any

from aodev_core.debate import (
    DebateAnswer,
    DebateExchange,
    DebateExchangeKind,
    DebateIdea,
    DebateIdeaStatus,
    DebateInput,
    DebateObjection,
    DebateObjectionStatus,
    DebateProgress,
    DebateQuestion,
    DebateRevision,
    DebateWithdrawal,
    build_debate_result,
)
from aodev_core.review import ReviewMember


def _idea_record(idea: DebateIdea) -> dict[str, Any]:
    data = asdict(idea)
    if idea.withdrawal is None:
        del data["withdrawal"]
    return data


def _idea(data: dict[str, Any]) -> DebateIdea:
    return DebateIdea(
        **{
            **data,
            "author": ReviewMember(**data["author"]),
            "status": DebateIdeaStatus(data["status"]),
            "revisions": tuple(
                DebateRevision(**{**item, "author": ReviewMember(**item["author"])})
                for item in data["revisions"]
            ),
            "withdrawal": DebateWithdrawal(**data["withdrawal"])
            if data.get("withdrawal")
            else None,
        }
    )


def _objection(data: dict[str, Any]) -> DebateObjection:
    return DebateObjection(
        **{
            **data,
            "critic": ReviewMember(**data["critic"]),
            "status": DebateObjectionStatus(data["status"]),
            "exchanges": tuple(
                DebateExchange(
                    **{
                        **item,
                        "actor": ReviewMember(**item["actor"]),
                        "kind": DebateExchangeKind(item["kind"]),
                    }
                )
                for item in data["exchanges"]
            ),
        }
    )


def _input(data: dict[str, Any]) -> DebateInput:
    return DebateInput(
        data["round"],
        data["actor_id"],
        data["actor_name"],
        tuple(data["constraints"]),
        tuple(
            DebateQuestion(
                question["id"],
                question["text"],
                tuple(
                    DebateAnswer(ReviewMember(**item["author"]), item["text"])
                    for item in question["answers"]
                ),
            )
            for question in data["questions"]
        ),
    )


def decode_debate_progress(data: dict[str, Any]) -> DebateProgress:
    return DebateProgress(
        data["round"],
        data["max_rounds"],
        tuple(map(_idea, data["ideas"])),
        tuple(map(_objection, data["objections"])),
        tuple(map(_input, data["user_input"])),
        tuple(data["failures"]),
    )


def encode_debate_result(
    progress: DebateProgress, result_id: str, card_id: str, launch_id: str, created_at: str
) -> dict[str, Any]:
    result = build_debate_result(progress)
    return {
        "id": result_id,
        "card_id": card_id,
        "launch_id": launch_id,
        "created_at": created_at,
        "kind": "debate",
        "options": [],
        "unscored_option_ids": [],
        "failures": list(progress.failures),
        "debate": {
            **asdict(result),
            "survivors": [_idea_record(idea) for idea in result.survivors],
            "withdrawals": [_idea_record(idea) for idea in result.withdrawals],
        },
    }
