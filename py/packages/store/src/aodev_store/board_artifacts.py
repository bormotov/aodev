"""Artifact association indexes and session SQLite serialization."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict
from datetime import date, datetime

from aodev_core.board_artifacts import (
    ArtifactBatch,
    ArtifactInput,
    ArtifactRemovalPreview,
    ArtifactStatus,
    BoardArtifact,
    OpenSpecReference,
    PreparedArtifact,
    artifact_requests,
)
from aodev_core.board_relations import CardReference
from aodev_core.domain import Author
from aodev_core.task_session_links import TaskLinkSource


class MemoryArtifactIndex:
    def __init__(self) -> None:
        self.links: dict[str, BoardArtifact] = {}
        self.by_owner: dict[tuple[str, str | None], set[str]] = defaultdict(set)
        self.by_change: dict[tuple[bool, str], set[str]] = defaultdict(set)
        self.attach_receipts: dict[tuple[str, str], tuple[ArtifactInput, BoardArtifact]] = {}

    def insert(self, link: BoardArtifact) -> None:
        self.links[link.id] = link
        self.by_owner[link.card_id, link.result_id].add(link.id)
        self.by_change[link.reference.archived, link.reference.change].add(link.id)

    def remove(self, link: BoardArtifact) -> None:
        del self.links[link.id]
        for index, key in (
            (self.by_owner, (link.card_id, link.result_id)),
            (self.by_change, (link.reference.archived, link.reference.change)),
        ):
            index[key].remove(link.id)
            if not index[key]:
                del index[key]


def encode_artifact(link: BoardArtifact) -> str:
    return json.dumps(asdict(link), default=lambda value: value.isoformat())


def read_artifact(payload: str) -> BoardArtifact:
    data = json.loads(payload)
    prepared = data.pop("prepared")
    requested = prepared.pop("requested")
    requested["reference"] = OpenSpecReference(**requested["reference"])
    prepared["requested"] = ArtifactInput(**requested)
    if prepared["change_created"] is not None:
        prepared["change_created"] = date.fromisoformat(prepared["change_created"])
    prepared["archive_baseline"] = tuple(prepared["archive_baseline"])
    data["prepared"] = PreparedArtifact(**prepared)
    data["reference"] = OpenSpecReference(**data["reference"])
    data["created_at"] = datetime.fromisoformat(data["created_at"])
    if data["origin"] is not None:
        data["origin"] = TaskLinkSource(**data["origin"])
    return BoardArtifact(**data)


def requested_artifacts(artifacts: ArtifactBatch) -> list[dict]:
    return [asdict(item) for item in artifact_requests(artifacts)]


def verify_attach_replay(
    link: BoardArtifact, original: ArtifactInput, card_id: str, requested: ArtifactInput
) -> BoardArtifact:
    if link.card_id != card_id or original != requested:
        raise ValueError("attachment call already used with different input")
    return link


def encode_artifact_preview(preview: ArtifactRemovalPreview) -> str:
    return json.dumps(asdict(preview), default=lambda value: value.isoformat())


def read_artifact_preview(payload: str) -> ArtifactRemovalPreview:
    data = json.loads(payload)
    data["card"] = CardReference(**data["card"])
    data["reviewer"] = Author(**data["reviewer"])
    data["link"] = read_artifact(json.dumps(data["link"]))
    data["status"] = ArtifactStatus(data["status"])
    return ArtifactRemovalPreview(**data)
