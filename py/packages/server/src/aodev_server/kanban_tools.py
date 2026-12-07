"""Agent tools bound to the durable project membership of a turn."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from aodev_core.authors import agent_author
from aodev_core.domain import Author, Session, ToolCall, ToolMode, ToolResult, ToolSpec
from aodev_core.errors import ProjectNotFound, ToolArgumentError
from aodev_core.kanban import (
    BoardCardNotFound,
    BoardCreationConflict,
    BoardMoveConflict,
    BoardUnavailable,
    ProjectBoard,
    ProjectBoardStore,
)
from aodev_core.protocols import ProjectStore, SessionStore, Tool

from aodev_server.tools import checked_arguments

INSPECT = "project_board_inspect"
ADD = "project_board_add"
TAKE = "project_board_take"
FINISH = "project_board_finish"

BOARD_GUIDES = {
    "working-with-project-board": INSPECT,
    "adding-project-board-card": ADD,
    "taking-project-board-card": TAKE,
    "finishing-project-board-card": FINISH,
}


def board_payload(board: ProjectBoard) -> dict[str, Any]:
    return {**asdict(board), "transitions": [asdict(edge) for edge in board.transitions]}


@dataclass(frozen=True, slots=True)
class BoardTool:
    spec: ToolSpec
    operation: Callable[[Mapping[str, Any]], Awaitable[dict[str, Any]]]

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
            result = await self.operation(arguments)
        except (ProjectNotFound, BoardUnavailable):
            raise ToolArgumentError("The session's project board is unavailable.") from None
        except BoardCardNotFound:
            raise ToolArgumentError("Card not found on the session's project board.") from None
        except BoardMoveConflict:
            raise ToolArgumentError(
                "That action is unavailable in the card's current column."
            ) from None
        except BoardCreationConflict:
            raise ToolArgumentError(
                "The creation identifier was already used with different input."
            ) from None
        return ToolResult(call.id, json.dumps(result, ensure_ascii=False))


def project_board_tools(
    store: ProjectBoardStore, workspace_id: str, project_id: str, actor: Author
) -> tuple[Tool, ...]:
    async def inspect(arguments: Mapping[str, Any]) -> dict[str, Any]:
        return board_payload(await store.get_board(workspace_id, project_id))

    async def add(arguments: Mapping[str, Any]) -> dict[str, Any]:
        card = await store.create_board_card(
            workspace_id,
            project_id,
            creation_id=arguments["creation_id"],
            title=arguments["title"],
            description=arguments.get("description"),
        )
        return asdict(card)

    async def take(arguments: Mapping[str, Any]) -> dict[str, Any]:
        card = await store.take_board_card(workspace_id, project_id, arguments["card_id"], actor)
        return asdict(card)

    async def finish(arguments: Mapping[str, Any]) -> dict[str, Any]:
        card = await store.finish_board_card(workspace_id, project_id, arguments["card_id"])
        return asdict(card)

    def bind(
        name: str,
        description: str,
        operation: Callable[[Mapping[str, Any]], Awaitable[dict[str, Any]]],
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
        bind(INSPECT, "Read this project's columns, cards, and allowed transitions.", inspect),
        bind(
            ADD,
            "Add a card to this project's backlog. Reuse the creation_id for an identical retry.",
            add,
            ("creation_id", "title"),
            {"description": {"type": "string"}},
        ),
        bind(
            TAKE,
            "Take a backlog card into work and record this agent as taker.",
            take,
            ("card_id",),
        ),
        bind(
            FINISH, "Finish a card in progress, retaining its original taker.", finish, ("card_id",)
        ),
    )


async def board_tools_for_turn(
    store: SessionStore, session: Session, mode: ToolMode, agent_id: str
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
    return project_board_tools(store, project.workspace_id, project.id, agent_author(agent_id))
