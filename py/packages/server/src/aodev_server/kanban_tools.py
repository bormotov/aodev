"""Agent tools bound to the durable project membership of a turn."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

from aodev_core.authors import agent_author
from aodev_core.board_artifacts import (
    ArtifactInput,
    ArtifactPreparationRequired,
    ArtifactRemovalPreview,
    ArtifactStatus,
    BoardArtifactStore,
    OpenSpecReference,
)
from aodev_core.board_edits import BoardCardEdit, BoardEditPreview, BoardEditStore
from aodev_core.board_relations import (
    BoardDependencyBlocked,
    BoardDependencyCycle,
    BoardRelationStore,
    CardReference,
    RelationAddition,
    RelationChange,
    RelationInput,
    RelationKind,
    RelationRemoval,
    RelationReview,
)
from aodev_core.board_results import BoardWorkStore
from aodev_core.domain import (
    AssistantMessage,
    Author,
    Project,
    Session,
    ToolCall,
    ToolMode,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import ProjectNotFound, SessionNotFound, ToolArgumentError
from aodev_core.kanban import (
    BoardCard,
    BoardCardNotFound,
    BoardCreationConflict,
    BoardMoveConflict,
    BoardTakeAssignmentConflict,
    BoardTaskType,
    BoardUnavailable,
    BoardWorker,
    BoardWorkerConflict,
    BoardWorkRequestConflict,
    ProjectBoard,
    ProjectBoardRunStore,
    ProjectBoardStore,
    board_agent_membership,
)
from aodev_core.protocols import AgentStore, ProjectStore, SessionStore, Tool
from aodev_core.task_session_links import (
    TaskChatProjectMismatch,
    TaskLinkSource,
    TaskSessionLinkStore,
    board_tool_session_references,
)
from aodev_core.tool_approvals import ArtifactApprovalStore
from aodev_store import SqliteSessionStore

from aodev_server.board_artifacts import BoardArtifactReader, ResolvedArtifact
from aodev_server.board_relations_view import blocked_payload, card_relations, cycle_payload
from aodev_server.board_work_context import (
    snapshot_artifact_payload,
    snapshot_result_reference,
    task_result_reference,
    worker_responsibility,
)
from aodev_server.openspec import OpenSpecError
from aodev_server.tools import checked_arguments

INSPECT = "project_board_inspect"
ADD = "project_board_add"
TAKE = "project_board_take"
FINISH = "project_board_finish"
UPDATE = "project_board_update"
LINK = "project_board_link"
UNLINK = "project_board_unlink"
ATTACH = "project_board_attach"
DETACH = "project_board_detach"

BOARD_GUIDES = {
    "working-with-project-board": INSPECT,
    "adding-project-board-card": ADD,
    "editing-project-board-card": UPDATE,
    "taking-project-board-card": TAKE,
    "finishing-project-board-card": FINISH,
}

RELATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": [kind.value for kind in RelationKind]},
        "target_card_id": {"type": "string", "minLength": 1},
        "reason": {"type": "string", "minLength": 1},
        "source_result_id": {"type": "string", "minLength": 1},
        "source_worker_id": {"type": "string", "minLength": 1},
    },
    "required": ["kind", "target_card_id", "reason"],
    "additionalProperties": False,
}


ARTIFACT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"const": "openspec"},
        "reason": {"type": "string", "pattern": r"\S"},
        "reference": {
            "type": "object",
            "properties": {
                "change": {"type": "string", "minLength": 1, "maxLength": 128},
                "archived": {"type": "boolean"},
                "artifact": {"enum": ["proposal", "design", "tasks", "specs"]},
                "capability": {"type": "string", "minLength": 1, "maxLength": 128},
                "section": {"type": "string", "pattern": r"\S"},
            },
            "required": ["change", "archived"],
            "additionalProperties": False,
            "allOf": [
                {
                    "if": {"required": [field]},
                    "then": {
                        "required": ["artifact"],
                        "properties": {"artifact": {"const": artifact}},
                    },
                }
                for field, artifact in (("capability", "specs"), ("section", "tasks"))
            ],
        },
    },
    "required": ["kind", "reference"],
    "additionalProperties": False,
}


def artifact_input(value: object) -> ArtifactInput:
    if not isinstance(value, Mapping) or set(value) - {"kind", "reference", "reason"}:
        raise ToolArgumentError("artifact must contain kind, reference and optional reason")
    reference = value.get("reference")
    if value.get("kind") != "openspec" or not isinstance(reference, Mapping):
        raise ToolArgumentError("artifact requires an OpenSpec reference")
    if any(
        field in reference and reference[field] is None
        for field in ("artifact", "section", "capability")
    ):
        raise ToolArgumentError("omit unused reference selectors")
    if "reason" in value and not isinstance(value["reason"], str):
        raise ToolArgumentError("artifact reason must be nonblank text")
    try:
        return ArtifactInput(OpenSpecReference(**reference), value.get("reason"))
    except (TypeError, ValueError):
        raise ToolArgumentError("invalid OpenSpec selectors or reason") from None


def artifact_inputs(arguments: Mapping[str, Any]) -> tuple[ArtifactInput, ...]:
    values = arguments.get("artifacts", [])
    if not isinstance(values, list):
        raise ToolArgumentError("artifacts must be an array")
    return tuple(artifact_input(item) for item in values)


def board_card_payload(card: BoardCard, *, include_work: bool = False) -> dict[str, Any]:
    payload = asdict(card)
    if not include_work:
        payload.pop("active_workers")
        payload.pop("result_count")
    return payload


def board_payload(board: ProjectBoard, *, include_work: bool = False) -> dict[str, Any]:
    return {
        "project_id": board.project_id,
        "columns": [asdict(column) for column in board.columns],
        "cards": [board_card_payload(card, include_work=include_work) for card in board.cards],
        "transitions": [asdict(edge) for edge in board.transitions],
    }


@dataclass(frozen=True, slots=True)
class BoardTool:
    spec: ToolSpec
    operation: Callable[[Mapping[str, Any], ToolCall], Awaitable[dict[str, Any]]]

    async def invoke(self, call: ToolCall) -> ToolResult:
        properties = self.spec.parameters["properties"]
        arguments = checked_arguments(call, *properties)
        for name in self.spec.parameters["required"]:
            value = arguments.get(name)
            if properties[name].get("type") == "object":
                if not isinstance(value, Mapping):
                    raise ToolArgumentError(f"{name} must be an object")
                continue
            if not isinstance(value, str) or not value.strip():
                raise ToolArgumentError(f"{name} must be nonblank text")
        description = arguments.get("description")
        if description is not None and not isinstance(description, str):
            raise ToolArgumentError("description must be text or null")
        try:
            result = await self.operation(arguments, call)
        except (ProjectNotFound, SessionNotFound, BoardUnavailable, TaskChatProjectMismatch):
            raise ToolArgumentError("The session's project board is unavailable.") from None
        except BoardCardNotFound:
            raise ToolArgumentError("Card not found on the session's project board.") from None
        except BoardMoveConflict:
            raise ToolArgumentError(
                "That action is unavailable in the card's current column."
            ) from None
        except BoardWorkerConflict:
            raise ToolArgumentError(
                "The selected worker is unavailable. Inspect the card before choosing a target."
            ) from None
        except BoardWorkRequestConflict:
            raise ToolArgumentError("This call already admitted different task work.") from None
        except OpenSpecError:
            raise ToolArgumentError(
                "The exact OpenSpec target is unavailable or ambiguous."
            ) from None
        except ValueError as exc:
            raise ToolArgumentError(str(exc)) from None
        except BoardCreationConflict:
            raise ToolArgumentError(
                "The creation identifier was already used with different input."
            ) from None
        return ToolResult(call.id, json.dumps(result, ensure_ascii=False))


@dataclass(frozen=True, slots=True)
class BoardRelationTool:
    """A link tool that routes protected changes through an exact review."""

    spec: ToolSpec
    workspace_id: str
    review: Callable[[Mapping[str, Any]], RelationChange | None]
    prepare: Callable[[ToolCall, str], Awaitable[RelationReview]]
    operation: Callable[[Mapping[str, Any], ToolCall], Awaitable[dict[str, Any]]]

    async def invoke(self, call: ToolCall) -> ToolResult:
        properties = self.spec.parameters["properties"]
        arguments = checked_arguments(call, *properties)
        if self.review(arguments) is not None:
            raise ToolArgumentError("This relation change requires an exact user approval.")
        result = await self.operation(arguments, call)
        return ToolResult(call.id, json.dumps(result, ensure_ascii=False))

    def relation_review_required(self, call: ToolCall) -> bool:
        try:
            change = self.review(call.arguments)
        except (ToolArgumentError, ValueError, TypeError):
            return False
        return change is not None

    async def prepare_relation_review(self, call: ToolCall, preview_id: str) -> RelationReview:
        return await self.prepare(call, preview_id)


@dataclass(frozen=True, slots=True)
class BoardArtifactRemovalTool:
    spec: ToolSpec
    prepare: Callable[[ToolCall, str], Awaitable[ArtifactRemovalPreview]]

    async def prepare_artifact_removal(
        self, call: ToolCall, preview_id: str
    ) -> ArtifactRemovalPreview:
        return await self.prepare(call, preview_id)

    async def invoke(self, call: ToolCall) -> ToolResult:
        raise ToolArgumentError("Removing an input requires an exact user approval.")


def relation_input(data: object) -> RelationInput:
    if not isinstance(data, Mapping):
        raise ToolArgumentError("relation must be an object")
    try:
        return RelationInput(**data)
    except TypeError:
        raise ToolArgumentError("relation has unexpected fields") from None
    except ValueError as exc:
        raise ToolArgumentError(str(exc)) from None


def relation_value(link) -> dict[str, Any]:
    return {
        "id": link.id,
        "kind": link.kind.value,
        "subject_id": link.subject_id,
        "object_id": link.object_id,
        "reason": link.reason,
        "created_at": link.created_at,
        **(
            {"source_worker_id": link.source_worker_id} if link.source_worker_id is not None else {}
        ),
        **({"source_result_id": link.source_result_id} if link.source_result_id else {}),
    }


@dataclass(frozen=True, slots=True)
class ProjectBoardUpdateTool:
    spec: ToolSpec
    boards: BoardEditStore
    workspace_id: str
    project_id: str
    project_name: str
    task_types: tuple[BoardTaskType, ...]

    async def prepare_board_edit(self, call: ToolCall, preview_id: str) -> BoardEditPreview:
        edit = BoardCardEdit.from_arguments(call.arguments, self.task_types)
        try:
            card, revision = await self.boards.get_board_card_revision(
                self.workspace_id, self.project_id, edit.card_id
            )
        except (ProjectNotFound, BoardUnavailable):
            raise ToolArgumentError("The session's project board is unavailable.") from None
        except BoardCardNotFound:
            raise ToolArgumentError("Card not found on the session's project board.") from None
        return BoardEditPreview.prepare(
            replace(edit, card_id=card.id),
            card,
            revision,
            preview_id=preview_id,
            project_id=self.project_id,
            project_name=self.project_name,
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        raise ToolArgumentError("This board edit requires an exact user approval.")


def _board_update_tool(
    store: BoardEditStore,
    workspace_id: str,
    project_id: str,
    project_name: str,
    task_types: tuple[BoardTaskType, ...],
) -> ProjectBoardUpdateTool:
    spec = ToolSpec(
        UPDATE,
        "Propose a partial board card edit for the user to review.",
        {
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "minLength": 1},
                "reason": {"type": "string", "minLength": 1},
                "title": {"type": "string", "minLength": 1},
                "description": {"type": ["string", "null"]},
                "task_type": {"type": "string", "enum": [item.value for item in task_types]},
            },
            "required": ["card_id", "reason"],
            "additionalProperties": False,
        },
        reusable_approval_eligible=False,
        requires_approval=True,
    )
    return ProjectBoardUpdateTool(spec, store, workspace_id, project_id, project_name, task_types)


def board_task_types(*, runs: bool, scenarios: bool) -> tuple[BoardTaskType, ...]:
    if scenarios:
        return tuple(BoardTaskType)
    if runs:
        return (
            BoardTaskType.TASK,
            BoardTaskType.BUG,
            BoardTaskType.FEATURE,
            BoardTaskType.IMPROVEMENT,
        )
    return (BoardTaskType.TASK,)


def project_board_tools(
    store: ProjectBoardStore,
    workspace_id: str,
    project_id: str,
    actor: Author,
    *,
    project_name: str = "",
    agent_name: str = "",
    review_user: Author | None = None,
    task_types: tuple[BoardTaskType, ...] | None = None,
    invoking_store: SessionStore | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    participant_id: str | None = None,
    history_enabled: bool = False,
    finish_available: bool = True,
    artifact_reader: BoardArtifactReader | None = None,
) -> tuple[Tool, ...]:
    if task_types is None:
        task_types = board_task_types(
            runs=isinstance(store, ProjectBoardRunStore),
            scenarios=isinstance(store, SqliteSessionStore),
        )

    link_store = (
        store if invoking_store is not None and isinstance(store, TaskSessionLinkStore) else None
    )
    work_store = (
        store
        if history_enabled and link_store is not None and isinstance(store, BoardWorkStore)
        else None
    )
    relation_store = store if isinstance(store, BoardRelationStore) else None
    artifact_store = (
        store
        if (
            artifact_reader is not None
            and work_store is not None
            and isinstance(store, BoardArtifactStore)
            and isinstance(store, ProjectStore)
        )
        else None
    )

    async def current_project() -> Project:
        assert isinstance(store, ProjectStore) and invoking_store is not None
        assert session_id is not None
        if (await invoking_store.get(session_id)).project_id != project_id:
            raise TaskChatProjectMismatch("session is outside the card's project")
        return await store.get_project(project_id, workspace_id=workspace_id)

    async def artifact_data() -> tuple[ResolvedArtifact, ...]:
        assert artifact_reader is not None
        return await artifact_reader.read(await current_project())

    def artifact_payload(links, card_id, result_id=None):
        return [
            item.payload(lambda origin: origin.session_id == session_id)
            for item in links
            if item.link.card_id == card_id and item.link.result_id == result_id
        ]

    async def prepare_artifacts(items):
        assert artifact_reader is not None
        return await artifact_reader.prepare(await current_project(), items)

    async def attach(arguments, call):
        assert artifact_store is not None
        request = artifact_input(arguments["artifact"])
        origin = await source(call)
        address = (workspace_id, project_id, arguments["card_id"])
        try:
            link = await artifact_store.attach_board_artifact(*address, request, origin)
        except ArtifactPreparationRequired:
            (target,) = await prepare_artifacts((request,))
            link = await artifact_store.attach_board_artifact(*address, target, origin)
        return ResolvedArtifact(link, ArtifactStatus.AVAILABLE).payload(
            lambda candidate: candidate.session_id == session_id
        )

    async def prepare_detach(call: ToolCall, preview_id: str) -> ArtifactRemovalPreview:
        assert review_user is not None and isinstance(store, BoardEditStore)
        arguments = checked_arguments(call, "card_id", "artifact_id", "reason")
        card_id, artifact_id, reason = (
            arguments.get(key) for key in ("card_id", "artifact_id", "reason")
        )
        if not all(
            isinstance(value, str) and value.strip() for value in (card_id, artifact_id, reason)
        ):
            raise ToolArgumentError("card_id, artifact_id and reason must be nonblank text")
        try:
            card, revision = await store.get_board_card_revision(workspace_id, project_id, card_id)
            for entry in await artifact_data():
                link = entry.link
                if link.id == artifact_id and link.card_id == card.id and link.result_id is None:
                    return ArtifactRemovalPreview(
                        preview_id,
                        workspace_id,
                        project_name,
                        actor.id,
                        agent_name,
                        review_user,
                        CardReference.from_card(card),
                        revision,
                        link,
                        entry.status,
                        entry.section_heading,
                        reason.strip(),
                    )
        except LookupError:
            pass
        raise ToolArgumentError("The input artifact is unavailable on that card.")

    async def relation_data(ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        if relation_store is None:
            return {}
        graph = await relation_store.get_board_relation_graph(workspace_id, project_id)
        known = {card.id for card in graph.board.cards}
        return {card_id: card_relations(graph, card_id) for card_id in ids if card_id in known}

    async def card_result_by_id(card_id: str, result_id: str):
        assert work_store is not None
        before = None
        while True:
            page = await work_store.list_card_results(
                workspace_id, project_id, card_id, limit=200, before=before
            )
            found = next((result for result in page.items if result.id == result_id), None)
            if found is not None:
                return found
            if page.cursor is None:
                raise ToolArgumentError("result_id is not on this card")
            before = int(page.cursor)

    async def source(call: ToolCall, operation_id: str | None = None) -> TaskLinkSource:
        assert invoking_store is not None and session_id is not None
        session = await invoking_store.get(session_id)
        if session.project_id != project_id:
            raise TaskChatProjectMismatch("session is outside the card's project")
        message_id = next(
            (
                message.id
                for message in reversed(session.messages)
                if isinstance(message, AssistantMessage)
                and (turn_id is None or message.turn_id == turn_id)
                and any(candidate.id == call.id for candidate in message.tool_calls)
            ),
            None,
        )
        return TaskLinkSource(
            session_id,
            operation_id or json.dumps([session_id, message_id or turn_id, call.id]),
            message_id,
        )

    async def acting_membership() -> str | None:
        assert invoking_store is not None and session_id is not None
        session = await invoking_store.get(session_id)
        if session.project_id != project_id:
            raise TaskChatProjectMismatch("session is outside the card's project")
        member = board_agent_membership(session.participants, participant_id, actor.id)
        return member.id if member is not None else None

    def worker_payload(worker: BoardWorker, membership: str | None) -> dict[str, Any]:
        assert session_id is not None
        return {
            **asdict(worker),
            **worker_responsibility(worker, session_id, membership, finish_available),
        }

    def work_card(card: BoardCard, membership: str | None) -> dict[str, Any]:
        result = board_card_payload(card, include_work=work_store is not None)
        if work_store is not None:
            result["active_workers"] = [
                worker_payload(worker, membership) for worker in card.active_workers
            ]
        return result

    async def card_result(card: BoardCard) -> dict[str, Any]:
        result = work_card(card, await acting_membership() if work_store is not None else None)
        if link_store is not None:
            links = await board_tool_session_references(store, [card.id])
            result["linked_sessions"] = links[card.id]
        result.update((await relation_data([card.id])).get(card.id, {}))
        return result

    async def inspect_board(board: ProjectBoard) -> dict[str, Any]:
        payload = board_payload(board, include_work=work_store is not None)
        if work_store is not None:
            membership = await acting_membership()
            payload["cards"] = [work_card(card, membership) for card in board.cards]
        return payload

    async def inspect(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        if work_store is not None and "worker_id" in arguments:
            if arguments.keys() - {"worker_id", "cursor", "limit"}:
                raise ToolArgumentError("worker paging accepts only worker_id, cursor and limit")
            worker_id = arguments["worker_id"]
            cursor = arguments.get("cursor")
            limit = arguments.get("limit", 20)
            if not isinstance(worker_id, str) or not worker_id.strip():
                raise ToolArgumentError("worker_id must be nonblank text")
            if type(limit) is not int or not 1 <= limit <= 50:
                raise ToolArgumentError("limit must be an integer from 1 through 50")
            if cursor is not None:
                prefix = f"{worker_id}:"
                if (
                    not isinstance(cursor, str)
                    or not cursor.startswith(prefix)
                    or not cursor[len(prefix) :].isascii()
                    or not cursor[len(prefix) :].isdecimal()
                    or len(cursor[len(prefix) :]) > 19
                ):
                    raise ToolArgumentError("Use a cursor issued for this worker.")
                after = int(cursor[len(prefix) :])
            else:
                after = None
            assert session_id is not None
            page = await work_store.list_board_work_results(
                session_id,
                worker_id,
                after=after,
                limit=limit,
                board_scope=(workspace_id, project_id),
            )
            return {
                "worker_id": worker_id,
                "items": [
                    snapshot_result_reference(result, page.artifacts) for result in page.items
                ],
                "next_cursor": f"{worker_id}:{page.cursor}" if page.cursor else None,
                **(
                    {"input_artifacts": snapshot_artifact_payload(page.artifacts)}
                    if artifact_store is not None
                    else {}
                ),
            }
        if relation_store is not None or artifact_store is not None:
            card_id = arguments.get("card_id")
            result_id = arguments.get("result_id")
            column_id = arguments.get("column_id")
            ready = arguments.get("ready")
            if arguments.keys() - {"card_id", "result_id", "column_id", "ready"}:
                raise ToolArgumentError("unsupported inspect arguments")
            for name, value in (
                ("card_id", card_id),
                ("result_id", result_id),
                ("column_id", column_id),
            ):
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise ToolArgumentError(f"{name} must be nonblank text")
            if result_id is not None and card_id is None:
                raise ToolArgumentError("result_id requires card_id")
            if card_id is not None and (column_id is not None or ready is not None):
                raise ToolArgumentError("card lookup cannot be combined with board filters")
            if ready is not None and not isinstance(ready, bool):
                raise ToolArgumentError("ready must be a boolean")
            if ready is not None and column_id is None:
                raise ToolArgumentError("ready requires column_id")
            if card_id is not None:
                payload = await card_result(
                    await store.get_board_card(workspace_id, project_id, card_id)
                )
                if artifact_store is not None:
                    artifacts = await artifact_data()
                    payload["input_artifacts"] = artifact_payload(artifacts, card_id)
                if result_id is not None:
                    if work_store is None:
                        raise ToolArgumentError("result lookup requires task history")
                    payload["result"] = task_result_reference(
                        await card_result_by_id(card_id, result_id)
                    )
                    if artifact_store is not None:
                        payload["result"]["output_artifacts"] = artifact_payload(
                            artifacts, card_id, result_id
                        )
                return payload
            board = await store.get_board(workspace_id, project_id)
            payload = await inspect_board(board)
            relations = await relation_data([item["id"] for item in payload["cards"]])
            if link_store is not None:
                linked = await board_tool_session_references(
                    store, [item["id"] for item in payload["cards"]]
                )
            artifacts = await artifact_data() if artifact_store is not None else ()
            for item in payload["cards"]:
                if artifact_store is not None:
                    item["input_artifacts"] = artifact_payload(artifacts, item["id"])
                item.update(relations.get(item["id"], {}))
                if link_store is not None:
                    item["linked_sessions"] = linked[item["id"]]
            if column_id is not None:
                if column_id not in {column.id for column in board.columns}:
                    raise ToolArgumentError("column_id is not on this board")
                payload["cards"] = [
                    item for item in payload["cards"] if item["column_id"] == column_id
                ]
                if ready:
                    payload["cards"] = [item for item in payload["cards"] if not item["blockers"]]
            return payload
        if arguments:
            raise ToolArgumentError("worker_id is required to read a task snapshot page")
        board = await store.get_board(workspace_id, project_id)
        payload = await inspect_board(board)
        if link_store is not None:
            linked = await board_tool_session_references(
                store, [item["id"] for item in payload["cards"]]
            )
            for item in payload["cards"]:
                item["linked_sessions"] = linked[item["id"]]
        return payload

    async def add(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        task_type = arguments.get("task_type", BoardTaskType.TASK)
        if not isinstance(task_type, str) or task_type not in task_types:
            raise ToolArgumentError("task_type must be a supported type")
        requested = arguments.get("relations", ())
        if not isinstance(requested, (list, tuple)):
            raise ToolArgumentError("relations must be an array")
        relations = tuple(relation_input(item) for item in requested)
        if relations and relation_store is None:
            raise ToolArgumentError("relations are unavailable on this board")
        if (
            relations
            and any(
                item.kind == RelationKind.DERIVED_FROM
                and (item.source_result_id or item.source_worker_id)
                for item in relations
            )
            and work_store is None
        ):
            raise ToolArgumentError("provenance selectors require task history")
        source_data = (
            {"source": await source(call, arguments["creation_id"])}
            if link_store is not None
            else {}
        )
        items = artifact_inputs(arguments)
        settings = dict(
            creation_id=arguments["creation_id"],
            title=arguments["title"],
            description=arguments.get("description"),
            task_type=BoardTaskType(task_type),
            relations=relations,
            **source_data,
        )
        try:
            if items:
                try:
                    card = await store.create_board_card(
                        workspace_id, project_id, **settings, artifacts=items
                    )
                except ArtifactPreparationRequired:
                    card = await store.create_board_card(
                        workspace_id,
                        project_id,
                        **settings,
                        artifacts=await prepare_artifacts(items),
                    )
            else:
                card = await store.create_board_card(workspace_id, project_id, **settings)
        except BoardDependencyCycle as exc:
            return cycle_payload(exc)
        return await card_result(card)

    async def take(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        if work_store is not None:
            link = await source(call)
            reconciliation = (
                await artifact_reader.plan_reconciliation(await current_project())
                if artifact_reader is not None and artifact_store is not None
                else None
            )
            try:
                receipt = await work_store.start_board_work(
                    workspace_id,
                    project_id,
                    arguments["card_id"],
                    actor,
                    link.operation_id,
                    source=link,
                    participant_id=participant_id,
                    turn_id=turn_id,
                    agent_name=agent_name or None,
                    reconciliation=reconciliation,
                )
            except BoardDependencyBlocked as exc:
                return blocked_payload(exc)
            except BoardTakeAssignmentConflict as exc:
                membership = await acting_membership()
                return {
                    "status": exc.reason,
                    "card_id": arguments["card_id"],
                    "candidates": [
                        {**worker_payload(worker, membership), "worker_id": worker.id}
                        for worker in exc.candidates
                    ],
                    "message": (
                        "Several assignments match. Clarify which worker is intended before Finish."
                        if exc.reason == "ambiguous_assignment"
                        else "This scenario controls its own completion."
                    ),
                }
            result = await card_result(receipt.card)
            result["worker_id"] = receipt.work.worker.id
            result["reused"] = receipt.reused
            current = await store.get_board_card(workspace_id, project_id, receipt.card.id)
            active_ids = {worker.id for worker in current.active_workers}
            for worker in result["active_workers"]:
                if worker["id"] not in active_ids:
                    worker.update(assigned_to_you=False, can_finish=False)
            result["assignment"] = next(
                worker for worker in result["active_workers"] if worker["id"] == result["worker_id"]
            )
            result["task_context"] = {
                "title": receipt.work.snapshot.title,
                "description": receipt.work.snapshot.description,
                "prior_result_count": receipt.work.snapshot.result_ceiling,
                "relations": [
                    {
                        "id": link.id,
                        "kind": link.kind.value,
                        "direction": link.direction.value,
                        "peer_id": link.peer_id,
                        "reason": link.reason,
                        **(
                            {"source_worker_id": link.source_worker_id}
                            if link.source_worker_id is not None
                            else {}
                        ),
                        **(
                            {"source_result_id": link.source_result_id}
                            if link.source_result_id is not None
                            else {}
                        ),
                    }
                    for link in receipt.work.snapshot.relations
                ],
            }
            if artifact_store is not None:
                links = receipt.work.snapshot.artifacts
                result["task_context"]["input_artifacts"] = snapshot_artifact_payload(links)
                result["task_context"]["prior_output_artifacts"] = [
                    {
                        "result_id": result_id,
                        "output_artifacts": snapshot_artifact_payload(links, result_id),
                    }
                    for result_id in dict.fromkeys(link.result_id for link in links)
                    if result_id is not None
                ]
            return result
        source_data = {"source": await source(call)} if link_store is not None else {}
        card = await store.take_board_card(
            workspace_id, project_id, arguments["card_id"], actor, **source_data
        )
        return await card_result(card)

    async def finish(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        if work_store is not None:
            origin = await source(call)
            address = (
                workspace_id,
                project_id,
                arguments["card_id"],
                arguments["worker_id"],
                actor,
                origin.operation_id,
                arguments["summary"],
            )
            items = artifact_inputs(arguments)
            if items:
                try:
                    receipt = await work_store.finish_board_work(
                        *address,
                        artifacts=items,
                        source=origin,
                    )
                except ArtifactPreparationRequired:
                    receipt = await work_store.finish_board_work(
                        *address,
                        artifacts=await prepare_artifacts(items),
                        source=origin,
                    )
            else:
                receipt = await work_store.finish_board_work(*address, source=origin)
            result = await card_result(receipt.card)
            result["result"] = task_result_reference(receipt.result)
            return result
        card = await store.finish_board_card(workspace_id, project_id, arguments["card_id"])
        return await card_result(card)

    def link_change(arguments: Mapping[str, Any]) -> RelationChange | None:
        relation = relation_input(arguments.get("relation"))
        if relation.kind != RelationKind.DEPENDS_ON:
            return None
        card_id = arguments.get("card_id")
        if not isinstance(card_id, str) or not card_id.strip():
            raise ToolArgumentError("card_id must be nonblank text")
        return RelationAddition(card_id, relation)

    def unlink_change(arguments: Mapping[str, Any]) -> RelationChange:
        relation_id = arguments.get("relation_id")
        if not isinstance(relation_id, str) or not relation_id.strip():
            raise ToolArgumentError("relation_id must be nonblank text")
        try:
            return RelationRemoval(relation_id, arguments.get("reason"))
        except (TypeError, ValueError) as exc:
            raise ToolArgumentError(str(exc)) from None

    async def link(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        assert relation_store is not None
        relation = relation_input(arguments["relation"])
        added = await relation_store.add_board_relation(
            workspace_id,
            project_id,
            RelationAddition(arguments["card_id"], relation),
            await source(call),
        )
        return relation_value(added)

    async def unlink(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        raise ToolArgumentError("Removing a link requires an exact user approval.")

    async def prepare_relation(call: ToolCall, preview_id: str, change: RelationChange):
        assert relation_store is not None
        if review_user is None:
            raise ToolArgumentError("This relation change requires an interactive user approval.")
        try:
            return await relation_store.prepare_relation_review(
                workspace_id,
                project_id,
                preview_id,
                change,
                await source(call),
                actor,
                review_user,
                project_name=project_name,
                agent_name=agent_name,
            )
        except (LookupError, BoardUnavailable, ProjectNotFound, TaskChatProjectMismatch):
            raise ToolArgumentError("The relation is unavailable on this board.") from None

    async def prepare_link(call: ToolCall, preview_id: str):
        arguments = checked_arguments(call, "card_id", "relation")
        return await prepare_relation(
            call,
            preview_id,
            RelationAddition(arguments["card_id"], relation_input(arguments["relation"])),
        )

    async def prepare_unlink(call: ToolCall, preview_id: str):
        arguments = checked_arguments(call, "relation_id", "reason")
        return await prepare_relation(call, preview_id, unlink_change(arguments))

    def bind(
        name: str,
        description: str,
        operation: Callable[[Mapping[str, Any], ToolCall], Awaitable[dict[str, Any]]],
        required: tuple[str, ...] = (),
        optional: Mapping[str, Any] | None = None,
    ) -> BoardTool:
        properties = {argument: {"type": "string", "minLength": 1} for argument in required}
        properties.update(optional or {})
        return BoardTool(
            ToolSpec(
                name,
                description,
                {
                    "type": "object",
                    "properties": properties,
                    "required": list(required),
                    "additionalProperties": False,
                },
            ),
            operation,
        )

    inspect_arguments: dict[str, Any] = {}
    if work_store is not None:
        inspect_arguments.update(
            {
                "worker_id": {"type": "string"},
                "cursor": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            }
        )
    if relation_store is not None or artifact_store is not None:
        inspect_arguments.update(
            {
                "card_id": {"type": "string"},
                "result_id": {"type": "string"},
                "column_id": {"type": "string"},
                "ready": {"type": "boolean"},
            }
        )
    add_arguments: dict[str, Any] = {
        "description": {"type": "string"},
        "task_type": {
            "type": "string",
            "enum": [task_type.value for task_type in task_types],
        },
    }
    if relation_store is not None:
        add_arguments["relations"] = {"type": "array", "items": RELATION_SCHEMA}

    artifact_arguments = None
    artifact_tools: tuple[Tool, ...] = ()
    if artifact_store is not None:
        artifact_arguments = {"artifacts": {"type": "array", "items": ARTIFACT_SCHEMA}}
        add_arguments.update(artifact_arguments)
        artifact_tools = (
            BoardTool(
                ToolSpec(
                    ATTACH,
                    "Attach one OpenSpec input to a task.",
                    {
                        "type": "object",
                        "properties": {
                            "card_id": {"type": "string", "minLength": 1},
                            "artifact": ARTIFACT_SCHEMA,
                        },
                        "required": ["card_id", "artifact"],
                        "additionalProperties": False,
                    },
                ),
                attach,
            ),
        )
    if (
        artifact_store is not None
        and review_user is not None
        and isinstance(store, BoardEditStore)
        and isinstance(store, ArtifactApprovalStore)
    ):
        spec = ToolSpec(
            DETACH,
            "Request one-use approval to remove one exact input artifact.",
            {
                "type": "object",
                "properties": {
                    "card_id": {"type": "string", "minLength": 1},
                    "artifact_id": {"type": "string", "minLength": 1},
                    "reason": {"type": "string", "pattern": r"\S"},
                },
                "required": ["card_id", "artifact_id", "reason"],
                "additionalProperties": False,
            },
            reusable_approval_eligible=False,
            requires_approval=True,
        )
        artifact_tools += (BoardArtifactRemovalTool(spec, prepare_detach),)
    link_tools: tuple[Tool, ...] = ()
    if relation_store is not None and link_store is not None:
        link_tools = (
            BoardRelationTool(
                ToolSpec(
                    LINK,
                    "Link two cards on this project's board. Adding a prerequisite to an "
                    "existing card requires an exact user approval.",
                    {
                        "type": "object",
                        "properties": {
                            "card_id": {"type": "string", "minLength": 1},
                            "relation": RELATION_SCHEMA,
                        },
                        "required": ["card_id", "relation"],
                        "additionalProperties": False,
                    },
                    reusable_approval_eligible=False,
                ),
                workspace_id,
                link_change,
                prepare_link,
                link,
            ),
            BoardRelationTool(
                ToolSpec(
                    UNLINK,
                    "Remove one exact board link by ID. Every removal requires an exact "
                    "user approval.",
                    {
                        "type": "object",
                        "properties": {
                            "relation_id": {"type": "string", "minLength": 1},
                            "reason": {"type": "string", "minLength": 1},
                        },
                        "required": ["relation_id", "reason"],
                        "additionalProperties": False,
                    },
                    reusable_approval_eligible=False,
                ),
                workspace_id,
                unlink_change,
                prepare_unlink,
                unlink,
            ),
        )

    return (
        bind(
            INSPECT,
            "Read cards and active workers. The actor started the work. The roster executes it. "
            "Use assigned_to_you and can_finish, or page a worker's admitted result snapshot."
            if work_store is not None
            else "Read this project's columns, cards, and allowed transitions.",
            inspect,
            optional=inspect_arguments or None,
        ),
        bind(
            ADD,
            "Add a card to this project's backlog. Reuse the creation_id for an identical retry.",
            add,
            ("creation_id", "title"),
            add_arguments,
        ),
        bind(
            TAKE,
            "Start work in any column. Continue an assigned worker without taking it again. "
            "A repeated Take returns the original worker ID when one assignment matches."
            if work_store is not None
            else "Take a backlog card into work and record this agent as taker.",
            take,
            ("card_id",),
        ),
        bind(
            FINISH,
            "Explicitly finish the intended ordinary assignment with its exact card ID, "
            "worker ID and a nonblank result summary. Clarify ambiguous targets first. "
            "Scenarios finish automatically."
            if work_store is not None
            else "Finish a card in progress, retaining its original taker.",
            finish,
            ("card_id", "worker_id", "summary") if work_store is not None else ("card_id",),
            artifact_arguments,
        ),
        *link_tools,
        *artifact_tools,
    )


async def board_tools_for_turn(
    store: SessionStore,
    session: Session,
    mode: ToolMode | None,
    agent_id: str,
    *,
    task_types: tuple[BoardTaskType, ...] | None = None,
    review_available: bool = False,
    review_user: Author | None = None,
    turn_id: str | None = None,
    participant_id: str | None = None,
    history_enabled: bool = False,
    finish_available: bool = True,
    artifact_reader: BoardArtifactReader | None = None,
) -> tuple[Tool, ...]:
    if (
        mode is ToolMode.none
        or session.project_id is None
        or not isinstance(store, ProjectBoardStore)
        or not isinstance(store, ProjectStore)
    ):
        return ()
    project = await store.get_project(session.project_id)
    if not project.board_enabled:
        return ()
    if task_types is None:
        task_types = board_task_types(
            runs=isinstance(store, ProjectBoardRunStore),
            scenarios=isinstance(store, SqliteSessionStore),
        )
    tools = project_board_tools(
        store,
        project.workspace_id,
        project.id,
        agent_author(agent_id),
        project_name=project.name,
        agent_name=(
            agent.name
            if isinstance(store, AgentStore) and (agent := await store.get_agent(agent_id))
            else agent_id
        ),
        review_user=review_user if session.assignment is None and review_available else None,
        task_types=task_types,
        invoking_store=store,
        session_id=session.id,
        turn_id=turn_id,
        participant_id=participant_id,
        history_enabled=history_enabled,
        finish_available=finish_available,
        artifact_reader=artifact_reader,
    )
    if review_available and session.assignment is None and isinstance(store, BoardEditStore):
        tools += (
            _board_update_tool(store, project.workspace_id, project.id, project.name, task_types),
        )
    return tools
