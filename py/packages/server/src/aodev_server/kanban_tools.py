"""Agent tools bound to the durable project membership of a turn."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

from aodev_core.authors import agent_author
from aodev_core.board_edits import BoardCardEdit, BoardEditPreview, BoardEditStore
from aodev_core.board_results import BoardWorkStore
from aodev_core.domain import (
    AssistantMessage,
    Author,
    Session,
    ToolCall,
    ToolMode,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import ProjectNotFound, ToolArgumentError
from aodev_core.kanban import (
    BoardCard,
    BoardCardNotFound,
    BoardCreationConflict,
    BoardMoveConflict,
    BoardTaskType,
    BoardUnavailable,
    BoardWorkerConflict,
    BoardWorkRequestConflict,
    ProjectBoard,
    ProjectBoardRunStore,
    ProjectBoardStore,
)
from aodev_core.protocols import ProjectStore, SessionStore, Tool
from aodev_core.task_session_links import (
    TaskChatProjectMismatch,
    TaskLinkSource,
    TaskSessionLinkStore,
    board_tool_session_references,
)
from aodev_store import SqliteSessionStore

from aodev_server.board_work_context import task_result_reference
from aodev_server.tools import checked_arguments

INSPECT = "project_board_inspect"
ADD = "project_board_add"
TAKE = "project_board_take"
FINISH = "project_board_finish"
UPDATE = "project_board_update"

BOARD_GUIDES = {
    "working-with-project-board": INSPECT,
    "adding-project-board-card": ADD,
    "editing-project-board-card": UPDATE,
    "taking-project-board-card": TAKE,
    "finishing-project-board-card": FINISH,
}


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
            if not isinstance(value, str) or not value.strip():
                raise ToolArgumentError(f"{name} must be nonblank text")
        description = arguments.get("description")
        if description is not None and not isinstance(description, str):
            raise ToolArgumentError("description must be text or null")
        try:
            result = await self.operation(arguments, call)
        except (ProjectNotFound, BoardUnavailable, TaskChatProjectMismatch):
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
        except BoardCreationConflict:
            raise ToolArgumentError(
                "The creation identifier was already used with different input."
            ) from None
        return ToolResult(call.id, json.dumps(result, ensure_ascii=False))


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
    task_types: tuple[BoardTaskType, ...] | None = None,
    invoking_store: SessionStore | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    participant_id: str | None = None,
    history_enabled: bool = False,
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

    async def source(call: ToolCall, operation_id: str | None = None) -> TaskLinkSource:
        assert invoking_store is not None and session_id is not None
        session = await invoking_store.get(session_id)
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

    async def card_result(card: BoardCard) -> dict[str, Any]:
        result = board_card_payload(card, include_work=work_store is not None)
        if link_store is not None:
            links = await board_tool_session_references(store, [card.id])
            result["linked_sessions"] = links[card.id]
        return result

    async def inspect(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        if work_store is not None and "worker_id" in arguments:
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
                "items": [task_result_reference(result) for result in page.items],
                "next_cursor": f"{worker_id}:{page.cursor}" if page.cursor else None,
            }
        if arguments:
            raise ToolArgumentError("worker_id is required to read a task snapshot page")
        board = await store.get_board(workspace_id, project_id)
        payload = board_payload(board, include_work=work_store is not None)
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
        source_data = (
            {"source": await source(call, arguments["creation_id"])}
            if link_store is not None
            else {}
        )
        card = await store.create_board_card(
            workspace_id,
            project_id,
            creation_id=arguments["creation_id"],
            title=arguments["title"],
            description=arguments.get("description"),
            task_type=BoardTaskType(task_type),
            **source_data,
        )
        return await card_result(card)

    async def take(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        if work_store is not None:
            link = await source(call)
            receipt = await work_store.start_board_work(
                workspace_id,
                project_id,
                arguments["card_id"],
                actor,
                link.operation_id,
                source=link,
                participant_id=participant_id,
                turn_id=turn_id,
            )
            result = await card_result(receipt.card)
            result["worker_id"] = receipt.work.worker.id
            result["task_context"] = {
                "title": receipt.work.snapshot.title,
                "description": receipt.work.snapshot.description,
                "prior_result_count": receipt.work.snapshot.result_ceiling,
            }
            return result
        source_data = {"source": await source(call)} if link_store is not None else {}
        card = await store.take_board_card(
            workspace_id, project_id, arguments["card_id"], actor, **source_data
        )
        return await card_result(card)

    async def finish(arguments: Mapping[str, Any], call: ToolCall) -> dict[str, Any]:
        if work_store is not None:
            origin = await source(call)
            receipt = await work_store.finish_board_work(
                workspace_id,
                project_id,
                arguments["card_id"],
                arguments["worker_id"],
                actor,
                origin.operation_id,
                arguments["summary"],
            )
            result = await card_result(receipt.card)
            result["result"] = task_result_reference(receipt.result)
            return result
        card = await store.finish_board_card(workspace_id, project_id, arguments["card_id"])
        return await card_result(card)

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

    return (
        bind(
            INSPECT,
            "Read this project's cards and workers, or page a worker's admitted result snapshot."
            if work_store is not None
            else "Read this project's columns, cards, and allowed transitions.",
            inspect,
            optional={
                "worker_id": {"type": "string"},
                "cursor": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            }
            if work_store is not None
            else None,
        ),
        bind(
            ADD,
            "Add a card to this project's backlog. Reuse the creation_id for an identical retry.",
            add,
            ("creation_id", "title"),
            {
                "description": {"type": "string"},
                "task_type": {
                    "type": "string",
                    "enum": [task_type.value for task_type in task_types],
                },
            },
        ),
        bind(
            TAKE,
            "Start work on a card in any column and return the exact worker ID."
            if work_store is not None
            else "Take a backlog card into work and record this agent as taker.",
            take,
            ("card_id",),
        ),
        bind(
            FINISH,
            "Finish one ordinary worker with a nonblank result summary."
            if work_store is not None
            else "Finish a card in progress, retaining its original taker.",
            finish,
            ("card_id", "worker_id", "summary") if work_store is not None else ("card_id",),
        ),
    )


async def board_tools_for_turn(
    store: SessionStore,
    session: Session,
    mode: ToolMode | None,
    agent_id: str,
    *,
    task_types: tuple[BoardTaskType, ...] | None = None,
    review_available: bool = False,
    turn_id: str | None = None,
    participant_id: str | None = None,
    history_enabled: bool = False,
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
        task_types=task_types,
        invoking_store=store,
        session_id=session.id,
        turn_id=turn_id,
        participant_id=participant_id,
        history_enabled=history_enabled,
    )
    if review_available and session.assignment is None and isinstance(store, BoardEditStore):
        tools += (
            _board_update_tool(store, project.workspace_id, project.id, project.name, task_types),
        )
    return tools
