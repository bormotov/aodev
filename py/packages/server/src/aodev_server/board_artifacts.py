"""Artifact validation, archival reconciliation and board read projections."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date
from typing import Any

from aodev_core.board_artifacts import (
    ArtifactInput,
    ArtifactMove,
    ArtifactReconciliation,
    ArtifactRemovalPreview,
    ArtifactStatus,
    BoardArtifact,
    BoardArtifactStore,
    OpenSpecReference,
    PreparedArtifact,
)
from aodev_core.domain import Project
from aodev_core.errors import ProjectNotFound
from aodev_core.kanban import BoardUnavailable, ProjectBoard
from aodev_core.openspec import OpenSpecProbe
from aodev_core.task_session_links import TaskLinkSource

from aodev_server.openspec import (
    OpenSpecArchiveOccurrence,
    OpenSpecChangeNotFound,
    OpenSpecError,
    OpenSpecReader,
    OpenSpecSectionAmbiguous,
    OpenSpecUnavailable,
    eligible_openspec,
)


@dataclass(frozen=True, slots=True)
class ResolvedArtifact:
    link: BoardArtifact
    status: ArtifactStatus = ArtifactStatus.UNAVAILABLE
    change_identified: bool = False
    section_heading: str | None = None

    def payload(self, allows_origin: Callable[[TaskLinkSource], bool]) -> dict:
        reference = {
            key: value for key, value in asdict(self.link.reference).items() if value is not None
        }
        payload: dict[str, Any] = {
            "id": self.link.id,
            "kind": "openspec",
            "reference": reference,
            "created_at": self.link.created_at.isoformat().replace("+00:00", "Z"),
            "status": self.status.value,
        }
        created = self.link.prepared.change_created
        reason = self.link.prepared.requested.reason
        origin = self.link.visible_origin(allows_origin)
        if created is not None:
            payload["change_created"] = created.isoformat()
        if reason is not None:
            payload["reason"] = reason
        if self.section_heading is not None:
            payload["section_heading"] = self.section_heading
        if origin is not None:
            payload["origin_session_id"] = origin.session_id
            if origin.message_id is not None:
                payload["origin_message_id"] = origin.message_id
        return payload


def _resolve(reader: OpenSpecReader, reference: OpenSpecReference) -> dict:
    return reader.resolve_reference(
        reference.change,
        archived=reference.archived,
        artifact=reference.artifact,
        capability=reference.capability,
        section=reference.section,
    )


def _prepare(
    reader: OpenSpecReader, project_id: str, inputs: tuple[ArtifactInput, ...]
) -> tuple[PreparedArtifact, ...]:
    resolutions: dict[OpenSpecReference, dict] = {}
    baselines: dict[str, tuple[str, ...]] = {}
    result = []
    for item in inputs:
        reference = item.reference
        if not reference.archived and reference.change not in baselines:
            baselines[reference.change] = tuple(
                occurrence.name for occurrence in reader.archive_occurrences(reference.change)
            )
        if reference not in resolutions:
            resolutions[reference] = _resolve(reader, reference)
        resolution = resolutions[reference]
        result.append(
            PreparedArtifact(
                project_id,
                item,
                resolution["created"],
                baselines.get(reference.change, ()) if not reference.archived else (),
            )
        )
    return tuple(result)


def _date_agrees(expected: date | None, actual: date | None) -> bool:
    return expected is None or actual is None or expected == actual


def _locate_current(
    link: BoardArtifact,
    current: dict | None,
    candidates: tuple[OpenSpecArchiveOccurrence, ...],
) -> tuple[OpenSpecReference | None, ArtifactStatus]:
    prepared = link.prepared
    day = link.created_at.astimezone(UTC).date()
    possible = [
        entry
        for entry in candidates
        if entry.name not in prepared.archive_baseline
        and _date_agrees(prepared.change_created, entry.created)
        and (entry.archived_on is None or entry.archived_on >= day)
    ]
    current_matches = current is not None and _date_agrees(
        prepared.change_created, current["created"]
    )
    if len(possible) > 1 or (possible and current_matches):
        return None, ArtifactStatus.AMBIGUOUS
    if possible:
        return replace(
            link.reference, change=possible[0].name, archived=True
        ), ArtifactStatus.AVAILABLE
    if current_matches:
        return link.reference, ArtifactStatus.AVAILABLE
    return None, ArtifactStatus.UNAVAILABLE


def _scan(
    reader: OpenSpecReader, links: tuple[BoardArtifact, ...]
) -> tuple[tuple[ResolvedArtifact, ...], tuple[ArtifactMove, ...]]:
    changes: dict[tuple[bool, str], dict | None] = {}
    candidates: dict[str, tuple[OpenSpecArchiveOccurrence, ...]] = {}
    status_by_reference: dict[OpenSpecReference, tuple[ArtifactStatus, str | None]] = {}
    output: list[ResolvedArtifact] = []
    moves: list[ArtifactMove] = []

    def resolve_change(reference: OpenSpecReference) -> dict | None:
        key = (reference.archived, reference.change)
        if key not in changes:
            try:
                changes[key] = reader.resolve_reference(
                    reference.change, archived=reference.archived
                )
            except OpenSpecChangeNotFound:
                changes[key] = None
        return changes[key]

    for link in links:
        reference = link.reference
        try:
            if not reference.archived:
                if reference.change not in candidates:
                    candidates[reference.change] = reader.archive_occurrences(reference.change)
                destination, status = _locate_current(
                    link, resolve_change(reference), candidates[reference.change]
                )
                if destination is None:
                    output.append(ResolvedArtifact(link, status))
                    continue
                if destination != reference:
                    archived_change = resolve_change(destination)
                    if archived_change is not None and _date_agrees(
                        link.prepared.change_created, archived_change["created"]
                    ):
                        moves.append(ArtifactMove(link, destination.change))
                    output.append(ResolvedArtifact(link))
                    continue
            identity = resolve_change(reference)
            if identity is None or (
                reference.archived
                and not _date_agrees(link.prepared.change_created, identity["created"])
            ):
                output.append(ResolvedArtifact(link))
                continue
            if reference not in status_by_reference:
                try:
                    section = _resolve(reader, reference).get("section")
                except OpenSpecSectionAmbiguous:
                    status_by_reference[reference] = (ArtifactStatus.AMBIGUOUS, None)
                except OpenSpecError:
                    status_by_reference[reference] = (ArtifactStatus.UNAVAILABLE, None)
                else:
                    status_by_reference[reference] = (
                        ArtifactStatus.AVAILABLE,
                        section["heading"] if section else None,
                    )
            status, heading = status_by_reference[reference]
            output.append(ResolvedArtifact(link, status, True, heading))
        except (OpenSpecUnavailable, OSError):
            output.append(ResolvedArtifact(link))
    return tuple(output), tuple(moves)


class BoardArtifactReader:
    def __init__(self, store: BoardArtifactStore, probe: OpenSpecProbe) -> None:
        self._store = store
        self._probe = probe

    async def open(self, project: Project) -> OpenSpecReader:
        root, _ = await eligible_openspec(project, self._probe)
        return OpenSpecReader(root)

    async def prepare(
        self, project: Project, inputs: tuple[ArtifactInput, ...]
    ) -> tuple[PreparedArtifact, ...]:
        if not inputs:
            return ()
        reader = await self.open(project)
        prepared = await asyncio.to_thread(_prepare, reader, project.id, inputs)
        await self.read(project, reader=reader)
        return prepared

    async def read(
        self, project: Project, *, reader: OpenSpecReader | None = None
    ) -> tuple[ResolvedArtifact, ...]:
        projected, moves, reader = await self._scan_current(project, reader)
        if moves:
            assert project.directory is not None and reader is not None
            scope = (project.workspace_id, project.id)
            await self._store.reconcile_board_artifacts(*scope, moves, directory=project.directory)
            links = await self._store.list_board_artifacts(*scope)
            projected, _ = await asyncio.to_thread(_scan, reader, links)
        return projected

    async def plan_reconciliation(self, project: Project) -> ArtifactReconciliation | None:
        _, moves, _ = await self._scan_current(project, None)
        if moves and project.directory is not None:
            return ArtifactReconciliation(project.directory, moves)
        return None

    async def _scan_current(
        self, project: Project, reader: OpenSpecReader | None
    ) -> tuple[tuple[ResolvedArtifact, ...], tuple[ArtifactMove, ...], OpenSpecReader | None]:
        scope = (project.workspace_id, project.id)
        links = await self._store.list_board_artifacts(*scope)
        if not links:
            return (), (), reader
        try:
            reader = reader or await self.open(project)
        except OpenSpecError:
            return tuple(ResolvedArtifact(link) for link in links), (), None
        projected, moves = await asyncio.to_thread(_scan, reader, links)
        return projected, moves, reader

    async def reverse(self, project: Project, change: str, *, archived: bool) -> list[dict]:
        reader = await self.open(project)
        await asyncio.to_thread(reader.resolve_reference, change, archived=archived)
        await self.read(project, reader=reader)
        board, links = await self._store.get_board_artifact_snapshot(
            project.workspace_id, project.id, change, archived=archived
        )
        resolved, _ = await asyncio.to_thread(_scan, reader, links)
        return linked_tasks(board, resolved)

    async def observe(self, project: Project) -> None:
        if project.board_enabled:
            try:
                await self.read(project)
            except (BoardUnavailable, ProjectNotFound):
                # The board switch may change after the observer reads the project.
                return


def linked_tasks(board: ProjectBoard, links: tuple[ResolvedArtifact, ...]) -> list[dict]:
    matches: dict[str, set[str | None]] = defaultdict(set)
    for item in links:
        link = item.link
        if item.change_identified:
            matches[link.card_id].add(link.result_id)
    output = []
    for card in board.cards:
        if (owners := matches.get(card.id)) is None:
            continue
        result_ids = sorted(owner for owner in owners if owner is not None)
        roles = (["input"] if None in owners else []) + (["result"] if result_ids else [])
        output.append(
            {
                "card_id": card.id,
                "title": card.title,
                "column_id": card.column_id,
                "roles": roles,
                "result_ids": result_ids,
            }
        )
    return output


def artifact_preview_payload(preview: ArtifactRemovalPreview) -> dict:
    return {
        "kind": "board_artifact",
        "operation": "remove",
        "preview_id": preview.preview_id,
        "project_id": preview.link.project_id,
        "project_name": preview.project_name,
        "agent_id": preview.agent_id,
        "agent_name": preview.agent_name,
        "card": asdict(preview.card),
        "card_revision": preview.card_revision,
        "reason": preview.reason,
        "artifact": ResolvedArtifact(
            preview.link,
            preview.status,
            section_heading=preview.section_heading,
        ).payload(lambda _: False),
    }
