"""Serialization of board work and replay receipts in the session database."""

from aodev_core.board_artifacts import BoardWorkArtifact, OpenSpecReference
from aodev_core.board_relations import BoardWorkRelation, RelationDirection, RelationKind
from aodev_core.board_results import BoardResult, BoardResultSource
from aodev_core.domain import Author, SessionParticipant
from aodev_core.kanban import (
    BoardCard,
    BoardRequestedSkill,
    BoardTaskType,
    BoardWork,
    BoardWorker,
    BoardWorkerMember,
    BoardWorkerOrigin,
    BoardWorkOutcome,
    BoardWorkSnapshot,
)


def read_worker(data: dict) -> BoardWorker:
    return BoardWorker(
        **{
            **data,
            "origin": BoardWorkerOrigin(data["origin"]),
            "actor": Author(**data["actor"]) if data.get("actor") else None,
            "roster": tuple(BoardWorkerMember(**item) for item in data.get("roster", ())),
        }
    )


def read_card(data: dict) -> BoardCard:
    return BoardCard(
        **{
            **data,
            "taker": Author(**data["taker"]) if data.get("taker") else None,
            "task_type": BoardTaskType(data["task_type"]),
            "active_workers": tuple(read_worker(item) for item in data.get("active_workers", ())),
        }
    )


def read_work_artifacts(data: list[dict]) -> tuple[BoardWorkArtifact, ...]:
    return tuple(
        BoardWorkArtifact(
            item["id"], item["result_id"], OpenSpecReference(**item["reference"]), item["reason"]
        )
        for item in data
    )


def read_snapshot(data: dict) -> BoardWorkSnapshot:
    return BoardWorkSnapshot(
        data["title"],
        data["description"],
        data["result_ceiling"],
        tuple(
            BoardWorkRelation(
                entry["id"],
                RelationKind(entry["kind"]),
                RelationDirection(entry["direction"]),
                entry["peer_id"],
                entry["reason"],
                entry.get("source_worker_id"),
                entry.get("source_result_id"),
            )
            for entry in data.get("relations", ())
        ),
        read_work_artifacts(data.get("artifacts", [])),
    )


def read_work(data: dict) -> BoardWork:
    return BoardWork(
        **{
            **data,
            "worker": read_worker(data["worker"]),
            "snapshot": read_snapshot(data["snapshot"]),
        }
    )


def read_result(data: dict) -> BoardResult:
    return BoardResult(
        **{
            **data,
            "outcome": BoardWorkOutcome(data["outcome"]),
            "author": Author(**data["author"]) if data.get("author") else None,
            "source": BoardResultSource(**data["source"]) if data.get("source") else None,
            "requested_skill": (
                BoardRequestedSkill(**data["requested_skill"])
                if data.get("requested_skill")
                else None
            ),
            "worker": read_worker(data["worker"]) if data.get("worker") else None,
        }
    )


def worker_roster(
    participants: tuple[SessionParticipant, ...], selected: tuple[str, ...] = ()
) -> tuple[BoardWorkerMember, ...]:
    members = {
        participant.id: BoardWorkerMember(
            participant.id, participant.agent_id, participant.display_name or participant.agent_id
        )
        for participant in participants
        if participant.kind == "agent" and participant.agent_id is not None
    }
    return tuple(members[member_id] for member_id in (selected or tuple(members)))
