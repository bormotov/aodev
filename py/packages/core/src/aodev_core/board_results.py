"""Immutable result records owned by a project board card."""

from __future__ import annotations

import json
from dataclasses import dataclass

from aodev_core.domain import Author
from aodev_core.kanban import BoardTaskType

SCENARIO_RESULT_KINDS = (BoardTaskType.IDEAS, BoardTaskType.REVIEW, BoardTaskType.DEBATE)


@dataclass(frozen=True, slots=True)
class BoardResultSource:
    """The accepted launch and its historical session reference."""

    launch_id: str
    session_id: str

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, str) or not value.strip()
            for value in (self.launch_id, self.session_id)
        ):
            raise ValueError("board result source requires a launch and session ID")


@dataclass(frozen=True, slots=True)
class BoardResult:
    id: str
    project_id: str
    card_id: str
    created_at: str
    kind: str
    author: Author | None = None
    summary: str | None = None
    document_json: str | None = None
    source: BoardResultSource | None = None

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, str) or not value.strip()
            for value in (self.id, self.project_id, self.card_id, self.created_at, self.kind)
        ):
            raise ValueError("board result requires identity, ownership, creation time and kind")
        if self.source is not None and not isinstance(self.source, BoardResultSource):
            raise ValueError("board result source must identify the launch and session")
        if self.author is not None and not isinstance(self.author, Author):
            raise ValueError("board result author must be an Author")
        if self.summary is not None and (
            not isinstance(self.summary, str) or not self.summary.strip()
        ):
            raise ValueError("board result summary must be nonblank")
        if self.document_json is not None:
            if not isinstance(self.document_json, str):
                raise ValueError("board result document must be serialized JSON text")
            try:
                document = json.loads(self.document_json)
            except json.JSONDecodeError as exc:
                raise ValueError("board result document must be valid JSON") from exc
            if not isinstance(document, dict) or not document:
                raise ValueError("board result document must be a nonempty object")
        elif self.summary is None:
            raise ValueError("board result requires a document or summary")
        if self.kind in SCENARIO_RESULT_KINDS and (
            self.document_json is None or self.source is None
        ):
            raise ValueError("scenario result requires a document and launch source")

    @classmethod
    def from_scenario(
        cls,
        *,
        id: str,
        project_id: str,
        card_id: str,
        created_at: str,
        kind: BoardTaskType,
        source: BoardResultSource,
        document_json: str,
    ) -> BoardResult:
        """Map a new scenario document using the accepted launch's identity."""
        result = cls(
            id, project_id, card_id, created_at, kind, document_json=document_json, source=source
        )
        if kind not in SCENARIO_RESULT_KINDS:
            raise ValueError("board result kind is not a scenario")
        document = json.loads(document_json)
        if document.get("kind", BoardTaskType.IDEAS) != kind:
            raise ValueError("board result document kind does not match the launch")
        identity = {
            "id": id,
            "card_id": card_id,
            "launch_id": source.launch_id,
            "created_at": created_at,
        }
        if any(document.get(key, value) != value for key, value in identity.items()):
            raise ValueError("board result document scope does not match the publication")
        return result
