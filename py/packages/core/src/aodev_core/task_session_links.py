"""Store-independent identities and admission records for task links."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from aodev_core.domain import Author, Turn, UserMessage
from aodev_core.kanban import BoardCard, BoardSessionStateStore, BoardTaskType


class TaskLinkOrigin(StrEnum):
    RUN = "run"
    CREATION = "creation"
    TAKE = "take"
    TAKE_INTO_CHAT = "take_into_chat"


@dataclass(frozen=True, slots=True)
class CardAddress:
    project_id: str
    card_id: str


@dataclass(frozen=True, slots=True)
class TaskLinkSource:
    session_id: str
    operation_id: str
    message_id: str | None = None


@dataclass(frozen=True, slots=True)
class TaskLinkEvent:
    event_id: str
    origin: TaskLinkOrigin
    created_at: str
    message_id: str | None


@dataclass(frozen=True, slots=True)
class TaskSessionLink:
    card: CardAddress
    session_id: str
    first_at: str
    latest_at: str
    events: tuple[TaskLinkEvent, ...]


@dataclass(frozen=True, slots=True)
class LinkedTaskState:
    card: BoardCard
    column_label: str


@dataclass(frozen=True, slots=True)
class TaskChatRequest:
    workspace_id: str
    card: CardAddress
    session_id: str
    actor: Author
    request_id: str
    recipient_ids: tuple[str, ...] | None
    track_work: bool = False


@dataclass(frozen=True, slots=True)
class TaskChatReceipt:
    request: TaskChatRequest
    turn: Turn
    worker_id: str | None = None


@dataclass(frozen=True, slots=True)
class TaskChatAdmission:
    receipt: TaskChatReceipt
    message: UserMessage | None


class TaskChatProjectMismatch(RuntimeError):
    """The session is no longer a member of the card's project."""


class TaskChatRequestConflict(RuntimeError):
    """A previously admitted request ID was reused with different input."""


@runtime_checkable
class TaskSessionLinkStore(Protocol):
    """Link writes are part of the originating store transaction."""

    async def create_board_card(
        self,
        workspace_id: str,
        project_id: str,
        *,
        creation_id: str,
        title: str,
        description: str | None = None,
        task_type: BoardTaskType = BoardTaskType.TASK,
        source: TaskLinkSource | None = None,
    ) -> BoardCard: ...

    async def take_board_card(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        taker: Author,
        *,
        source: TaskLinkSource | None = None,
    ) -> BoardCard: ...

    async def resolve_board_card_owner(self, workspace_id: str, card_id: str) -> CardAddress: ...

    async def read_task_session_links(
        self, *, session_ids: Sequence[str] = (), card_ids: Sequence[str] = ()
    ) -> tuple[TaskSessionLink, ...]: ...

    async def get_linked_task_states(
        self, workspace_id: str, card_ids: Sequence[str]
    ) -> dict[str, LinkedTaskState]: ...

    async def get_task_chat_receipt(self, request: TaskChatRequest) -> TaskChatReceipt | None: ...

    async def admit_task_chat(
        self,
        request: TaskChatRequest,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
        selected_recipients: Sequence[str] = (),
        queued_turns: Sequence[Turn] = (),
    ) -> TaskChatAdmission: ...


def task_chat_text(card: BoardCard) -> str:
    if card.description and card.description.strip():
        return f"{card.title}\n\n{card.description}"
    return card.title


def validate_task_chat_admission(
    request: TaskChatRequest, turn: Turn, message: UserMessage
) -> None:
    if request.actor.kind != "human":
        raise ValueError("Take into chat requires a human caller")
    if turn.session_id != request.session_id or message.author != request.actor:
        raise ValueError("Turn and message must belong to the requested session and actor")
    if turn.input_message_id != message.id or message.command is not None:
        raise ValueError("Turn must reference the literal input")


async def board_tool_session_references(
    store: object, card_ids: Sequence[str]
) -> dict[str, list[dict[str, str | list[TaskLinkOrigin]]]]:
    references: dict[str, list[dict[str, str | list[TaskLinkOrigin]]]] = {
        card_id: [] for card_id in card_ids
    }
    if not isinstance(store, TaskSessionLinkStore) or not isinstance(store, BoardSessionStateStore):
        return references

    links = await store.read_task_session_links(card_ids=card_ids)
    live = await store.get_board_session_states({link.session_id for link in links})
    for link in sorted(links, key=lambda item: item.session_id):
        if link.session_id in live:
            references[link.card.card_id].append(
                {
                    "session_id": link.session_id,
                    "origins": list(dict.fromkeys(event.origin for event in link.events)),
                }
            )
    return references
