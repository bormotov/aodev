"""Immutable result records owned by a project board card."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from aodev_core.domain import Author, Page, Turn
from aodev_core.kanban import (
    BoardAssignment,
    BoardCard,
    BoardRequestedSkill,
    BoardTaskType,
    BoardWork,
    BoardWorker,
    BoardWorkOutcome,
    BoardWorkStartReceipt,
)

if TYPE_CHECKING:
    from aodev_core.board_artifacts import (
        ArtifactBatch,
        ArtifactReconciliation,
        BoardArtifact,
        BoardWorkArtifact,
    )
    from aodev_core.task_session_links import TaskLinkSource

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
    outcome: BoardWorkOutcome = BoardWorkOutcome.COMPLETED
    worker: BoardWorker | None = None
    sequence: int | None = None
    requested_skill: BoardRequestedSkill | None = None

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
        if self.sequence is not None and self.sequence < 1:
            raise ValueError("result sequence must be positive")
        if self.worker is not None:
            if self.summary is None:
                raise ValueError("worker results require a summary")
            object.__setattr__(self, "summary", self.summary.strip())
            expected_source = (
                BoardResultSource(self.worker.launch_id, self.worker.session_id)
                if self.worker.launch_id and self.worker.session_id
                else None
            )
            if self.source != expected_source:
                raise ValueError("result launch must match the worker")
        if self.outcome != BoardWorkOutcome.COMPLETED and (
            self.kind != "text" or self.document_json is not None or self.worker is None
        ):
            raise ValueError("non-success outcomes require a worker and text-only result")

    @property
    def is_published_document(self) -> bool:
        return self.outcome == BoardWorkOutcome.COMPLETED and self.kind in SCENARIO_RESULT_KINDS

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
        summary: str | None = None,
        worker: BoardWorker | None = None,
        sequence: int | None = None,
    ) -> BoardResult:
        """Map a new scenario document using the accepted launch's identity."""
        result = cls(
            id,
            project_id,
            card_id,
            created_at,
            kind,
            summary=summary,
            document_json=document_json,
            source=source,
            worker=worker,
            sequence=sequence,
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


@dataclass(frozen=True, slots=True)
class BoardResultPreview:
    """A bounded read-only projection of one terminal result."""

    id: str
    created_at: str
    outcome: BoardWorkOutcome
    summary_excerpt: str | None = None
    author: Author | None = None
    worker: BoardWorker | None = None

    @classmethod
    def from_result(cls, result: BoardResult, *, limit: int = 120) -> BoardResultPreview:
        excerpt = None if result.summary is None else result.summary[:limit]
        return cls(
            result.id,
            result.created_at,
            result.outcome,
            excerpt,
            result.author,
            result.worker,
        )


@dataclass(frozen=True, slots=True)
class BoardCollectionPreview:
    """Bounded result and output windows for one card."""

    recent_results: tuple[BoardResultPreview, ...] = ()
    output_artifact_count: int = 0
    recent_outputs: tuple[BoardArtifact, ...] = ()

    def __post_init__(self) -> None:
        if len(self.recent_results) > 3 or len(self.recent_outputs) > 3:
            raise ValueError("collection previews are bounded to three entries")
        if self.output_artifact_count < len(self.recent_outputs):
            raise ValueError("output count cannot be smaller than its preview")


@dataclass(frozen=True, slots=True)
class BoardWorkFinishReceipt:
    card: BoardCard
    result: BoardResult


@dataclass(frozen=True, slots=True)
class BoardWorkResultPage(Page[BoardResult]):
    artifacts: tuple[BoardWorkArtifact, ...] = ()


@runtime_checkable
class BoardWorkStore(Protocol):
    async def start_board_work(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        actor: Author,
        request_id: str,
        *,
        source: TaskLinkSource | None = None,
        participant_id: str | None = None,
        turn_id: str | None = None,
        agent_name: str | None = None,
        reconciliation: ArtifactReconciliation | None = None,
    ) -> BoardWorkStartReceipt: ...

    async def finish_board_work(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        worker_id: str,
        actor: Author,
        request_id: str,
        summary: str,
        *,
        artifacts: ArtifactBatch = (),
        source: TaskLinkSource | None = None,
    ) -> BoardWorkFinishReceipt: ...

    async def get_turn_board_work(self, turn: Turn) -> tuple[BoardWork, ...]: ...

    async def list_board_assignments(
        self,
        workspace_id: str,
        project_id: str,
        session_id: str,
        agent_id: str,
        participant_id: str | None,
    ) -> tuple[BoardAssignment, ...]: ...

    async def list_board_work_results(
        self,
        session_id: str,
        worker_id: str,
        *,
        after: int | None = None,
        limit: int = 50,
        newest: bool = False,
        board_scope: tuple[str, str] | None = None,
    ) -> BoardWorkResultPage: ...

    async def list_card_results(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        *,
        limit: int = 50,
        before: int | None = None,
    ) -> Page[BoardResult]: ...

    async def list_board_previews(
        self,
        workspace_id: str,
        project_id: str,
        *,
        card_ids: tuple[str, ...] | None = None,
    ) -> dict[str, BoardCollectionPreview]: ...
