"""In-memory session storage for development and tests."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, cast

from aodev_core.agent_roles import (
    AgentRole,
    AgentRoleReference,
    RoleId,
)
from aodev_core.board_artifacts import (
    ArtifactBatch,
    ArtifactInput,
    ArtifactMove,
    ArtifactReconciliation,
    BoardArtifact,
    BoardWorkArtifact,
    PreparedArtifact,
    artifact_requests,
    duplicate_artifact,
    require_prepared_artifacts,
)
from aodev_core.board_edits import (
    BoardEditOutcome,
    BoardEditPreview,
    BoardEditReceipt,
    BoardEditResolution,
    BoardEditReview,
    validate_board_edit_decision,
)
from aodev_core.board_relations import (
    BoardDependencyBlocked,
    BoardDependencyCycle,
    BoardRelation,
    BoardRelationGraph,
    RelationAddition,
    RelationApprovalResolution,
    RelationChange,
    RelationInput,
    RelationKind,
    RelationOutcome,
    RelationResolution,
    RelationReview,
    snapshot_relations,
    unresolved_prerequisites,
    validate_relation,
    validate_relation_decision,
)
from aodev_core.board_results import (
    BoardCollectionPreview,
    BoardResult,
    BoardResultPreview,
    BoardWorkFinishReceipt,
    BoardWorkResultPage,
)
from aodev_core.catalog_order import name_id_page
from aodev_core.command_history import (
    CommandEvent,
    CommandInvocation,
    CommandSessionEvent,
    SessionFeedEvent,
    command_status,
    historical_invocation,
)
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    BackendErrorHistoryEntry,
    DeferredSystemInput,
    MemorySaveActivity,
    Message,
    Page,
    ParticipantState,
    Project,
    Session,
    SessionAgentMemberConfig,
    SessionCompaction,
    SessionParticipant,
    SessionSummary,
    Skill,
    SkillMetadata,
    TextPart,
    ToolApproval,
    ToolMessage,
    Turn,
    TurnExecution,
    UserMessage,
)
from aodev_core.errors import (
    AgentArchived,
    AgentConflict,
    AgentNameConflict,
    AgentNotFound,
    AmbiguousSessionId,
    ParticipantReferenceError,
    ProjectConflict,
    ProjectInUse,
    ProjectNameConflict,
    ProjectNotFound,
    RoleArchived,
    RoleInUse,
    RoleNameConflict,
    RoleNotFound,
    SessionBusy,
    SessionConflict,
    SessionNotFound,
    SkillConflict,
    SkillNameConflict,
    SkillNotFound,
    StorageError,
    ToolApprovalDecisionConflict,
)
from aodev_core.integrations import IntegrationSettings
from aodev_core.kanban import (
    DEFAULT_COLUMNS,
    BoardAction,
    BoardAssignment,
    BoardCard,
    BoardCardNotFound,
    BoardColumn,
    BoardColumnNotFound,
    BoardCreationConflict,
    BoardResultNotFound,
    BoardSessionState,
    BoardTaskType,
    BoardUnavailable,
    BoardWork,
    BoardWorker,
    BoardWorkerConflict,
    BoardWorkerOrigin,
    BoardWorkOutcome,
    BoardWorkRequestConflict,
    BoardWorkSnapshot,
    BoardWorkStartReceipt,
    ColumnRole,
    ProjectBoard,
    board_agent_membership,
    board_destination,
    board_take_assignment,
)
from aodev_core.mentions import mention_eligible
from aodev_core.openspec import OpenSpecSessionEvent
from aodev_core.protocols import Clock, IdGenerator, ResolveSkillAttachments
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.session_panel import BoardSessionEvent, SessionPanel
from aodev_core.task_session_links import (
    CardAddress,
    LinkedTaskState,
    TaskChatAdmission,
    TaskChatProjectMismatch,
    TaskChatReceipt,
    TaskChatRequest,
    TaskChatRequestConflict,
    TaskLinkEvent,
    TaskLinkOrigin,
    TaskLinkSource,
    TaskSessionLink,
    task_chat_text,
    validate_task_chat_admission,
)
from aodev_core.tool_approvals import (
    ToolApprovalRequest,
    ToolApprovalRequestStatus,
    settle_artifact_decision,
    validate_artifact_decision,
)
from aodev_core.user_input import (
    UserInputAnswer,
    UserInputCheckpoint,
    UserInputOutcome,
    UserInputPhase,
    UserInputRequest,
    UserInputResolutionRecord,
    render_user_input_answer,
    render_user_input_declined,
)

from aodev_store.backend_error_history import (
    decode_failure_cursor,
    encode_failure_cursor,
    failure_key,
    history_entry,
)
from aodev_store.board_artifacts import MemoryArtifactIndex, verify_attach_replay
from aodev_store.board_relations import (
    MemoryRelationIndex,
    StoredRelationReview,
    make_review,
    new_relation,
)
from aodev_store.board_work import worker_roster
from aodev_store.message_codec import (
    bind_turn_input,
    link_interrupted_message,
    message_is_visible,
    stored_message,
)


@dataclass(frozen=True, slots=True)
class _Record:
    """Internal representation of a stored session."""

    id: str
    agent_id: str
    title: str
    messages: tuple[Message, ...]
    created_at: datetime
    updated_at: datetime
    project_id: str | None
    memory_save_seq: int = 0
    participant_state: Mapping[str, ParticipantState] = field(default_factory=dict)
    completed_steps: frozenset[tuple[str, str, int]] = frozenset()
    panel: SessionPanel = SessionPanel()
    participants: tuple[SessionParticipant, ...] = ()
    selected_participant_ids: tuple[str, ...] = ()
    pending_turn_ids: tuple[str, ...] = ()
    task_title_eligible: bool = False

    @property
    def role_ids(self) -> tuple[str, ...]:
        agent = next(
            (participant for participant in self.participants if participant.kind == "agent"),
            None,
        )
        return agent.role_ids if agent is not None else ()

    def participant_ids(self) -> set[str]:
        return {participant.id for participant in self.participants}

    @property
    def agent_participant_id(self) -> str | None:
        agent = next(
            (participant for participant in self.participants if participant.kind == "agent"),
            None,
        )
        return agent.id if agent is not None else None

    @property
    def compaction(self) -> SessionCompaction | None:
        return self.participant_state.get(
            self.agent_participant_id or "", ParticipantState()
        ).compaction


@dataclass(frozen=True, slots=True)
class _CompactionReservation:
    token: str
    boundary_message_id: str
    expected_message_count: int
    previous_boundary_id: str | None
    claimed_at: str


@dataclass(frozen=True, slots=True)
class _BoardCardRecord:
    current: BoardCard
    created: BoardCard
    revision: int = 1
    initial_relations: tuple[RelationInput, ...] = ()
    initial_artifacts: tuple[ArtifactInput, ...] = ()


class InMemorySessionStore:
    """Keeps sessions and their ordered history for the process lifetime."""

    def __init__(
        self,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
    ) -> None:
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()
        self._skills: dict[str, Skill] = {}
        self._agents: dict[str, Agent] = {}
        self._roles: dict[RoleId, AgentRole] = {}
        self._integrations: dict[str, IntegrationSettings] = {}
        self._projects: dict[str, Project] = {}
        self._project_ids: set[str] = set()
        self._session_ids: set[str] = set()
        self._board_work: dict[str, tuple[str, str, BoardWork]] = {}
        self._board_results: dict[str, list[BoardResult]] = {}
        self._board_start_receipts: dict[
            tuple[str, Author, BoardWorkerOrigin, str],
            tuple[tuple[str | None, ...], BoardWorkStartReceipt],
        ] = {}
        self._board_finish_receipts: dict[
            tuple[str, Author, str], tuple[str, tuple[ArtifactInput, ...], BoardWorkFinishReceipt]
        ] = {}
        self._board_card_ids: set[str] = set()
        self._board_card_owners: dict[str, str] = {}
        self._task_event_ids: set[str] = set()
        self._task_links: dict[tuple[str, str], TaskSessionLink] = {}
        self._task_operations: set[tuple[str, str, TaskLinkOrigin, str]] = set()
        self._task_cards_by_session: dict[str, set[str]] = {}
        self._task_sessions_by_card: dict[str, set[str]] = {}
        self._task_chat_receipts: dict[tuple[str, Author, str], TaskChatReceipt] = {}
        self._board_columns: dict[str, dict[ColumnRole, BoardColumn]] = {}
        self._board_cards: dict[str, dict[str, _BoardCardRecord]] = {}
        self._board_relations: dict[str, MemoryRelationIndex] = {}
        self._board_artifacts: dict[str, MemoryArtifactIndex] = {}
        self._board_artifact_ids: set[str] = set()
        self._board_relation_ids: set[str] = set()
        self._relation_reviews: dict[str, StoredRelationReview] = {}
        self._board_creations: dict[str, dict[str, str]] = {}
        self._board_feed: dict[str, list[tuple[datetime, int]]] = {}
        self._board_edit_users: dict[str, Author] = {}
        self._inline_successors: dict[str, str] = {}
        self._sessions: dict[str, _Record] = {}
        self._system_inputs: dict[tuple[str, str], tuple[DeferredSystemInput, str | None]] = {}
        self._turns: dict[str, Turn] = {}
        self._backend_error_placements: dict[str, tuple[int, str | None]] = {}
        self._command_events: dict[str, list[CommandEvent]] = {}
        self._command_event_ids: set[str] = set()
        self._command_invocations: dict[str, CommandInvocation] = {}
        self._command_owners: dict[str, str] = {}
        self._command_feed: dict[str, list[tuple[datetime, CommandSessionEvent]]] = {}
        self._openspec_feed: dict[str, list[tuple[datetime, int, str]]] = {}
        self._session_event_sequence = 0
        self._compaction_reservations: dict[str, _CompactionReservation] = {}
        self._user_input: dict[str, UserInputCheckpoint] = {}
        self._user_input_resolutions: dict[tuple[str, str], UserInputResolutionRecord] = {}
        self._user_input_event_marks: dict[str, int] = {}
        self._tool_approvals: dict[str, ToolApproval] = {}
        self._tool_approval_requests: dict[str, ToolApprovalRequest] = {}
        self._closed = False

    def _ensure_open(self) -> None:
        if self._closed:
            raise StorageError("store is closed")

    def _allocate_resource_id(self, reserved: set[str]) -> str:
        for _ in range(8):
            candidate = self._ids.new_id()
            if candidate not in reserved:
                return candidate
        raise StorageError("could not allocate an unused resource identifier")

    async def create_project(self, project: Project) -> Project:
        self._ensure_open()
        if project.board_enabled:
            raise ValueError("new projects start with the board disabled")
        if project.openspec_enabled:
            raise ValueError("new projects start with OpenSpec disabled")
        if project.id in self._project_ids:
            raise ProjectConflict(project.id)
        project = replace(project, name=project.name.strip())
        self._require_available_project_name(project)
        self._project_ids.add(project.id)
        self._projects[project.id] = project
        return project

    def _require_available_project_name(self, project: Project) -> None:
        if any(
            other.id != project.id
            and other.workspace_id == project.workspace_id
            and other.name.strip() == project.name
            for other in self._projects.values()
        ):
            raise ProjectNameConflict(project.id)

    def _require_project(self, project_id: str, workspace_id: str | None = None) -> Project:
        project = self._projects.get(project_id)
        if project is None or (workspace_id is not None and project.workspace_id != workspace_id):
            raise ProjectNotFound(project_id)
        return project

    async def get_project(self, project_id: str, *, workspace_id: str | None = None) -> Project:
        self._ensure_open()
        return self._require_project(project_id, workspace_id)

    async def list_projects(self) -> tuple[Project, ...]:
        self._ensure_open()
        return tuple(sorted(self._projects.values(), key=lambda project: project.id))

    async def list_projects_page(
        self,
        workspace_id: str,
        limit: int = 50,
        cursor: str | None = None,
        *,
        sort: str | None = None,
    ) -> Page[Project]:
        self._ensure_open()
        if not 1 <= limit <= 200:
            raise ValueError("project page limit must be between 1 and 200")
        if sort == "name":
            page = name_id_page(
                ((p.id, p.name) for p in self._projects.values() if p.workspace_id == workspace_id),
                limit,
                cursor,
            )
            return Page(tuple(self._projects[id_] for id_ in page.items), page.cursor)
        after = cursor if cursor is not None else ""
        ids = sorted(
            project.id
            for project in self._projects.values()
            if project.workspace_id == workspace_id and project.id > after
        )
        return Page(
            items=tuple(self._projects[project_id] for project_id in ids[:limit]),
            cursor=ids[limit - 1] if len(ids) > limit else None,
        )

    async def patch_project(
        self, workspace_id: str, project_id: str, update: Callable[[Project], Project]
    ) -> Project:
        self._ensure_open()
        current = self._require_project(project_id, workspace_id)
        updated = update(current)
        if updated != replace(
            current,
            name=updated.name,
            directory=updated.directory,
            openspec_enabled=updated.openspec_enabled,
            board_enabled=updated.board_enabled,
        ):
            raise ValueError(
                "a project edit can change only its name, directory and feature switches"
            )
        if updated.name != current.name:
            updated = replace(updated, name=updated.name.strip())
            if updated.name != current.name.strip():
                self._require_available_project_name(updated)
        self._projects[project_id] = updated
        if updated.board_enabled != current.board_enabled:
            self._board_switch_changed(updated)
        if updated.openspec_enabled != current.openspec_enabled:
            self._record_openspec_event(project_id)
        return updated

    async def set_openspec_enabled(
        self, workspace_id: str, project_id: str, enabled: bool
    ) -> Project:
        self._ensure_open()
        current = self._require_project(project_id, workspace_id)
        updated = replace(current, openspec_enabled=enabled)
        self._projects[project_id] = updated
        if enabled != current.openspec_enabled:
            self._record_openspec_event(project_id)
        return updated

    async def record_openspec_event(self, project_id: str) -> None:
        self._ensure_open()
        self._require_project(project_id)
        self._record_openspec_event(project_id)

    def _record_openspec_event(self, project_id: str) -> None:
        self._session_event_sequence += 1
        self._openspec_feed.setdefault(project_id, []).append(
            (self._clock.now(), self._session_event_sequence, project_id)
        )

    async def delete_project(self, workspace_id: str, project_id: str) -> None:
        self._ensure_open()
        self._require_project(project_id, workspace_id)
        if any(record.project_id == project_id for record in self._sessions.values()):
            raise ProjectInUse(project_id)
        del self._projects[project_id]
        self._board_columns.pop(project_id, None)
        self._board_relations.pop(project_id, None)
        self._board_artifacts.pop(project_id, None)
        self._relation_reviews = {
            key: review
            for key, review in self._relation_reviews.items()
            if review.preview.relation.project_id != project_id
        }
        self._board_work = {
            key: value for key, value in self._board_work.items() if value[0] != project_id
        }
        self._board_start_receipts = {
            key: value for key, value in self._board_start_receipts.items() if key[0] != project_id
        }
        self._board_finish_receipts = {
            key: value for key, value in self._board_finish_receipts.items() if key[0] != project_id
        }
        for card_id in self._board_cards.pop(project_id, {}):
            self._board_results.pop(card_id, None)
            del self._board_card_owners[card_id]
            for session_id in self._task_sessions_by_card.pop(card_id, ()):
                del self._task_links[(card_id, session_id)]
                self._task_cards_by_session[session_id].discard(card_id)
        self._task_operations = {
            operation
            for operation in self._task_operations
            if operation[0] in self._board_card_owners
        }
        self._task_chat_receipts = {
            key: receipt
            for key, receipt in self._task_chat_receipts.items()
            if receipt.request.card.project_id != project_id
        }
        self._board_creations.pop(project_id, None)
        self._board_feed.pop(project_id, None)

    async def is_board_enabled(self, workspace_id: str, project_id: str) -> bool:
        return (await self.get_project(project_id, workspace_id=workspace_id)).board_enabled

    async def set_board_enabled(self, workspace_id: str, project_id: str, enabled: bool) -> None:
        await self.patch_project(
            workspace_id, project_id, lambda project: replace(project, board_enabled=enabled)
        )

    def _board_switch_changed(self, project: Project) -> None:
        if project.board_enabled:
            if project.id not in self._board_columns:
                self._board_columns[project.id] = {
                    role: BoardColumn(self._ids.new_id(), role, label)
                    for role, label in DEFAULT_COLUMNS
                }
                self._board_cards[project.id] = {}
                self._board_creations[project.id] = {}
        else:
            self._close_board_reviews(project.id, outcome=BoardEditOutcome.failed)
        self._record_board_event(project.id)

    def _record_board_event(self, project_id: str) -> None:
        self._session_event_sequence += 1
        self._board_feed.setdefault(project_id, []).append(
            (self._clock.now(), self._session_event_sequence)
        )

    def _require_enabled_board(self, workspace_id: str, project_id: str) -> None:
        self._ensure_open()
        if not self._require_project(project_id, workspace_id).board_enabled:
            raise BoardUnavailable("project board is disabled")

    def _board_card_record(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> _BoardCardRecord:
        self._require_enabled_board(workspace_id, project_id)
        try:
            return self._board_cards[project_id][card_id]
        except KeyError:
            raise BoardCardNotFound("card does not belong to the project board") from None

    async def get_board(self, workspace_id: str, project_id: str) -> ProjectBoard:
        self._require_enabled_board(workspace_id, project_id)
        return ProjectBoard(
            project_id,
            tuple(self._board_columns[project_id].values()),
            tuple(record.current for _, record in sorted(self._board_cards[project_id].items())),
        )

    async def rename_board_column(
        self, workspace_id: str, project_id: str, column_id: str, label: str
    ) -> BoardColumn:
        self._require_enabled_board(workspace_id, project_id)
        columns = self._board_columns[project_id]
        current = next((column for column in columns.values() if column.id == column_id), None)
        if current is None:
            raise BoardColumnNotFound("column does not belong to the project board")
        updated = replace(current, label=label)
        columns[updated.role] = updated
        self._record_board_event(project_id)
        return updated

    async def resolve_board_card_owner(self, workspace_id: str, card_id: str) -> CardAddress:
        project_id = self._board_card_owners.get(card_id)
        if project_id is not None:
            project = self._projects.get(project_id)
            if project and project.workspace_id == workspace_id and project.board_enabled:
                return CardAddress(project_id, card_id)
        raise BoardCardNotFound("card is unavailable")

    async def read_task_session_links(
        self, *, session_ids: Sequence[str] = (), card_ids: Sequence[str] = ()
    ) -> tuple[TaskSessionLink, ...]:
        if session_ids:
            keys = (
                (card_id, session_id)
                for session_id in dict.fromkeys(session_ids)
                for card_id in self._task_cards_by_session.get(session_id, ())
            )
        else:
            keys = (
                (card_id, session_id)
                for card_id in dict.fromkeys(card_ids)
                for session_id in self._task_sessions_by_card.get(card_id, ())
            )
        return tuple(self._task_links[key] for key in keys)

    async def get_linked_task_states(
        self, workspace_id: str, card_ids: Sequence[str]
    ) -> dict[str, LinkedTaskState]:
        states = {}
        for card_id in card_ids:
            project_id = self._board_card_owners.get(card_id)
            if project_id is None:
                continue
            project = self._projects[project_id]
            if project.workspace_id != workspace_id or not project.board_enabled:
                continue
            card = self._board_cards[project_id][card_id].current
            column = next(
                column
                for column in self._board_columns[project_id].values()
                if column.id == card.column_id
            )
            states[card_id] = LinkedTaskState(card, column.label)
        return states

    def _require_task_link_membership(self, session_id: str, project_id: str) -> _Record:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if record.project_id != project_id:
            raise TaskChatProjectMismatch("session is outside the card's project")
        return record

    def _prepare_task_event(self, origin: TaskLinkOrigin, source: TaskLinkSource) -> TaskLinkEvent:
        return TaskLinkEvent(
            self._allocate_resource_id(self._task_event_ids),
            origin,
            self._clock.now().isoformat(),
            source.message_id,
        )

    def _write_task_link(
        self, project_id: str, card: BoardCard, source: TaskLinkSource, event: TaskLinkEvent
    ) -> None:
        key = (card.id, source.session_id)
        link = self._task_links.get(key)
        if link is None:
            link = TaskSessionLink(
                CardAddress(project_id, card.id),
                source.session_id,
                event.created_at,
                event.created_at,
                (),
            )
            self._task_cards_by_session.setdefault(source.session_id, set()).add(card.id)
            self._task_sessions_by_card.setdefault(card.id, set()).add(source.session_id)
        events = sorted((*link.events, event), key=lambda item: item.event_id)
        events.sort(key=lambda item: item.created_at, reverse=True)
        self._task_links[key] = replace(
            link,
            latest_at=max(link.latest_at, event.created_at),
            events=tuple(events),
        )
        self._task_operations.add((card.id, source.session_id, event.origin, source.operation_id))
        self._task_event_ids.add(event.event_id)
        record = self._sessions[source.session_id]
        if record.task_title_eligible:
            self._sessions[source.session_id] = replace(
                record,
                title=card.title,
                task_title_eligible=False,
                updated_at=max(record.updated_at, datetime.fromisoformat(event.created_at)),
            )

    @staticmethod
    def _task_chat_key(request: TaskChatRequest) -> tuple[str, Author, str]:
        return request.session_id, request.actor, request.request_id

    def _task_chat_receipt(self, request: TaskChatRequest) -> TaskChatReceipt | None:
        receipt = self._task_chat_receipts.get(self._task_chat_key(request))
        if receipt is not None and receipt.request != request:
            raise TaskChatRequestConflict("request identifier already used with different input")
        return receipt

    async def get_task_chat_receipt(self, request: TaskChatRequest) -> TaskChatReceipt | None:
        self._board_card_record(request.workspace_id, request.card.project_id, request.card.card_id)
        return self._task_chat_receipt(request)

    async def admit_task_chat(
        self,
        request: TaskChatRequest,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
        selected_recipients: Sequence[str] = (),
        queued_turns: Sequence[Turn] = (),
    ) -> TaskChatAdmission:
        project_id = request.card.project_id
        card = self._board_card_record(
            request.workspace_id, project_id, request.card.card_id
        ).current
        if (receipt := self._task_chat_receipt(request)) is not None:
            return TaskChatAdmission(receipt, None)
        validate_task_chat_admission(request, turn, message)
        self._require_task_link_membership(request.session_id, project_id)
        source = TaskLinkSource(request.session_id, request.request_id, message.id)
        event = self._prepare_task_event(TaskLinkOrigin.TAKE_INTO_CHAT, source)
        message = replace(message, content=(TextPart(task_chat_text(card)),))
        work = None
        if request.track_work:
            roster = worker_roster(
                self._sessions[request.session_id].participants, tuple(selected_recipients)
            )
            worker = BoardWorker(
                self._ids.new_id(),
                BoardWorkerOrigin.TAKE_INTO_CHAT,
                event.created_at,
                request.actor,
                roster,
                request.session_id,
                turn.participant_id if len(roster) == 1 else None,
            )
            work = self._prepare_board_work(
                card, project_id, worker, turn_id=turn.id, input_message_id=message.id
            )
        # In-memory admission commits only after validation and does not yield.
        if selected_recipients:
            await self.admit_group_turn(
                turn,
                message,
                expected_count=expected_count,
                recipient_ids=selected_recipients,
                queued_turns=queued_turns,
            )
        else:
            await self.admit_turn(turn, message, expected_count=expected_count)
        columns = self._board_columns[project_id]
        if work is not None:
            self._commit_board_work(project_id, work)
        elif card.column_id == columns[ColumnRole.BACKLOG].id:
            self._write_board_card(
                project_id,
                replace(card, column_id=columns[ColumnRole.IN_PROGRESS].id, taker=request.actor),
            )
        else:
            self._record_board_event(project_id)
        self._write_task_link(project_id, card, source, event)
        receipt = TaskChatReceipt(request, turn, work.work.worker.id if work else None)
        self._task_chat_receipts[self._task_chat_key(request)] = receipt
        return TaskChatAdmission(receipt, message)

    async def get_board_relation_graph(
        self, workspace_id: str, project_id: str
    ) -> BoardRelationGraph:
        board = await self.get_board(workspace_id, project_id)
        index = self._board_relations.get(project_id)
        return BoardRelationGraph(board, tuple(index.links.values()) if index else ())

    def _prepare_relation(
        self,
        project_id: str,
        card: BoardCard,
        requested: RelationInput,
        source: TaskLinkSource | None,
        links: tuple[BoardRelation, ...],
        *,
        reserved_ids: set[str] | None = None,
    ) -> BoardRelation:
        cards = {id: record.current for id, record in self._board_cards[project_id].items()}
        cards[card.id] = card
        target = cards.get(requested.target_card_id)
        if target is None:
            raise BoardCardNotFound("card does not belong to the project board")
        worker_id = None
        if requested.source_worker_id and not any(
            worker.id == requested.source_worker_id for worker in target.active_workers
        ):
            raise BoardWorkerConflict("source worker is unavailable")
        if requested.source_result_id:
            result = next(
                (
                    r
                    for r in self._board_results.get(target.id, ())
                    if r.id == requested.source_result_id
                ),
                None,
            )
            if result is None:
                raise BoardResultNotFound("source result is unavailable")
            worker_id = result.worker.id if result.worker else None
        return new_relation(
            self._allocate_resource_id(
                self._board_relation_ids if reserved_ids is None else reserved_ids
            ),
            self._clock.now().isoformat(),
            project_id,
            card,
            target,
            requested,
            source,
            cards,
            links,
            result_worker_id=worker_id,
        )

    def _add_relation(self, link: BoardRelation) -> BoardRelation:
        index = self._board_relations.setdefault(link.project_id, MemoryRelationIndex())
        current, changed = index.insert(link)
        if changed:
            self._board_relation_ids.add(link.id)
            self._record_board_event(link.project_id)
        return current

    async def add_board_relation(
        self, workspace_id: str, project_id: str, addition: RelationAddition, source: TaskLinkSource
    ) -> BoardRelation:
        card = self._board_card_record(workspace_id, project_id, addition.card_id).current
        self._require_task_link_membership(source.session_id, project_id)
        if addition.relation.kind == RelationKind.DEPENDS_ON:
            raise ToolApprovalDecisionConflict("adding a dependency requires a relation review")
        return self._add_relation(
            self._prepare_relation(project_id, card, addition.relation, source, ())
        )

    async def prepare_relation_review(
        self,
        workspace_id: str,
        project_id: str,
        preview_id: str,
        change: RelationChange,
        source: TaskLinkSource,
        actor: Author,
        user: Author,
        *,
        project_name: str = "",
        agent_name: str = "",
    ) -> RelationReview:
        self._require_enabled_board(workspace_id, project_id)
        self._require_task_link_membership(source.session_id, project_id)
        index = self._board_relations.get(project_id)
        links = index.links if index else {}
        if isinstance(change, RelationAddition):
            if change.relation.kind != RelationKind.DEPENDS_ON:
                raise ValueError("only new dependencies require review")
            card = self._board_card_record(workspace_id, project_id, change.card_id).current
            link = self._prepare_relation(
                project_id, card, change.relation, source, tuple(links.values())
            )
        else:
            link = links.get(change.relation_id)
            if link is None:
                raise LookupError("relation is unavailable")
        left = self._board_card_record(workspace_id, project_id, link.subject_id)
        right = self._board_card_record(workspace_id, project_id, link.object_id)
        if preview_id in self._relation_reviews:
            raise ToolApprovalDecisionConflict("relation preview already exists")
        review = make_review(
            preview_id,
            workspace_id,
            actor,
            user,
            change,
            link,
            source,
            (left.current, left.revision),
            (right.current, right.revision),
            project_name=project_name,
            agent_name=agent_name,
        )
        self._relation_reviews[preview_id] = StoredRelationReview(review)
        self._board_relation_ids.add(link.id)
        return review

    async def get_relation_review(
        self, session_id: str, preview_id: str, user: Author
    ) -> RelationReview | None:
        stored = self._relation_reviews.get(preview_id)
        if stored is None or (stored.preview.source.session_id, stored.preview.user) != (
            session_id,
            user,
        ):
            return None
        return stored.preview

    async def resolve_relation_review(
        self, session_id: str, preview_id: str, user: Author, decision: str
    ) -> RelationResolution | None:
        review = await self.get_relation_review(session_id, preview_id, user)
        if review is None:
            return None
        validate_relation_decision(decision)
        stored = self._relation_reviews[preview_id]
        if (receipt := stored.replay(decision)) is not None:
            return receipt
        receipt = (
            RelationResolution(RelationOutcome.DENIED)
            if decision == "deny"
            else self._apply_relation_review(review)
        )
        self._relation_reviews[preview_id] = replace(stored, decision=decision, resolution=receipt)
        return receipt

    async def resolve_relation_approval(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
    ) -> RelationApprovalResolution | None:
        request = await self.get_tool_approval_request(session_id, request_id)
        if request is None or request.relation_preview is None:
            return None
        stored = self._relation_reviews.get(request_id)
        if stored is None or stored.preview.user != user:
            return None
        validate_relation_decision(decision)
        if preview_id != request.id:
            raise ValueError("the answer must match the relation preview")
        if request.status is not ToolApprovalRequestStatus.pending and not (
            request.status is ToolApprovalRequestStatus.answered and request.decision == decision
        ):
            raise ToolApprovalDecisionConflict(request.status.value)
        resolution = await self.resolve_relation_review(session_id, request_id, user, decision)
        if resolution is None:
            return None
        settled = resolution.outcome in (RelationOutcome.APPLIED, RelationOutcome.DENIED)
        self._tool_approval_requests[request_id] = replace(
            request,
            status=(
                ToolApprovalRequestStatus.answered if settled else ToolApprovalRequestStatus.failed
            ),
            decision=decision if settled else None,
            relation_outcome=resolution.outcome,
            relation_cycle=resolution.cycle,
            updated_at=updated_at,
        )
        return RelationApprovalResolution(
            request.relation_preview, resolution.outcome, resolution.cycle
        )

    def _apply_relation_review(self, review: RelationReview) -> RelationResolution:
        link = review.relation
        project_id = link.project_id
        try:
            self._require_task_link_membership(review.source.session_id, project_id)
            left = self._board_card_record(review.workspace_id, project_id, link.subject_id)
            right = self._board_card_record(review.workspace_id, project_id, link.object_id)
            index = self._board_relations.get(project_id)
            links = index.links if index else {}
            if isinstance(review.change, RelationAddition):
                cards = {id: row.current for id, row in self._board_cards[project_id].items()}
                validate_relation(
                    project_id, link.subject_id, link.object_id, link.kind, cards, links.values()
                )
        except BoardDependencyCycle as error:
            return RelationResolution(RelationOutcome.STALE, error.cycle)
        except (BoardUnavailable, LookupError, TaskChatProjectMismatch):
            return RelationResolution(RelationOutcome.STALE)
        if (left.revision, right.revision) != (review.subject_revision, review.object_revision):
            return RelationResolution(RelationOutcome.STALE)
        if isinstance(review.change, RelationAddition):
            self._add_relation(link)
        elif links.get(link.id) != link:
            return RelationResolution(RelationOutcome.STALE)
        else:
            index.remove(link)
            self._record_board_event(project_id)
        return RelationResolution(RelationOutcome.APPLIED)

    def _require_board_artifact_targets(
        self, project_id: str, artifacts: ArtifactBatch
    ) -> tuple[PreparedArtifact, ...]:
        if artifacts and not self._require_project(project_id).openspec_enabled:
            raise BoardUnavailable("project OpenSpec is disabled")
        return require_prepared_artifacts(project_id, artifacts)

    def _prepare_artifact_links(
        self,
        project_id: str,
        card_id: str,
        artifacts: tuple[PreparedArtifact, ...],
        source: TaskLinkSource | None,
    ) -> tuple[BoardArtifact, ...]:
        if not artifacts:
            return ()
        reserved = self._board_artifact_ids.copy()
        links: list[BoardArtifact] = []
        for artifact in artifacts:
            link = BoardArtifact(
                self._allocate_resource_id(reserved),
                project_id,
                card_id,
                None,
                artifact,
                artifact.requested.reference,
                self._clock.now(),
                source,
            )
            if duplicate_artifact(links, link) is None:
                reserved.add(link.id)
                links.append(link)
        return tuple(links)

    def _write_artifact_links(self, project_id: str, links: tuple[BoardArtifact, ...]) -> None:
        if links:
            index = self._board_artifacts.setdefault(project_id, MemoryArtifactIndex())
            for link in links:
                self._board_artifact_ids.add(link.id)
                index.insert(link)

    def _card_artifacts(self, project_id: str, card_id: str) -> tuple[BoardArtifact, ...]:
        index = self._board_artifacts.get(project_id)
        if index is None:
            return ()
        return tuple(
            sorted(
                (
                    index.links[item]
                    for (owner, _), ids in index.by_owner.items()
                    if owner == card_id
                    for item in ids
                ),
                key=lambda link: (link.created_at, link.id),
            )
        )

    async def list_board_artifacts(
        self, workspace_id: str, project_id: str, *, card_id: str | None = None
    ) -> tuple[BoardArtifact, ...]:
        self._require_enabled_board(workspace_id, project_id)
        if card_id is not None:
            self._board_card_record(workspace_id, project_id, card_id)
        index = self._board_artifacts.get(project_id)
        if index is None:
            return ()
        links = (
            index.links.values()
            if card_id is None
            else (
                index.links[identifier]
                for (owner, _), identifiers in index.by_owner.items()
                if owner == card_id
                for identifier in identifiers
            )
        )
        return tuple(sorted(links, key=lambda link: (link.created_at, link.id)))

    async def get_board_artifact_snapshot(
        self, workspace_id: str, project_id: str, change: str, *, archived: bool
    ) -> tuple[ProjectBoard, tuple[BoardArtifact, ...]]:
        board = await self.get_board(workspace_id, project_id)
        index = self._board_artifacts.get(project_id)
        if index is None:
            return board, ()
        links = (
            index.links[identifier] for identifier in index.by_change.get((archived, change), ())
        )
        return board, tuple(sorted(links, key=lambda link: (link.created_at, link.id)))

    async def attach_board_artifact(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        artifact: ArtifactInput | PreparedArtifact,
        origin: TaskLinkSource,
    ) -> BoardArtifact:
        self._board_card_record(workspace_id, project_id, card_id)
        self._require_task_link_membership(origin.session_id, project_id)
        (request,) = artifact_requests((artifact,))
        index = self._board_artifacts.setdefault(project_id, MemoryArtifactIndex())
        key = (origin.session_id, origin.operation_id)
        if prior := index.attach_receipts.get(key):
            return verify_attach_replay(prior[1], prior[0], card_id, request)
        prepared = self._require_board_artifact_targets(project_id, (artifact,))
        (candidate,) = self._prepare_artifact_links(project_id, card_id, prepared, origin)
        existing = (index.links[link_id] for link_id in index.by_owner.get((card_id, None), ()))
        existing_link = duplicate_artifact(existing, candidate)
        if existing_link is None:
            self._write_artifact_links(project_id, (candidate,))
            self._record_board_event(project_id)
        link = existing_link or candidate
        index.attach_receipts[key] = (request, link)
        return link

    async def remove_board_input_artifact(
        self, workspace_id: str, expected: BoardArtifact, *, card_revision: int
    ) -> bool:
        if expected.result_id is not None:
            raise ValueError("result artifact membership is immutable")
        record = self._board_card_record(workspace_id, expected.project_id, expected.card_id)
        index = self._board_artifacts.get(expected.project_id)
        if (
            index is None
            or record.revision != card_revision
            or index.links.get(expected.id) != expected
        ):
            return False
        index.remove(expected)
        self._record_board_event(expected.project_id)
        return True

    async def reconcile_board_artifacts(
        self, workspace_id: str, project_id: str, moves: tuple[ArtifactMove, ...], *, directory: str
    ) -> bool:
        self._require_enabled_board(workspace_id, project_id)
        project = self._require_project(project_id, workspace_id)
        index = self._board_artifacts.get(project_id)
        if index is None or not project.openspec_enabled or project.directory != directory:
            return False
        updates: dict[str, tuple[BoardArtifact, BoardArtifact]] = {}
        for move in moves:
            before = move.before
            if index.links.get(before.id) == before:
                updates[before.id] = before, before.archive(move.archive_name)
        for before, after in updates.values():
            index.remove(before)
            index.insert(after)
        if updates:
            self._record_board_event(project_id)
        return bool(updates)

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
        relations: tuple[RelationInput, ...] = (),
        artifacts: ArtifactBatch = (),
    ) -> BoardCard:
        self._require_enabled_board(workspace_id, project_id)
        if not creation_id.strip():
            raise ValueError("creation identifier must be nonblank")
        task_type = BoardTaskType(task_type)
        creations = self._board_creations[project_id]
        cards = self._board_cards[project_id]
        if source is not None:
            self._require_task_link_membership(source.session_id, project_id)
        requested_artifacts = artifact_requests(artifacts)
        if creation_id in creations:
            record = cards[creations[creation_id]]
            original = record.created
            if (
                original.title,
                original.description,
                original.task_type,
                record.initial_relations,
                record.initial_artifacts,
            ) != (
                title,
                description,
                task_type,
                tuple(relations),
                requested_artifacts,
            ):
                raise BoardCreationConflict("creation identifier already used with different input")
            return record.current
        event = None
        if source is not None:
            event = self._prepare_task_event(TaskLinkOrigin.CREATION, source)
        card = BoardCard(
            self._allocate_resource_id(self._board_card_ids),
            self._board_columns[project_id][ColumnRole.BACKLOG].id,
            title,
            description,
            task_type=task_type,
        )
        initial: dict[tuple[RelationKind, str, str, str], BoardRelation] = {}
        if relations:
            reserved_ids = self._board_relation_ids.copy()
            for requested in relations:
                link = self._prepare_relation(
                    project_id, card, requested, source, (), reserved_ids=reserved_ids
                )
                initial.setdefault(link.identity, link)
                reserved_ids.add(link.id)
        targets = self._require_board_artifact_targets(project_id, artifacts)
        prepared = self._prepare_artifact_links(project_id, card.id, targets, source)
        self._board_card_ids.add(card.id)
        self._board_card_owners[card.id] = project_id
        creations[creation_id] = card.id
        cards[card.id] = _BoardCardRecord(
            card, card, initial_relations=tuple(relations), initial_artifacts=requested_artifacts
        )
        self._write_artifact_links(project_id, prepared)
        if initial:
            index = self._board_relations.setdefault(project_id, MemoryRelationIndex())
            for link in initial.values():
                self._board_relation_ids.add(link.id)
                index.insert(link)
        if source is not None and event is not None:
            self._write_task_link(project_id, card, source, event)
        self._record_board_event(project_id)
        return card

    async def get_board_card_revision(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> tuple[BoardCard, int]:
        record = self._board_card_record(workspace_id, project_id, card_id)
        return record.current, record.revision

    async def get_board_card(self, workspace_id: str, project_id: str, card_id: str) -> BoardCard:
        return self._board_card_record(workspace_id, project_id, card_id).current

    def _write_board_card(
        self, project_id: str, updated: BoardCard, *, updated_at: str | None = None
    ) -> tuple[ToolApprovalRequest, ...]:
        cards = self._board_cards[project_id]
        record = cards[updated.id]
        if updated == record.current:
            return ()
        cards[updated.id] = replace(record, current=updated, revision=record.revision + 1)
        self._record_board_event(project_id)
        return self._close_board_reviews(
            project_id,
            card_id=updated.id,
            revision=record.revision,
            outcome=BoardEditOutcome.stale,
            updated_at=updated_at,
        )

    async def update_board_card_task_type(
        self, workspace_id: str, project_id: str, card_id: str, task_type: BoardTaskType
    ) -> BoardCard:
        record = self._board_card_record(workspace_id, project_id, card_id)
        updated = replace(record.current, task_type=BoardTaskType(task_type))
        self._write_board_card(project_id, updated)
        return updated

    def _move_board_card(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        action: BoardAction,
        taker: Author | None = None,
    ) -> BoardCard:
        card = self._board_card_record(workspace_id, project_id, card_id).current
        columns = self._board_columns[project_id]
        source = next(column for column in columns.values() if column.id == card.column_id)
        destination = columns[board_destination(source.role, action)]
        updated = replace(card, column_id=destination.id, taker=taker or card.taker)
        self._write_board_card(project_id, updated)
        return updated

    def _prepare_board_work(
        self,
        card: BoardCard,
        project_id: str,
        worker: BoardWorker,
        *,
        turn_id: str | None = None,
        input_message_id: str | None = None,
    ) -> BoardWorkStartReceipt:
        columns = self._board_columns[project_id]
        index = self._board_relations.get(project_id)
        if index:
            incident = index.incident(card.id)
            cards = {
                link.object_id: self._board_cards[project_id][link.object_id].current
                for link in incident
                if link.subject_id == card.id and link.kind == RelationKind.DEPENDS_ON
            }
            blockers = unresolved_prerequisites(
                project_id, card.id, columns[ColumnRole.DONE].id, cards, incident
            )
            if blockers:
                raise BoardDependencyBlocked(blockers)
        doing = columns[ColumnRole.IN_PROGRESS].id
        updated = card.start_work(worker, doing)
        work = BoardWork(
            worker,
            BoardWorkSnapshot(
                card.title,
                card.description,
                card.result_count,
                snapshot_relations(card.id, index.incident(card.id)) if index else (),
                tuple(
                    BoardWorkArtifact.capture(link)
                    for link in self._card_artifacts(project_id, card.id)
                ),
            ),
            turn_id,
            input_message_id,
        )
        return BoardWorkStartReceipt(updated, work)

    def _commit_board_work(self, project_id: str, receipt: BoardWorkStartReceipt) -> None:
        self._board_work[receipt.work.worker.id] = (project_id, receipt.card.id, receipt.work)
        self._write_board_card(project_id, receipt.card)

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
    ) -> BoardWorkStartReceipt:
        if not request_id.strip():
            raise ValueError("request ID must be nonblank")
        card = self._board_card_record(workspace_id, project_id, card_id).current
        origin = BoardWorkerOrigin.AGENT_TAKE if source is not None else BoardWorkerOrigin.TAKE
        key = (project_id, actor, origin, request_id)
        agent_member = None
        if source is not None:
            session = self._require_task_link_membership(source.session_id, project_id)
            if actor.kind == "agent":
                agent_member = board_agent_membership(
                    session.participants, participant_id, actor.id
                )
                if agent_member is None:
                    raise BoardWorkerConflict("acting agent membership is unavailable")
                participant_id = agent_member.id
        requested = (card.id, source.session_id if source else None, participant_id)
        if prior := self._board_start_receipts.get(key):
            original, previous = prior
            if original != requested:
                raise BoardWorkRequestConflict(
                    "request identifier already used with different input"
                )
            return previous
        if source is not None and agent_member is not None:
            existing = board_take_assignment(card, source.session_id, agent_member.id)
            if existing is not None:
                receipt = BoardWorkStartReceipt(card, self._board_work[existing.id][2], reused=True)
                self._board_start_receipts[key] = (requested, receipt)
                return receipt
        event = (
            self._prepare_task_event(TaskLinkOrigin.TAKE, source) if source is not None else None
        )
        worker = BoardWorker(
            self._ids.new_id(),
            origin,
            self._clock.now().isoformat(),
            actor,
            roster=worker_roster(
                (replace(agent_member, display_name=agent_member.display_name or agent_name),)
            )
            if agent_member is not None
            else (),
            session_id=source.session_id if source else None,
            participant_id=participant_id,
        )
        receipt = self._prepare_board_work(card, project_id, worker, turn_id=turn_id)
        if reconciliation is not None and await self.reconcile_board_artifacts(
            workspace_id, project_id, reconciliation.moves, directory=reconciliation.directory
        ):
            snapshot = replace(
                receipt.work.snapshot,
                artifacts=tuple(
                    BoardWorkArtifact.capture(link)
                    for link in self._card_artifacts(project_id, card.id)
                ),
            )
            receipt = replace(receipt, work=replace(receipt.work, snapshot=snapshot))
        self._commit_board_work(project_id, receipt)
        if source is not None and event is not None:
            self._write_task_link(project_id, card, source, event)
        self._board_start_receipts[key] = (requested, receipt)
        return receipt

    def _settle_board_work(
        self,
        project_id: str,
        card: BoardCard,
        worker_id: str,
        outcome: BoardWorkOutcome,
        summary: str,
        author: Author | None = None,
    ) -> BoardWorkFinishReceipt:
        columns = self._board_columns[project_id]
        updated = card.settle_work(
            worker_id,
            outcome,
            columns[ColumnRole.IN_PROGRESS].id,
            columns[ColumnRole.DONE].id,
        )
        worker = self._board_work[worker_id][2].worker
        result = BoardResult(
            self._ids.new_id(),
            project_id,
            card.id,
            self._clock.now().isoformat(),
            "text",
            author=author,
            summary=summary,
            outcome=outcome,
            worker=worker,
            sequence=updated.result_count,
        )
        self._board_results.setdefault(card.id, []).append(result)
        del self._board_work[worker_id]
        if index := self._board_relations.get(project_id):
            for link in index.incident(card.id):
                index.links[link.id] = link.resolve(project_id, card.id, worker_id, result.id)
        self._write_board_card(project_id, updated)
        return BoardWorkFinishReceipt(updated, result)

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
    ) -> BoardWorkFinishReceipt:
        if not request_id.strip() or not summary.strip():
            raise ValueError("request ID and summary must be nonblank")
        card = self._board_card_record(workspace_id, project_id, card_id).current
        if source is not None:
            self._require_task_link_membership(source.session_id, project_id)
        requested_artifacts = artifact_requests(artifacts)
        key = (project_id, actor, request_id)
        if prior := self._board_finish_receipts.get(key):
            original_summary, original_artifacts, previous = prior
            worker = previous.result.worker
            if (
                previous.card.id,
                worker.id if worker else None,
                original_summary,
                original_artifacts,
            ) != (
                card.id,
                worker_id,
                summary,
                requested_artifacts,
            ):
                raise BoardWorkRequestConflict(
                    "request identifier already used with different input"
                )
            return previous
        if artifacts and actor.kind != "agent":
            raise ValueError("only an agent can publish artifact outputs")
        targets = self._require_board_artifact_targets(project_id, artifacts)
        prepared = self._prepare_artifact_links(project_id, card_id, targets, source)
        receipt = self._settle_board_work(
            project_id,
            card,
            worker_id,
            BoardWorkOutcome.COMPLETED,
            summary,
            actor,
        )
        self._write_artifact_links(
            project_id, tuple(replace(link, result_id=receipt.result.id) for link in prepared)
        )
        self._board_finish_receipts[key] = (summary, requested_artifacts, receipt)
        return receipt

    async def get_turn_board_work(self, turn: Turn) -> tuple[BoardWork, ...]:
        return tuple(entry[2] for entry in self._turn_board_work(turn))

    async def list_board_assignments(
        self,
        workspace_id: str,
        project_id: str,
        session_id: str,
        agent_id: str,
        participant_id: str | None,
    ) -> tuple[BoardAssignment, ...]:
        self._require_enabled_board(workspace_id, project_id)
        session = self._require_task_link_membership(session_id, project_id)
        member = board_agent_membership(session.participants, participant_id, agent_id)
        if member is None:
            return ()
        columns = {col.id: col for col in self._board_columns[project_id].values()}
        cards = self._board_cards[project_id]
        assignments = []
        for owner, card_id, work in self._board_work.values():
            if owner == project_id and work.worker.is_assigned_to(session_id, member.id):
                card = cards[card_id].current
                assignments.append(
                    BoardAssignment(
                        card.id, card.title, card.task_type, columns[card.column_id], work.worker
                    )
                )
        return tuple(assignments)

    def _turn_board_work(self, turn: Turn) -> tuple[tuple[str, str, BoardWork], ...]:
        return tuple(
            (project_id, card_id, work)
            for project_id, card_id, work in self._board_work.values()
            if work.worker.session_id == turn.session_id
            and (
                work.turn_id == turn.id
                or (
                    work.input_message_id is not None
                    and work.input_message_id == turn.input_message_id
                )
            )
        )

    async def list_board_work_results(
        self,
        session_id: str,
        worker_id: str,
        *,
        after: int | None = None,
        limit: int = 50,
        newest: bool = False,
        board_scope: tuple[str, str] | None = None,
    ) -> BoardWorkResultPage:
        if not 1 <= limit <= 200 or (after is not None and after < 0):
            raise ValueError("invalid task snapshot page")
        entry = self._board_work.get(worker_id)
        if entry is None or entry[2].worker.session_id != session_id:
            raise BoardWorkerConflict("worker does not belong to this session")
        project_id, card_id, work = entry
        if board_scope is not None:
            if project_id != board_scope[1]:
                raise BoardWorkerConflict("worker does not belong to this project")
            self._require_enabled_board(*board_scope)
            self._require_task_link_membership(session_id, project_id)
        history = self._board_results.get(card_id, [])
        start, ceiling = after or 0, work.snapshot.result_ceiling
        if newest:
            items = tuple(reversed(history[max(start, ceiling - limit) : ceiling]))
        else:
            items = tuple(history[start : min(start + limit, ceiling)])
        result_ids = {item.id for item in items}
        return BoardWorkResultPage(
            items,
            str(items[-1].sequence) if ceiling - start > limit else None,
            tuple(
                link
                for link in work.snapshot.artifacts
                if link.result_id is None or link.result_id in result_ids
            ),
        )

    def _settle_turn_board_work(
        self,
        turn: Turn,
        status: str,
        *,
        group_complete: bool = False,
        group_stopped: bool = False,
    ) -> None:
        if status == "finished" and not group_complete:
            return
        for project_id, card_id, work in self._turn_board_work(turn):
            outcome = status
            if work.input_message_id is not None:
                session = self._sessions.get(turn.session_id)
                if session is not None:
                    statuses = {
                        self._turns[turn_id].status
                        for turn_id in session.pending_turn_ids
                        if turn_id in self._turns
                        and self._turns[turn_id].input_message_id == work.input_message_id
                    }
                    if statuses & {"pending", "running"}:
                        continue
                    if group_complete and not group_stopped and statuses:
                        outcome = next(
                            item for item in ("finished", "cancelled", "failed") if item in statuses
                        )
            if outcome in {"failed", "cancelled"}:
                card = self._board_cards[project_id][card_id].current
                summary = (
                    "The associated execution was cancelled."
                    if outcome == "cancelled"
                    else "The associated execution failed."
                )
                self._settle_board_work(
                    project_id, card, work.worker.id, BoardWorkOutcome(outcome), summary
                )

    async def list_card_results(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        *,
        limit: int = 50,
        before: int | None = None,
    ) -> Page[BoardResult]:
        if not 1 <= limit <= 200 or (before is not None and before < 1):
            raise ValueError("invalid result page")
        card = self._board_card_record(workspace_id, project_id, card_id).current
        history = self._board_results.get(card.id, [])
        upper = len(history) if before is None else min(before - 1, len(history))
        lower = max(upper - limit, 0)
        items = tuple(reversed(history[lower:upper]))
        return Page(items, str(items[-1].sequence) if lower else None)

    async def list_board_previews(
        self,
        workspace_id: str,
        project_id: str,
        *,
        card_ids: tuple[str, ...] | None = None,
    ) -> dict[str, BoardCollectionPreview]:
        self._require_enabled_board(workspace_id, project_id)
        if card_ids is None:
            card_ids = tuple(self._board_cards.get(project_id, {}))
        previews = {}
        for card_id in card_ids:
            self._board_card_record(workspace_id, project_id, card_id)
            history = self._board_results.get(card_id, ())
            previews[card_id] = BoardCollectionPreview(
                tuple(BoardResultPreview.from_result(item) for item in reversed(history[-3:]))
            )
        sequence = {
            result.id: result.sequence
            for card_id in card_ids
            for result in self._board_results.get(card_id, ())
        }
        index = self._board_artifacts.get(project_id)
        if index is not None:
            outputs = sorted(
                (
                    link
                    for link in index.links.values()
                    if link.result_id is not None
                    and link.card_id in previews
                    and link.result_id in sequence
                ),
                key=lambda link: (-(sequence[link.result_id] or 0), link.created_at, link.id),
            )
            counts = Counter(link.card_id for link in outputs)
            selected: dict[str, list[BoardArtifact]] = {}
            for link in outputs:
                bucket = selected.setdefault(link.card_id, [])
                if len(bucket) < 3:
                    bucket.append(link)
            for card_id, count in counts.items():
                previews[card_id] = BoardCollectionPreview(
                    previews[card_id].recent_results, count, tuple(selected[card_id])
                )
        return previews

    async def take_board_card(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        taker: Author,
        *,
        source: TaskLinkSource | None = None,
    ) -> BoardCard:
        event = None
        if source is not None:
            self._require_task_link_membership(source.session_id, project_id)
            if (
                card_id,
                source.session_id,
                TaskLinkOrigin.TAKE,
                source.operation_id,
            ) in self._task_operations:
                return self._board_card_record(workspace_id, project_id, card_id).current
            event = self._prepare_task_event(TaskLinkOrigin.TAKE, source)
        card = self._move_board_card(workspace_id, project_id, card_id, BoardAction.TAKE, taker)
        if source is not None and event is not None:
            self._write_task_link(project_id, card, source, event)
        return card

    async def finish_board_card(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> BoardCard:
        return self._move_board_card(workspace_id, project_id, card_id, BoardAction.FINISH)

    async def bind_project_legacy_scope(self, project_id: str, scope_id: str) -> Project:
        self._ensure_open()
        project = self._require_project(project_id)
        if any(
            other.id != project_id and other.legacy_scope_id == scope_id
            for other in self._projects.values()
        ):
            raise ProjectConflict(scope_id)
        if project.legacy_scope_id not in (None, scope_id):
            raise ProjectConflict(project.legacy_scope_id)
        updated = replace(project, legacy_scope_id=scope_id)
        self._projects[project_id] = updated
        return updated

    def _require_skill(self, skill_id: str) -> Skill:
        try:
            return self._skills[skill_id]
        except KeyError:
            raise SkillNotFound(skill_id) from None

    async def create_skill(self, skill: Skill) -> Skill:
        self._ensure_open()
        if skill.id in self._skills:
            raise SkillConflict(skill.id, "identity already exists")
        self._skills[skill.id] = skill
        return skill

    def _require_available_skill_name(self, skill: Skill) -> None:
        if any(
            other.id != skill.id and other.name.strip() == skill.name
            for other in self._skills.values()
        ):
            raise SkillNameConflict(skill.id)

    async def create_managed_skill(self, skill: Skill) -> Skill:
        self._ensure_open()
        skill = replace(skill, name=skill.name.strip())
        self._require_available_skill_name(skill)
        return await self.create_skill(skill)

    async def install_managed_skill(self, skill: Skill, *, expected: Skill | None = None) -> Skill:
        self._ensure_open()
        skill = replace(skill, name=skill.name.strip())
        if expected is None:
            if skill.id in self._skills:
                raise SkillConflict(skill.id, "identity already exists")
            self._require_available_skill_name(skill)
            self._skills[skill.id] = skill
            return skill
        current = self._require_skill(expected.id)
        if skill.id != expected.id or current != expected:
            raise SkillConflict(expected.id, "changed since installation preview")
        skill = replace(skill, project_label=current.project_label)
        self._require_available_skill_name(skill)
        self._skills[skill.id] = skill
        return skill

    async def patch_skill(self, skill_id: str, update: Callable[[Skill], Skill]) -> Skill:
        self._ensure_open()
        current = self._require_skill(skill_id)
        updated = update(current)
        if updated.id != current.id:
            raise ValueError("a skill edit cannot change its ID")
        updated = replace(updated, name=updated.name.strip())
        if current.name.strip() != updated.name:
            self._require_available_skill_name(updated)
        self._skills[skill_id] = updated
        return updated

    async def list_skill_metadata(self) -> tuple[SkillMetadata, ...]:
        self._ensure_open()
        return tuple(SkillMetadata(s.id, s.name, s.description) for s in self._skills.values())

    async def list_skills_page(
        self, limit: int = 50, cursor: str | None = None, *, sort: str | None = None
    ) -> Page[Skill]:
        self._ensure_open()
        if not 1 <= limit <= 200:
            raise ValueError("skill page limit must be between 1 and 200")
        if sort == "name":
            page = name_id_page(((s.id, s.name) for s in self._skills.values()), limit, cursor)
            return Page(tuple(self._skills[id_] for id_ in page.items), page.cursor)
        after = cursor if cursor is not None else ""
        ids = sorted(skill_id for skill_id in self._skills if skill_id > after)
        return Page(
            items=tuple(self._skills[skill_id] for skill_id in ids[:limit]),
            cursor=ids[limit - 1] if len(ids) > limit else None,
        )

    async def get_skill(self, skill_id: str) -> Skill:
        self._ensure_open()
        return self._require_skill(skill_id)

    async def list_skills(self) -> tuple[Skill, ...]:
        self._ensure_open()
        return tuple(self._skills[skill_id] for skill_id in sorted(self._skills))

    async def update_skill(self, skill: Skill) -> Skill:
        self._ensure_open()
        current = self._require_skill(skill.id)
        skill = replace(
            skill,
            files=skill.files or current.files,
            provenance=skill.provenance or current.provenance,
        )
        self._skills[skill.id] = skill
        return skill

    async def replace_imported_skill(self, skill: Skill) -> Skill:
        self._ensure_open()
        self._require_skill(skill.id)
        self._skills[skill.id] = skill
        return skill

    async def get_integrations(
        self, ids: tuple[str, ...], *, include_skills: bool = False
    ) -> dict[str, tuple[IntegrationSettings, Skill | None]]:
        self._ensure_open()
        captured = {}
        for integration_id in ids:
            settings = self._integrations.get(integration_id)
            if settings is not None:
                skill = (
                    self._require_skill(settings.skill_id)
                    if include_skills and settings.skill_id
                    else None
                )
                captured[integration_id] = (settings, skill)
        return captured

    async def patch_integration(
        self,
        integration_id: str,
        update: Callable[[IntegrationSettings | None], IntegrationSettings],
    ) -> IntegrationSettings:
        self._ensure_open()
        settings = update(self._integrations.get(integration_id))
        if settings.skill_id is not None:
            self._require_skill(settings.skill_id)
        self._integrations[integration_id] = settings
        return settings

    async def patch_integration_body(
        self, integration_id: str, update: Callable, body: str | None, skill_name: str
    ) -> tuple[IntegrationSettings, Skill | None]:
        current = self._integrations.get(integration_id)
        settings = update(current)
        skill = None
        if body is None or not body.strip():
            settings = replace(settings, skill_id=None)
        elif settings.skill_id is not None:
            skill = replace(self._require_skill(settings.skill_id), body=body)
            self._skills[skill.id] = skill
        else:
            skill = Skill(self._ids.new_id(), skill_name, skill_name, body)
            if any(item.name.strip() == skill.name for item in self._skills.values()):
                raise SkillNameConflict(skill.id)
            self._skills[skill.id] = skill
            settings = replace(settings, skill_id=skill.id)
        self._integrations[integration_id] = settings
        return settings, skill

    async def delete_skill(self, skill_id: str) -> None:
        self._ensure_open()
        self._require_skill(skill_id)
        if any(skill_id in agent.skill_ids for agent in self._agents.values()):
            raise SkillConflict(skill_id, "still attached to an agent")
        if any(settings.skill_id == skill_id for settings in self._integrations.values()):
            raise SkillConflict(skill_id, "still attached to an integration")
        del self._skills[skill_id]

    def _require_agent(self, agent_id: str) -> Agent:
        try:
            agent = self._agents[agent_id]
        except KeyError:
            raise AgentNotFound(agent_id) from None
        return self._capture_role(agent)

    def _capture_role(self, agent: Agent) -> Agent:
        role_id = agent.role_settings.role_id if agent.role_settings is not None else None
        return replace(agent, role=self._require_role(role_id) if role_id is not None else None)

    async def create_agent(
        self, agent: Agent, *, resolve_attachments: ResolveSkillAttachments | None = None
    ) -> Agent:
        self._ensure_open()
        if agent.id in self._agents:
            raise AgentConflict(agent.id, "identity already exists")
        agent = replace(agent, name=agent.name.strip())
        if resolve_attachments is not None:
            agent = resolve_attachments(agent, tuple(self._skills.values()))
        self._require_available_agent_name(agent)
        for skill_id in agent.skill_ids:
            self._require_skill(skill_id)
        self._validate_role_membership(agent)
        self._agents[agent.id] = agent
        return self._capture_role(agent)

    def _require_available_agent_name(self, agent: Agent) -> None:
        if agent.archived:
            return
        if any(
            other.id != agent.id and not other.archived and other.name.strip() == agent.name
            for other in self._agents.values()
        ):
            raise AgentNameConflict(agent.id)

    async def get_agent(self, agent_id: str) -> Agent:
        return self._require_agent(agent_id)

    async def list_agents(
        self,
        limit: int = 50,
        cursor: str | None = None,
        *,
        workspace_id: str | None = None,
        sort: str | None = None,
    ) -> Page[Agent]:
        self._ensure_open()
        if not 1 <= limit <= 200:
            raise ValueError("agent page limit must be between 1 and 200")
        if sort == "name":
            page = name_id_page(
                (
                    (a.id, a.name)
                    for a in self._agents.values()
                    if a.is_eligible_in_workspace(workspace_id)
                ),
                limit,
                cursor,
            )
            return Page(tuple(self._require_agent(id_) for id_ in page.items), page.cursor)
        after = cursor if cursor is not None else ""
        ids = sorted(
            agent.id
            for agent in self._agents.values()
            if agent.id > after and agent.is_eligible_in_workspace(workspace_id)
        )
        return Page(
            items=tuple(self._require_agent(agent_id) for agent_id in ids[:limit]),
            cursor=ids[limit - 1] if len(ids) > limit else None,
        )

    async def update_agent(self, agent: Agent) -> Agent:
        self._ensure_open()
        current = self._require_agent(agent.id)
        return self._replace_agent(current, replace(agent, archived=current.archived))

    async def patch_agent(
        self,
        agent_id: str,
        update: Callable[[Agent], Agent],
        *,
        resolve_attachments: ResolveSkillAttachments | None = None,
    ) -> Agent:
        self._ensure_open()
        current = self._require_agent(agent_id)
        if current.archived:
            raise AgentArchived(agent_id)
        proposed = current
        if resolve_attachments is not None:
            proposed = resolve_attachments(current, tuple(self._skills.values()))
        return self._replace_agent(current, update(proposed))

    def _replace_agent(self, current: Agent, updated: Agent) -> Agent:
        if updated.id != current.id or updated.archived != current.archived:
            raise ValueError("an agent edit cannot change its ID or archival state")
        if updated.name != current.name:
            updated = replace(updated, name=updated.name.strip())
            if updated.name != current.name.strip():
                self._require_available_agent_name(updated)
        for skill_id in updated.skill_ids:
            self._require_skill(skill_id)
        self._validate_role_membership(updated)
        self._agents[updated.id] = updated
        return self._capture_role(updated)

    def _require_role(self, role_id: RoleId) -> AgentRole:
        self._ensure_open()
        try:
            return self._roles[role_id]
        except KeyError:
            raise RoleNotFound(role_id) from None

    def _validate_role_membership(self, agent: Agent) -> None:
        role_id = agent.role_settings.role_id if agent.role_settings is not None else None
        if role_id is not None and self._require_role(role_id).archived:
            raise RoleArchived(role_id)

    def _write_role(self, role: AgentRole) -> AgentRole:
        if not role.archived and any(
            other.id != role.id and not other.archived and other.name == role.name
            for other in self._roles.values()
        ):
            raise RoleNameConflict()
        self._roles[role.id] = role
        return role

    async def create_role(self, role: AgentRole) -> AgentRole:
        self._ensure_open()
        if role.id in self._roles:
            raise ValueError("Role identity already exists")
        return self._write_role(role)

    async def get_role(self, role_id: RoleId) -> AgentRole:
        return self._require_role(role_id)

    async def list_roles(
        self,
        limit: int,
        cursor: str | None,
        *,
        include_archived: bool = False,
        sort: str | None = None,
    ) -> Page[AgentRole]:
        self._ensure_open()
        if not 1 <= limit <= 200:
            raise ValueError("Role page limit must be between 1 and 200")
        if sort == "name":
            page = name_id_page(
                (
                    (r.id, r.name)
                    for r in self._roles.values()
                    if include_archived or not r.archived
                ),
                limit,
                cursor,
            )
            return Page(tuple(self._roles[id_] for id_ in page.items), page.cursor)
        ids = sorted(
            role.id
            for role in self._roles.values()
            if role.id > (cursor or "") and (include_archived or not role.archived)
        )
        return Page(
            tuple(self._roles[role_id] for role_id in ids[:limit]),
            ids[limit - 1] if len(ids) > limit else None,
        )

    async def patch_role(
        self, role_id: RoleId, update: Callable[[AgentRole], AgentRole]
    ) -> AgentRole:
        current = self._require_role(role_id)
        if current.archived:
            raise RoleArchived(role_id)
        updated = update(current)
        if updated.id != role_id or updated.archived:
            raise ValueError("A role edit cannot change its ID or archive state")
        return self._write_role(updated)

    async def duplicate_role(self, role_id: RoleId, new_id: RoleId, name: str) -> AgentRole:
        source = self._require_role(role_id)
        return await self.create_role(AgentRole(new_id, name, source.overrides))

    async def archive_role(self, role_id: RoleId) -> AgentRole:
        current = self._require_role(role_id)
        if any(
            agent.role_settings is not None and agent.role_settings.role_id == role_id
            for agent in self._agents.values()
        ):
            raise RoleInUse(role_id)
        return self._write_role(replace(current, archived=True))

    async def restore_role(self, role_id: RoleId, name: str | None = None) -> AgentRole:
        role = self._require_role(role_id)
        if not role.archived:
            return role
        return self._write_role(
            replace(role, name=role.name if name is None else name, archived=False)
        )

    async def list_role_agents(
        self, role_id: RoleId, limit: int, cursor: str | None, *, sort: str | None = None
    ) -> Page[AgentRoleReference]:
        self._require_role(role_id)
        if not 1 <= limit <= 200:
            raise ValueError("Reference page limit must be between 1 and 200")
        if sort == "name":
            page = name_id_page(
                (
                    (a.id, a.name)
                    for a in self._agents.values()
                    if a.role_settings is not None and a.role_settings.role_id == role_id
                ),
                limit,
                cursor,
            )
            agents = (self._agents[id_] for id_ in page.items)
            return Page(
                tuple(AgentRoleReference(a.id, a.name, a.workspace_id, a.archived) for a in agents),
                page.cursor,
            )
        matching = sorted(
            (
                agent
                for agent in self._agents.values()
                if agent.id > (cursor or "")
                and agent.role_settings is not None
                and agent.role_settings.role_id == role_id
            ),
            key=lambda agent: agent.id,
        )
        return Page(
            tuple(
                AgentRoleReference(agent.id, agent.name, agent.workspace_id, agent.archived)
                for agent in matching[:limit]
            ),
            matching[limit - 1].id if len(matching) > limit else None,
        )

    async def archive_agent(self, agent_id: str) -> Agent:
        self._ensure_open()
        archived = replace(self._require_agent(agent_id), archived=True)
        self._agents[agent_id] = archived
        return archived

    async def delete_agent(self, agent_id: str) -> None:
        self._ensure_open()
        self._require_agent(agent_id)
        if any(record.agent_id == agent_id for record in self._sessions.values()):
            raise AgentConflict(agent_id, "still has sessions")
        del self._agents[agent_id]
        self._inline_successors = {
            predecessor: successor
            for predecessor, successor in self._inline_successors.items()
            if successor != agent_id
        }

    async def create(
        self,
        agent: AgentConfig,
        title: str | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
        role_ids: Sequence[str] = (),
    ) -> Session:
        self._ensure_open()
        selected_role_ids = self._validated_role_ids(role_ids)
        agent_scope = agent.workspace_id
        if project_id is not None:
            self._require_project(project_id).require_workspace(workspace_id)
            if agent.workspace_id not in (None, workspace_id):
                raise AgentNotFound(agent.id)
            agent_scope = workspace_id
        session_id = self._allocate_resource_id(self._session_ids)
        successor_id = self._inline_successors.get(agent.id)
        successor = self._agents.get(successor_id) if successor_id is not None else None
        if successor is not None and not successor.archived:
            if successor.is_eligible_in_workspace(agent_scope):
                agent = replace(agent, id=successor.id)
                self._agents[successor.id] = self._agent_record(agent, successor)
                return self._insert_session(
                    successor.id, title, project_id, selected_role_ids, session_id=session_id
                )

        current = self._agents.get(agent.id)
        if current is not None and not current.archived:
            if current.is_eligible_in_workspace(agent_scope):
                self._agents[agent.id] = self._agent_record(agent, current)
                if successor is not None and not successor.archived:
                    del self._inline_successors[agent.id]
                return self._insert_session(
                    agent.id, title, project_id, selected_role_ids, session_id=session_id
                )
            if project_id is not None:
                raise AgentNotFound(agent.id)

        snapshot = agent if current is None else replace(agent, id=self._ids.new_id())
        if snapshot.id in self._agents:
            raise AgentConflict(snapshot.id, "identity already exists")
        record = self._agent_record(snapshot)
        self._agents[snapshot.id] = record
        if current is not None:
            self._inline_successors[agent.id] = snapshot.id
        elif successor is not None and not successor.archived:
            del self._inline_successors[agent.id]
        return self._insert_session(
            snapshot.id, title, project_id, selected_role_ids, session_id=session_id
        )

    @staticmethod
    def _agent_record(config: AgentConfig, current: Agent | None = None) -> Agent:
        record = Agent.from_snapshot(config)
        if current is not None:
            record = replace(
                record,
                project_label=current.project_label,
                archived=current.archived,
                skill_ids=current.skill_ids,
                workspace_id=current.workspace_id,
                skill_names=current.skill_names,
                skill_attachments=current.skill_attachments,
                integration_ids=current.integration_ids,
                memory_tools=current.memory_tools,
                memory_save_on_events=current.memory_save_on_events,
                system_information_enabled=current.system_information_enabled,
                change_plans_enabled=current.change_plans_enabled,
                capability_ceiling=current.capability_ceiling,
            )
        return record

    def _resolved_agent(self, agent_id: str) -> AgentConfig:
        agent = self._require_agent(agent_id)
        skills = tuple(self._require_skill(skill_id) for skill_id in agent.skill_ids)
        return agent.snapshot(skills=skills)

    async def create_for_agent(
        self,
        agent_id: str,
        title: str | None = None,
        *,
        backend_models: Mapping[str, str] | None = None,
        workspace_id: str | None = None,
        project_id: str | None = None,
        role_ids: Sequence[str] = (),
    ) -> Session:
        self._ensure_open()
        selected_role_ids = self._validated_role_ids(role_ids)
        agent = self._require_agent(agent_id)
        if not agent.is_eligible_in_workspace(workspace_id):
            raise AgentNotFound(agent_id)
        if agent.archived:
            raise AgentArchived(agent_id)
        if project_id is not None:
            self._require_project(project_id).require_workspace(workspace_id)
        return self._insert_session(agent_id, title, project_id, selected_role_ids)

    async def create_group_for_agents(
        self,
        agent_participants: Sequence[SessionAgentMemberConfig],
        title: str | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
        group_mentions: bool = False,
    ) -> Session:
        self._ensure_open()
        members = tuple(agent_participants)
        if not 1 <= len(members) <= 4:
            raise ValueError("a group requires one to four agent participants")
        names = tuple(member.display_name.casefold() for member in members)
        if len(set(names)) != len(names):
            raise ValueError("agent participant display names must be distinct")
        if project_id is not None:
            self._require_project(project_id).require_workspace(workspace_id)
        for member in members:
            agent = self._require_agent(member.agent_id)
            if not agent.is_eligible_in_workspace(workspace_id):
                raise AgentNotFound(member.agent_id)
            if agent.archived:
                raise AgentArchived(member.agent_id)
            self._validated_role_ids(member.role_ids)
        if len(members) > 1:
            candidates = tuple(
                SessionParticipant(
                    id=f"validation-{index}",
                    kind="agent",
                    agent_id=member.agent_id,
                    role_ids=member.role_ids,
                    display_name=member.display_name,
                )
                for index, member in enumerate(members)
            )
            if not mention_eligible(candidates):
                raise ValueError("group mentions require at least two eligible participant names")
        return self._insert_session(
            members[0].agent_id,
            title,
            project_id,
            members=members,
        )

    async def resolve_agent_for_participant(
        self, session_id: str, participant_id: str
    ) -> AgentConfig:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        participant = next(
            (item for item in record.participants if item.id == participant_id), None
        )
        if participant is None or participant.kind != "agent":
            raise ParticipantReferenceError(participant_id, session_id)
        return self._resolved_agent(participant.agent_id)

    def _validated_role_ids(self, role_ids: Sequence[str]) -> tuple[str, ...]:
        """Deduplicate in first occurrence order and require every role to be active."""
        selected = tuple(dict.fromkeys(role_ids))
        for role_id in selected:
            if self._require_role(role_id).archived:
                raise RoleArchived(role_id)
        return selected

    def _insert_session(
        self,
        agent_id: str,
        title: str | None,
        project_id: str | None,
        role_ids: tuple[str, ...] = (),
        *,
        members: Sequence[SessionAgentMemberConfig] | None = None,
        session_id: str | None = None,
    ) -> Session:
        session_id = session_id or self._allocate_resource_id(self._session_ids)
        now = self._clock.now()
        if members is None:
            agent_members = (
                SessionParticipant(
                    id=self._ids.new_id(), kind="agent", agent_id=agent_id, role_ids=role_ids
                ),
            )
        else:
            agent_members_list = []
            for member in members:
                agent = self._agents[member.agent_id]
                assigned = (
                    (agent.role_settings.role_id,)
                    if agent.role_settings is not None and agent.role_settings.role_id is not None
                    else ()
                )
                role_labels = tuple(
                    role.name
                    for role_id in (*assigned, *member.role_ids)
                    if (role := self._roles.get(RoleId(role_id))) is not None and not role.archived
                )
                agent_members_list.append(
                    SessionParticipant(
                        id=self._ids.new_id(),
                        kind="agent",
                        agent_id=member.agent_id,
                        role_ids=member.role_ids,
                        display_name=member.display_name,
                        role_labels=role_labels,
                    )
                )
            agent_members = tuple(agent_members_list)
        participants = (SessionParticipant(id=self._ids.new_id(), kind="user"), *agent_members)
        record = _Record(
            id=session_id,
            agent_id=agent_id,
            title=title or "",
            task_title_eligible=title is None,
            messages=(),
            created_at=now,
            updated_at=now,
            project_id=project_id,
            participants=participants,
            selected_participant_ids=tuple(member.id for member in agent_members),
        )
        self._session_ids.add(session_id)
        self._sessions[session_id] = record
        return Session(
            id=session_id,
            agent=self._resolved_agent(agent_id),
            agent_id=agent_id,
            project_id=project_id,
            title=title or "",
            messages=(),
            created_at=now.isoformat(),
            updated_at=now.isoformat(),
            participants=participants,
            selected_participant_ids=record.selected_participant_ids
            or tuple(member.id for member in record.participants if member.kind == "agent"),
        )

    async def get_participant_state(self, session_id: str, participant_id: str) -> ParticipantState:
        self._ensure_open()
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if participant_id not in record.participant_ids():
            raise ParticipantReferenceError(participant_id, session_id)
        return record.participant_state.get(participant_id, ParticipantState())

    async def enqueue_system_input(self, item: DeferredSystemInput) -> bool:
        if item.session_id not in self._sessions:
            raise SessionNotFound(item.session_id)
        key = (item.session_id, item.delivery_id)
        if key in self._system_inputs:
            return False
        self._system_inputs[key] = (item, None)
        return True

    async def pending_system_inputs(self, session_id: str) -> tuple[DeferredSystemInput, ...]:
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        return tuple(
            item
            for (owner, _), (item, delivered_at) in self._system_inputs.items()
            if owner == session_id and delivered_at is None
        )

    async def mark_system_input_delivered(
        self, session_id: str, delivery_id: str, delivered_at: str
    ) -> bool:
        for key, (item, current) in self._system_inputs.items():
            if key[0] == session_id and item.delivery_id == delivery_id and current is None:
                self._system_inputs[key] = (item, delivered_at)
                return True
        return False

    async def get(self, session_id: str) -> Session:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        return Session(
            id=record.id,
            agent=self._resolved_agent(record.agent_id),
            agent_id=record.agent_id,
            project_id=record.project_id,
            title=record.title,
            messages=record.messages,
            created_at=record.created_at.isoformat(),
            updated_at=record.updated_at.isoformat(),
            compaction=record.compaction,
            panel=record.panel,
            participants=record.participants,
            selected_participant_ids=record.selected_participant_ids
            or tuple(member.id for member in record.participants if member.kind == "agent"),
            pending_turns=tuple(
                self._turns[turn_id]
                for turn_id in record.pending_turn_ids
                if turn_id in self._turns and self._turns[turn_id].status == "pending"
            ),
            cancelled_turns=tuple(
                self._turns[turn_id]
                for turn_id in record.pending_turn_ids
                if turn_id in self._turns
                and self._turns[turn_id].status == "cancelled"
                and self._turns[turn_id].started_at is None
            ),
            turn_inputs=tuple(
                (turn.id, turn.input_message_id)
                for turn in self._turns.values()
                if turn.session_id == record.id and turn.input_message_id is not None
            ),
        )

    @staticmethod
    def _require_known_participant(record: _Record, message: Message) -> None:
        participant_id = getattr(message, "participant_id", None)
        if participant_id is not None and participant_id not in record.participant_ids():
            raise ParticipantReferenceError(participant_id, record.id)

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> Sequence[Message]:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if self._compaction_reserved(session_id):
            raise SessionConflict(session_id, len(record.messages), len(record.messages))
        if expected_count is not None and len(record.messages) != expected_count:
            raise SessionConflict(session_id, expected_count, len(record.messages))
        for message in messages:
            self._require_known_participant(record, message)
            turn = self._turns.get(getattr(message, "turn_id", None))
            if turn is not None and (turn.session_id != session_id or turn.status != "running"):
                raise SessionConflict(session_id, len(record.messages), len(record.messages))
        now = self._clock.now()
        stored: list[Message] = []
        for message in messages:
            stored.append(stored_message(message, now.isoformat()))
        updated = replace(record, messages=record.messages + tuple(stored), updated_at=now)
        self._sessions[session_id] = updated
        return stored

    async def record_tool_call_approval(
        self, session_id: str, call_id: str, approval_id: str
    ) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        matches = 0
        messages: list[Message] = []
        for message in record.messages:
            if isinstance(message, AssistantMessage):
                calls = tuple(
                    replace(call, approval_id=approval_id) if call.id == call_id else call
                    for call in message.tool_calls
                )
                if calls != message.tool_calls:
                    matches += sum(call.id == call_id for call in message.tool_calls)
                    message = replace(message, tool_calls=calls)
            messages.append(message)
        if matches != 1:
            return False
        self._sessions[session_id] = replace(record, messages=tuple(messages))
        return True

    async def append_model_step(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        message: AssistantMessage,
        *,
        expected_count: int,
        context_size_bytes: int,
    ) -> AssistantMessage:
        participant_id = message.participant_id or ""
        state = await self.get_participant_state(session_id, participant_id)
        record = self._sessions[session_id]
        identity = (participant_id, turn_id, step)
        if identity in record.completed_steps:
            raise SessionConflict(session_id, expected_count, len(record.messages))
        state = state.with_model_step(
            message.generation.usage if message.generation else None, context_size_bytes
        )
        (stored,) = await self.append(session_id, (message,), expected_count)
        current = self._sessions[session_id]
        self._sessions[session_id] = replace(
            current,
            participant_state={**current.participant_state, participant_id: state},
            completed_steps=current.completed_steps | {identity},
        )
        return cast(AssistantMessage, stored)

    async def claim_memory_save_activity(
        self, session_id: str, through_message_id: str, *, limit: int
    ) -> MemorySaveActivity | None:
        self._ensure_open()
        if limit < 1:
            raise ValueError("memory save activity limit must be positive")
        record = self._sessions.get(session_id)
        if record is None:
            return None
        boundary = 0
        for seq, message in enumerate(record.messages, start=1):
            if message.id == through_message_id:
                if boundary:
                    return None
                boundary = seq
        if boundary <= record.memory_save_seq:
            return None

        collected: list[tuple[int, Message]] = []
        for index in range(boundary - 1, record.memory_save_seq - 1, -1):
            message = record.messages[index]
            if message.role in {"user", "assistant"}:
                collected.append((index, message))
                if len(collected) > limit:
                    break
        selected = list(reversed(collected[:limit]))
        self._sessions[session_id] = replace(record, memory_save_seq=boundary)
        return MemorySaveActivity(
            tuple(message for _, message in selected),
            len(collected) > limit,
            tuple(index for index, _ in selected),
        )

    async def list_messages(
        self,
        session_id: str,
        limit: int,
        cursor: str | None = None,
        *,
        visible_only: bool = False,
    ) -> Page[Message]:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        messages = list(record.messages)
        start = 0
        if cursor is not None:
            try:
                start = int(cursor) + 1
            except ValueError as exc:
                raise StorageError(f"invalid cursor: {cursor}") from exc
        if not visible_only:
            page = messages[start : start + limit]
            next_cursor = str(start + len(page) - 1) if start + limit < len(messages) else None
            return Page(items=tuple(page), cursor=next_cursor)
        selected: list[tuple[int, Message]] = []
        for index in range(start, len(messages)):
            message = messages[index]
            if message_is_visible(message):
                selected.append((index, message))
                if len(selected) > limit:
                    break
        has_more = len(selected) > limit
        page = selected[:limit]
        next_cursor = str(page[-1][0]) if has_more and page else None
        return Page(items=tuple(message for _, message in page), cursor=next_cursor)

    async def append_command_event(self, event: CommandEvent) -> None:
        self._ensure_open()
        if event.session_id not in self._sessions:
            raise SessionNotFound(event.session_id)
        if event.id in self._command_event_ids:
            raise StorageError("duplicate command event identity")
        self._append_command_result(event)

    def _append_command_result(self, event: CommandEvent) -> None:
        self._command_events.setdefault(event.session_id, []).append(deepcopy(event))
        self._command_event_ids.add(event.id)
        if event.id not in self._command_invocations:
            self._command_invocations[event.id] = historical_invocation(deepcopy(event))

    def _record_command_session_event(
        self, invocation: CommandInvocation, event_type: str, timestamp: datetime
    ) -> None:
        self._session_event_sequence += 1
        event = CommandSessionEvent(self._session_event_sequence, event_type, invocation)
        self._command_feed.setdefault(invocation.session_id, []).append((timestamp, event))

    async def begin_command_invocation(self, invocation: CommandInvocation, owner: str) -> None:
        self._ensure_open()
        session_id = invocation.session_id
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        if invocation.name == "compact":
            active = await self.active_turn_for_session(session_id)
            if active is not None:
                raise SessionBusy(session_id, active.id)
            checkpoint = next(
                (item for item in self._user_input.values() if item.session_id == session_id),
                None,
            )
            if checkpoint is not None:
                raise SessionBusy(session_id, checkpoint.turn_id)
            if self._compaction_reserved(session_id):
                raise SessionBusy(session_id)
        self._insert_command_invocation(invocation, owner)

    def _insert_command_invocation(self, invocation: CommandInvocation, owner: str | None) -> None:
        if invocation.id in self._command_invocations:
            raise StorageError("duplicate command invocation identity")
        if invocation.participant_id is None and invocation.user_message_id is not None:
            record = self._sessions.get(invocation.session_id)
            message = next(
                (
                    item
                    for item in (record.messages if record is not None else ())
                    if item.id == invocation.user_message_id
                ),
                None,
            )
            if message is not None:
                invocation = replace(
                    invocation, participant_id=getattr(message, "participant_id", None)
                )
        timestamp = datetime.fromisoformat(invocation.created_at)
        self._command_invocations[invocation.id] = invocation
        if owner is not None:
            self._command_owners[invocation.id] = owner
        self._record_command_session_event(invocation, "command.invoked", timestamp)

    async def complete_command_invocation(
        self, event: CommandEvent, owner: str, *, finished_at: str
    ) -> bool:
        self._ensure_open()
        return self._complete_command_invocation(event, owner, finished_at)

    def _complete_command_invocation(
        self, event: CommandEvent, owner: str, finished_at: str
    ) -> bool:
        invocation = self._command_invocations.get(event.id)
        if (
            invocation is None
            or invocation.status != "running"
            or self._command_owners.get(event.id) != owner
            or invocation.session_id != event.session_id
            or invocation.name != event.name
        ):
            return False
        timestamp = datetime.fromisoformat(finished_at)
        status = command_status(event.result)
        updated = replace(invocation, status=status, result=deepcopy(event.result))
        self._append_command_result(event)
        self._command_invocations[event.id] = updated
        del self._command_owners[event.id]
        reservation = self._compaction_reservations.get(event.session_id)
        if reservation is not None and reservation.token == event.id:
            del self._compaction_reservations[event.session_id]
        self._record_command_session_event(
            updated, "command.completed" if status == "done" else "command.failed", timestamp
        )
        return True

    async def running_command_invocations(self) -> tuple[tuple[CommandInvocation, str], ...]:
        self._ensure_open()
        return tuple(
            (self._command_invocations[invocation_id], owner)
            for invocation_id, owner in self._command_owners.items()
        )

    async def list_command_invocations(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandInvocation]:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        items = [
            value for value in self._command_invocations.values() if value.session_id == session_id
        ]
        start = int(cursor) if cursor is not None else 0
        end = start + limit
        return Page(tuple(deepcopy(items[start:end])), str(end) if end < len(items) else None)

    def _session_feed_entries(self, session_id: str) -> list[tuple[datetime, SessionFeedEvent]]:
        entries: list[tuple[datetime, SessionFeedEvent]] = list(
            self._command_feed.get(session_id, ())
        )
        record = self._sessions.get(session_id)
        if record is not None and record.project_id is not None:
            entries.extend(
                (timestamp, OpenSpecSessionEvent(sequence, session_id, project_id))
                for timestamp, sequence, project_id in self._openspec_feed.get(
                    record.project_id, ()
                )
            )
            entries.extend(
                (timestamp, BoardSessionEvent(sequence, session_id, record.project_id))
                for timestamp, sequence in self._board_feed.get(record.project_id, ())
            )
        entries.sort(key=lambda item: item[1].sequence)
        return entries

    async def latest_session_feed_event(self, session_id: str, reviewer_id: str) -> int:
        self._ensure_open()
        entries = self._session_feed_entries(session_id)
        return entries[-1][1].sequence if entries else 0

    async def list_session_feed_events(
        self,
        session_id: str,
        reviewer_id: str,
        *,
        after: int,
        retained_since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[SessionFeedEvent, ...] | None:
        self._ensure_open()
        if after < 0 or not 1 <= limit <= 200:
            raise ValueError("invalid session event position or limit")
        entries = self._session_feed_entries(session_id)
        if retained_since is not None and not any(
            event.sequence == after and timestamp >= retained_since for timestamp, event in entries
        ):
            return None
        return tuple(deepcopy([event for _, event in entries if event.sequence > after][:limit]))

    async def list_command_events(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandEvent]:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        events = self._command_events.get(session_id, [])
        start = int(cursor) if cursor is not None else 0
        end = start + limit
        return Page(
            items=tuple(deepcopy(events[start:end])),
            cursor=str(end) if end < len(events) else None,
        )

    # -- Compaction --------------------------------------------------------

    async def compaction_reserved(self, session_id: str) -> bool:
        self._ensure_open()
        return self._compaction_reserved(session_id)

    def _compaction_reserved(self, session_id: str) -> bool:
        return session_id in self._compaction_reservations or self._running_compaction(session_id)

    def _running_compaction(self, session_id: str, *, except_id: str = "") -> bool:
        return any(
            item.session_id == session_id and item.name == "compact" and item.id != except_id
            for item in (self._command_invocations[key] for key in self._command_owners)
        )

    async def clear_compaction_reservations(self) -> None:
        self._ensure_open()
        self._compaction_reservations = {
            session_id: reservation
            for session_id, reservation in self._compaction_reservations.items()
            if reservation.token in self._command_owners
        }

    async def claim_compaction(
        self,
        session_id: str,
        *,
        token: str,
        boundary_message_id: str,
        expected_message_count: int,
        previous_boundary_id: str | None,
        claimed_at: str,
        stale_before: str,
    ) -> bool:
        self._ensure_open()
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if self._running_compaction(session_id, except_id=token):
            return False
        current_boundary = record.compaction.boundary_message_id if record.compaction else None
        if current_boundary != previous_boundary_id:
            return False
        if len(record.messages) != expected_message_count:
            return False
        if not any(message.id == boundary_message_id for message in record.messages):
            return False
        if any(
            turn.session_id == session_id and turn.status == "running"
            for turn in self._turns.values()
        ):
            return False
        if any(item.session_id == session_id for item in self._user_input.values()):
            return False
        existing = self._compaction_reservations.get(session_id)
        if existing is not None and float(existing.claimed_at) > float(stale_before):
            return False
        self._compaction_reservations[session_id] = _CompactionReservation(
            token,
            boundary_message_id,
            expected_message_count,
            previous_boundary_id,
            claimed_at,
        )
        return True

    async def release_compaction(self, session_id: str, token: str) -> None:
        self._ensure_open()
        existing = self._compaction_reservations.get(session_id)
        if existing is not None and existing.token == token:
            del self._compaction_reservations[session_id]

    async def publish_compaction(
        self,
        session_id: str,
        *,
        token: str,
        summary: str,
        boundary_message_id: str,
        event: CommandEvent,
        published_at: str,
    ) -> bool:
        self._ensure_open()
        reservation = self._compaction_reservations.get(session_id)
        record = self._sessions.get(session_id)
        if reservation is None or record is None or reservation.token != token:
            return False
        if reservation.boundary_message_id != boundary_message_id:
            return False
        current_boundary = record.compaction.boundary_message_id if record.compaction else None
        if current_boundary != reservation.previous_boundary_id:
            return False
        if len(record.messages) != reservation.expected_message_count:
            return False
        if not any(message.id == boundary_message_id for message in record.messages):
            return False
        if any(
            turn.session_id == session_id and turn.status == "running"
            for turn in self._turns.values()
        ):
            return False
        if event.session_id != session_id or event.id in self._command_event_ids:
            return False
        agent_id = record.agent_participant_id
        if agent_id is None:
            raise StorageError("compaction requires an agent membership")
        checkpoint = SessionCompaction(summary, boundary_message_id, published_at)
        state = record.participant_state.get(agent_id, ParticipantState())
        owner = self._command_owners.get(event.id)
        if owner is not None:
            if token != event.id or not self._complete_command_invocation(
                event, owner, published_at
            ):
                return False
        else:
            del self._compaction_reservations[session_id]
            self._append_command_result(event)
        self._sessions[session_id] = replace(
            record,
            participant_state={
                **record.participant_state,
                agent_id: replace(state, compaction=checkpoint),
            },
            updated_at=self._clock.now(),
        )
        return True

    # -- TurnStore ---------------------------------------------------------

    async def create_turn(self, turn: Turn) -> None:
        self._validate_turn_admission(turn)
        self._turns[turn.id] = replace(turn, source=None) if turn.status != "failed" else turn

    async def complete_turn_execution(
        self, turn_id: str, captured: TurnExecution
    ) -> TurnExecution | None:
        turn = self._turns.get(turn_id)
        if turn is None or turn.status != "running":
            return None
        record = self._sessions.get(turn.session_id)
        if record is None:
            raise SessionNotFound(turn.session_id)
        if turn.max_steps_override is not None and turn.max_steps_override < 1:
            raise ValueError("turn max steps override must be positive")
        expected_participant_id = turn.participant_id or record.agent_participant_id
        if expected_participant_id != captured.participant_id:
            raise ParticipantReferenceError(captured.participant_id, turn.session_id)
        execution = (
            turn.execution.complete_from(captured) if turn.execution is not None else captured
        )
        self._turns[turn.id] = replace(turn, execution=execution)
        return execution

    def _validate_turn_admission(self, turn: Turn) -> None:
        self._ensure_open()
        record = self._sessions.get(turn.session_id)
        if record is None:
            raise SessionNotFound(turn.session_id)
        if turn.execution is not None and turn.execution.participant_id != (
            turn.participant_id or record.agent_participant_id
        ):
            raise ParticipantReferenceError(turn.execution.participant_id, turn.session_id)
        if turn.id in self._turns:
            raise SessionConflict(turn.session_id, 1, 1)
        if self._compaction_reserved(turn.session_id):
            raise SessionConflict(turn.session_id, 1, 1)
        if turn.status == "running" and any(
            t.session_id == turn.session_id and t.status == "running" for t in self._turns.values()
        ):
            raise SessionConflict(turn.session_id, 1, 1)

    async def admit_turn(self, turn: Turn, message: UserMessage, *, expected_count: int) -> None:
        self._validate_turn_admission(turn)
        message = bind_turn_input(turn, message)
        record = self._sessions.get(turn.session_id)
        if record is None:
            raise SessionNotFound(turn.session_id)
        if len(record.messages) != expected_count:
            raise SessionConflict(turn.session_id, expected_count, len(record.messages))
        self._require_known_participant(record, message)
        now = self._clock.now()
        stored = stored_message(message, now.isoformat())
        if message.command is not None:
            self._insert_command_invocation(
                CommandInvocation(
                    message.command.invocation_id,
                    turn.session_id,
                    message.command.name,
                    message.command.source,
                    turn.started_at,
                    turn.id,
                    message.id,
                    participant_id=message.participant_id,
                ),
                None,
            )
        self._sessions[turn.session_id] = replace(
            record, messages=(*record.messages, stored), updated_at=now
        )
        self._turns[turn.id] = turn

    async def admit_group_turn(
        self,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
        recipient_ids: Sequence[str],
        queued_turns: Sequence[Turn],
        update_default: bool = True,
    ) -> None:
        """Commit one group input, its active turn and ordered waiting turns."""
        self._validate_turn_admission(turn)
        record = self._sessions.get(turn.session_id)
        if record is None:
            raise SessionNotFound(turn.session_id)
        members = tuple(p for p in record.participants if p.kind == "agent")
        ordered_ids = tuple(p.id for p in members)
        selected = tuple(recipient_ids)
        if (
            not selected
            or len(set(selected)) != len(selected)
            or any(recipient not in ordered_ids for recipient in selected)
        ):
            raise ValueError("recipients must be a nonempty set of session agent participants")
        if selected != tuple(
            participant_id for participant_id in ordered_ids if participant_id in selected
        ):
            raise ValueError("recipients must follow session membership order")
        if turn.participant_id != selected[0]:
            raise ParticipantReferenceError(turn.participant_id or "", turn.session_id)
        if turn.execution is not None and turn.execution.participant_id != selected[0]:
            raise ParticipantReferenceError(turn.execution.participant_id, turn.session_id)
        if len(record.messages) != expected_count:
            raise SessionConflict(turn.session_id, expected_count, len(record.messages))
        if any(
            (existing := self._turns.get(turn_id)) is not None
            and existing.status in {"running", "pending"}
            for turn_id in record.pending_turn_ids
        ):
            raise SessionConflict(turn.session_id, expected_count, len(record.messages))
        if message.id != turn.input_message_id:
            raise ValueError("the first turn must link to the admitted input")
        self._require_known_participant(record, message)
        if len(queued_turns) != len(selected) - 1:
            raise ValueError("one waiting turn is required for each remaining recipient")
        all_turns = (turn, *queued_turns)
        if len({item.id for item in all_turns}) != len(all_turns) or any(
            item.id in self._turns for item in all_turns
        ):
            raise SessionConflict(turn.session_id, 1, 1)
        for participant_id, queued in zip(selected[1:], queued_turns, strict=True):
            if (
                queued.session_id != turn.session_id
                or queued.status != "pending"
                or queued.input_message_id != message.id
                or queued.participant_id != participant_id
                or queued.started_at is not None
                or queued.execution is not None
            ):
                raise ValueError("waiting turns must be pending and have no execution snapshot")
        now = self._clock.now()
        stored = stored_message(bind_turn_input(turn, message), now.isoformat())
        if turn.status != "running":
            raise ValueError("the first group turn must be running")
        self._sessions[turn.session_id] = replace(
            record,
            messages=(*record.messages, stored),
            updated_at=now,
            selected_participant_ids=selected
            if update_default
            else record.selected_participant_ids,
            pending_turn_ids=tuple(item.id for item in all_turns),
        )
        self._turns[turn.id] = turn
        self._turns.update((item.id, item) for item in queued_turns)

    async def finish_turn(
        self,
        turn_id: str,
        *,
        status: str,
        reason: str | None = None,
        error_kind: str | None = None,
        detail: str | None = None,
        finished_at: str | None = None,
        source: Author | None = None,
    ) -> bool:
        if status not in {"finished", "failed", "cancelled"}:
            raise ValueError("turn finalization requires a terminal status")
        turn = self._turns.get(turn_id)
        if turn is None or turn.status != "running":
            return False
        backend_error = status == "failed" and reason == "backend_error"
        if finished_at is None:
            finished_at = self._clock.now().isoformat()
        updated = replace(
            turn,
            status=status,
            reason=reason,
            error_kind=error_kind,
            detail=detail,
            finished_at=finished_at,
            source=source if status == "failed" else None,
        )
        if backend_error:
            record = self._sessions.get(turn.session_id)
            anchor = (
                next(
                    (
                        message.id
                        for message in reversed(record.messages)
                        if message_is_visible(message)
                    ),
                    None,
                )
                if record is not None
                else None
            )
            self._session_event_sequence += 1
            self._backend_error_placements[turn_id] = self._session_event_sequence, anchor
        self._turns[turn_id] = updated
        request_status = (
            ToolApprovalRequestStatus.cancelled
            if status == "cancelled"
            else ToolApprovalRequestStatus.failed
        )
        await self.close_tool_approval_requests(turn_id, request_status, finished_at)
        self._settle_turn_board_work(turn, status)
        return True

    async def stop_group_message(
        self,
        session_id: str,
        message_id: str,
        active_turn_id: str,
        *,
        partial_message: AssistantMessage | None,
        finished_at: str,
    ) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        active = self._turns.get(active_turn_id)
        queue = tuple(
            self._turns[turn_id]
            for turn_id in record.pending_turn_ids
            if turn_id in self._turns and self._turns[turn_id].input_message_id == message_id
        )
        if (
            active is None
            or active.session_id != session_id
            or active.input_message_id != message_id
        ):
            return False
        if active.status != "running" or active not in queue:
            return False
        if partial_message is not None:
            if (
                partial_message.turn_id != active_turn_id
                or partial_message.participant_id != active.participant_id
                or partial_message.tool_calls
                or any(not isinstance(part, TextPart) for part in partial_message.content)
                or not any(
                    part.text.strip()
                    for part in partial_message.content
                    if isinstance(part, TextPart)
                )
            ):
                raise ValueError(
                    "a cancelled partial answer must contain visible text for the active turn"
                )
            if any(item.id == partial_message.id for item in record.messages):
                return False
        now = self._clock.now()
        messages = record.messages
        if partial_message is not None:
            messages = (*messages, stored_message(partial_message, now.isoformat()))
        self._sessions[session_id] = replace(record, messages=messages, updated_at=now)
        self._turns[active_turn_id] = replace(
            active, status="cancelled", reason="stopped", finished_at=finished_at, source=None
        )
        for queued in queue:
            if queued.id != active_turn_id and queued.status == "pending":
                self._turns[queued.id] = replace(
                    queued,
                    status="cancelled",
                    reason="stopped_before_dispatch",
                    finished_at=finished_at,
                )
        checkpoint = self._user_input.pop(active_turn_id, None)
        if checkpoint is not None:
            self._user_input_resolutions.setdefault(
                (checkpoint.session_id, checkpoint.request_id),
                UserInputResolutionRecord(
                    session_id=checkpoint.session_id,
                    request_id=checkpoint.request_id,
                    turn_id=checkpoint.turn_id,
                    actor=checkpoint.actor,
                    outcome=UserInputOutcome.cancelled,
                    created_at=now.isoformat(),
                ),
            )
        await self.close_tool_approval_requests(
            active_turn_id, ToolApprovalRequestStatus.cancelled, finished_at
        )
        self._settle_turn_board_work(active, "cancelled", group_complete=True, group_stopped=True)
        return True

    async def handoff_group_turn(
        self,
        turn_id: str,
        *,
        status: str,
        finished_at: str,
        next_started_at: str,
        reason: str | None = None,
        error_kind: str | None = None,
        detail: str | None = None,
        source: Author | None = None,
    ) -> Turn | None:
        if status not in {"finished", "failed", "cancelled"}:
            raise ValueError("group handoff requires a terminal status")
        turn = self._turns.get(turn_id)
        if turn is None or turn.status != "running" or turn.input_message_id is None:
            return None
        record = self._sessions.get(turn.session_id)
        if record is None:
            raise SessionNotFound(turn.session_id)
        current = replace(
            turn,
            status=status,
            reason=reason,
            error_kind=error_kind,
            detail=detail,
            finished_at=finished_at,
            source=source if status == "failed" else None,
        )
        self._turns[turn_id] = current
        if status == "failed" and reason == "backend_error":
            self._session_event_sequence += 1
            self._backend_error_placements[turn_id] = (
                self._session_event_sequence,
                turn.input_message_id,
            )
        candidates = [
            self._turns[item]
            for item in record.pending_turn_ids
            if item in self._turns
            and self._turns[item].input_message_id == turn.input_message_id
            and self._turns[item].status == "pending"
        ]
        started = None
        if candidates:
            next_turn = candidates[0]
            started = replace(next_turn, status="running", started_at=next_started_at)
            self._turns[next_turn.id] = started
        if status in {"failed", "cancelled"}:
            await self.close_tool_approval_requests(
                turn_id,
                ToolApprovalRequestStatus.cancelled
                if status == "cancelled"
                else ToolApprovalRequestStatus.failed,
                finished_at,
            )
            if turn_id in self._user_input:
                await self.cancel_user_input(turn_id, finished_at=finished_at, reason=reason)
        self._settle_turn_board_work(turn, status, group_complete=started is None)
        return started

    async def reconcile_group_turns(
        self, *, reason: str, detail: str, finished_at: str, source: Author
    ) -> int:
        recovered = 0
        for record in tuple(self._sessions.values()):
            if len(tuple(p for p in record.participants if p.kind == "agent")) < 2:
                continue
            queued = tuple(
                self._turns[turn_id]
                for turn_id in record.pending_turn_ids
                if turn_id in self._turns
            )
            message_ids = {turn.input_message_id for turn in queued if turn.input_message_id}
            for message_id in message_ids:
                message_turns = tuple(
                    turn for turn in queued if turn.input_message_id == message_id
                )
                active = next((turn for turn in message_turns if turn.status == "running"), None)
                if active is not None:
                    self._turns[active.id] = replace(
                        active,
                        status="failed",
                        reason=reason,
                        detail=detail,
                        finished_at=finished_at,
                        source=source,
                    )
                    recovered += 1
                    checkpoint = self._user_input.pop(active.id, None)
                    if checkpoint is not None:
                        self._user_input_resolutions.setdefault(
                            (checkpoint.session_id, checkpoint.request_id),
                            UserInputResolutionRecord(
                                session_id=checkpoint.session_id,
                                request_id=checkpoint.request_id,
                                turn_id=checkpoint.turn_id,
                                actor=checkpoint.actor,
                                outcome=UserInputOutcome.cancelled,
                                created_at=finished_at,
                            ),
                        )
                    await self.close_tool_approval_requests(
                        active.id, ToolApprovalRequestStatus.expired, finished_at
                    )
                for pending in message_turns:
                    if pending.status == "pending":
                        self._turns[pending.id] = replace(
                            pending,
                            status="cancelled",
                            reason="server_restarted",
                            finished_at=finished_at,
                        )
        return recovered

    async def get_turn(self, turn_id: str) -> Turn | None:
        return self._turns.get(turn_id)

    async def list_backend_errors(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[BackendErrorHistoryEntry]:
        self._ensure_open()
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if limit < 1:
            raise ValueError("backend error history limit must be positive")
        after = decode_failure_cursor(session_id, cursor)
        visible_ids = {message.id for message in record.messages if message_is_visible(message)}
        entries = []
        for turn in self._turns.values():
            if (
                turn.session_id != session_id
                or turn.status != "failed"
                or turn.reason != "backend_error"
            ):
                continue
            placement = self._backend_error_placements.get(turn.id)
            if placement is None:
                sequence = None
                anchor = turn.input_message_id if turn.input_message_id in visible_ids else None
            else:
                sequence, anchor = placement
            key = failure_key(turn, sequence)
            if key > after:
                entries.append((key, history_entry(turn, anchor)))
        entries.sort(key=lambda entry: entry[0])
        return Page(
            tuple(entry for _, entry in entries[:limit]),
            encode_failure_cursor(session_id, entries[limit - 1][0])
            if len(entries) > limit
            else None,
        )

    async def finalize_interruption(
        self,
        turn_id: str,
        *,
        session_id: str,
        message: AssistantMessage,
        expected_count: int,
        detail: str,
        finished_at: str | None = None,
        source: Author | None = None,
    ) -> bool:
        self._ensure_open()
        turn = self._turns.get(turn_id)
        if turn is None or turn.status != "running" or turn.session_id != session_id:
            return False
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if len(record.messages) != expected_count:
            raise SessionConflict(session_id, expected_count, len(record.messages))
        self._require_known_participant(record, message)
        message = link_interrupted_message(message, turn_id)
        now = self._clock.now()
        stored = stored_message(message, now.isoformat())
        updated_turn = replace(
            turn,
            status="failed",
            reason="repetition_detected",
            detail=detail,
            finished_at=finished_at or now.isoformat(),
            source=source,
        )
        # One non-yielding section: both mutations become visible together.
        self._sessions[session_id] = replace(
            record,
            messages=record.messages + (stored,),
            updated_at=now,
        )
        self._turns[turn_id] = updated_turn
        self._settle_turn_board_work(turn, "failed")
        return True

    async def active_turn_for_session(self, session_id: str) -> Turn | None:
        for turn in self._turns.values():
            if turn.session_id == session_id and turn.status == "running":
                return turn
        return None

    async def get_board_session_states(self, session_ids: set[str]) -> dict[str, BoardSessionState]:
        self._ensure_open()
        active = {
            turn.session_id: turn.id
            for turn in self._turns.values()
            if turn.session_id in session_ids and turn.status == "running"
        }
        states = {}
        for session_id in session_ids:
            if (session := self._sessions.get(session_id)) is None:
                continue
            turn_id = active.get(session_id)
            checkpoint = self._user_input.get(turn_id) if turn_id is not None else None
            actor = (
                checkpoint.actor
                if checkpoint is not None and checkpoint.phase is UserInputPhase.pending
                else None
            )
            states[session_id] = BoardSessionState(
                session_id, session.project_id, session.title, turn_id, actor
            )
        return states

    async def mark_orphans(
        self,
        *,
        reason: str,
        detail: str,
        finished_at: str,
        source: Author,
    ) -> int:
        marked = 0
        for turn_id, turn in list(self._turns.items()):
            # Durably suspended turns stay active: they wait for an answer or
            # hold one until execution resumes.
            if turn.status == "running" and turn_id not in self._user_input:
                marked += await self.finish_turn(
                    turn_id,
                    status="failed",
                    reason=reason,
                    detail=detail,
                    finished_at=finished_at,
                    source=source,
                )
        return marked

    # -- UserInputStore ----------------------------------------------------

    async def publish_user_input(
        self,
        turn_id: str,
        *,
        session_id: str,
        request: UserInputRequest,
        call_id: str,
        actor: Author,
        history_position: int,
        continuation: Mapping[str, Any] | None = None,
    ) -> UserInputCheckpoint:
        self._ensure_open()
        turn = self._turns.get(turn_id)
        if turn is None:
            raise ValueError("user input requires an existing turn")
        if turn.status != "running":
            raise ValueError("user input requires a running turn")
        if turn.session_id != session_id:
            raise ValueError("user input turn does not belong to the session")
        if turn_id in self._user_input:
            raise ValueError("user input request is already published for this turn")
        record = self._sessions.get(session_id)
        messages = record.messages if record is not None else ()
        latest_assistant = next(
            (message for message in reversed(messages) if isinstance(message, AssistantMessage)),
            None,
        )
        if (
            len(messages) != history_position
            or latest_assistant is None
            or not any(call.id == call_id for call in latest_assistant.tool_calls)
        ):
            raise ValueError("assistant call is not committed at the guarded position")
        now = self._clock.now().isoformat()
        checkpoint = UserInputCheckpoint(
            turn_id=turn_id,
            session_id=session_id,
            request_id=request.id,
            call_id=call_id,
            request=request,
            phase=UserInputPhase.pending,
            actor=actor,
            history_position=history_position,
            continuation=continuation,
            created_at=now,
            updated_at=now,
        )
        self._user_input[turn_id] = checkpoint
        return checkpoint

    async def get_user_input(self, turn_id: str) -> UserInputCheckpoint | None:
        self._ensure_open()
        return self._user_input.get(turn_id)

    async def list_user_input(self) -> Sequence[UserInputCheckpoint]:
        self._ensure_open()
        return tuple(self._user_input.values())

    async def commit_user_input_answer(
        self,
        turn_id: str,
        *,
        request_id: str,
        answer: UserInputAnswer,
        actor: Author,
        producer: Author,
    ) -> ToolMessage | None:
        self._ensure_open()
        guarded = self._resolution_context(turn_id, request_id=request_id, actor=actor)
        if guarded is None:
            # Stale, foreign or duplicate submissions cannot add a second
            # result or change the accepted resolution.
            return None
        checkpoint, record = guarded
        # Validate the whole answer before any state change.
        content = render_user_input_answer(checkpoint.request, answer)
        return self._commit_resolution(
            checkpoint,
            record,
            content=content,
            answer=answer,
            outcome=UserInputOutcome.answered,
            producer=producer,
        )

    async def dismiss_user_input(
        self,
        turn_id: str,
        *,
        request_id: str,
        actor: Author,
        producer: Author,
    ) -> ToolMessage | None:
        self._ensure_open()
        guarded = self._resolution_context(turn_id, request_id=request_id, actor=actor)
        if guarded is None:
            return None
        checkpoint, record = guarded
        return self._commit_resolution(
            checkpoint,
            record,
            content=render_user_input_declined(),
            answer=None,
            outcome=UserInputOutcome.dismissed,
            producer=producer,
        )

    def _resolution_context(
        self, turn_id: str, *, request_id: str, actor: Author
    ) -> tuple[UserInputCheckpoint, _Record] | None:
        """Guard a resolution: live pending checkpoint, matching request and
        actor, running turn, and an unchanged history position."""
        checkpoint = self._user_input.get(turn_id)
        if (
            checkpoint is None
            or checkpoint.phase is not UserInputPhase.pending
            or checkpoint.request_id != request_id
            or checkpoint.actor != actor
        ):
            return None
        turn = self._turns.get(turn_id)
        if turn is None or turn.status != "running":
            return None
        record = self._sessions.get(checkpoint.session_id)
        if record is None or len(record.messages) != checkpoint.history_position:
            return None
        return checkpoint, record

    def _commit_resolution(
        self,
        checkpoint: UserInputCheckpoint,
        record: _Record,
        *,
        content: str,
        answer: UserInputAnswer | None,
        outcome: UserInputOutcome,
        producer: Author,
    ) -> ToolMessage:
        now_dt = self._clock.now()
        now = now_dt.isoformat()
        message = ToolMessage(
            id=self._ids.new_id(),
            content=(TextPart(content),),
            tool_call_id=checkpoint.call_id,
            author=producer,
            # The linked result belongs to the agent that asked; the human
            # answer stays an actor record, not the result producer.
            participant_id=(
                self._turns.get(checkpoint.turn_id).participant_id
                if self._turns.get(checkpoint.turn_id) is not None
                and self._turns[checkpoint.turn_id].participant_id is not None
                else record.agent_participant_id
            ),
            turn_id=checkpoint.turn_id,
        )
        self._sessions[checkpoint.session_id] = replace(
            record,
            messages=record.messages + (stored_message(message, now),),
            updated_at=now_dt,
        )
        self._user_input[checkpoint.turn_id] = replace(
            checkpoint,
            phase=UserInputPhase.ready,
            answer=answer,
            outcome=outcome,
            updated_at=now,
        )
        # Compact resolution identity is written atomically with the
        # transition; the first committed transition owns it.
        self._user_input_resolutions.setdefault(
            (checkpoint.session_id, checkpoint.request_id),
            UserInputResolutionRecord(
                session_id=checkpoint.session_id,
                request_id=checkpoint.request_id,
                turn_id=checkpoint.turn_id,
                actor=checkpoint.actor,
                outcome=outcome,
                created_at=now,
            ),
        )
        return cast(ToolMessage, stored_message(message, now))

    async def claim_user_input(self, turn_id: str) -> UserInputCheckpoint | None:
        self._ensure_open()
        checkpoint = self._user_input.get(turn_id)
        if checkpoint is None or checkpoint.phase is not UserInputPhase.ready:
            return None
        del self._user_input[turn_id]
        return checkpoint

    async def cancel_user_input(
        self,
        turn_id: str,
        *,
        finished_at: str,
        reason: str | None = None,
        detail: str | None = None,
        closing: Sequence[ToolMessage] = (),
    ) -> bool:
        self._ensure_open()
        checkpoint = self._user_input.get(turn_id)
        if checkpoint is None:
            return False
        # Finalize the turn and invalidate its continuation together.
        del self._user_input[turn_id]
        # Compact resolution identity is written atomically with the
        # transition; a resolution committed first keeps its record.
        self._user_input_resolutions.setdefault(
            (checkpoint.session_id, checkpoint.request_id),
            UserInputResolutionRecord(
                session_id=checkpoint.session_id,
                request_id=checkpoint.request_id,
                turn_id=checkpoint.turn_id,
                actor=checkpoint.actor,
                outcome=UserInputOutcome.cancelled,
                created_at=self._clock.now().isoformat(),
            ),
        )
        turn = self._turns.get(turn_id)
        if turn is not None and turn.status == "running":
            self._turns[turn_id] = replace(
                turn,
                status="cancelled",
                reason=reason,
                error_kind=None,
                detail=detail,
                finished_at=finished_at,
                source=None,
            )
        if closing and turn is not None and turn.status == "running":
            # Close unresolved calls in the suspended batch so a later turn
            # receives coherent tool history.
            record = self._sessions.get(checkpoint.session_id)
            if record is not None:
                agent_participant = record.agent_participant_id
                now = self._clock.now().isoformat()
                projected = tuple(
                    replace(
                        message,
                        participant_id=message.participant_id or agent_participant,
                        turn_id=turn_id,
                        allow_unknown=True,
                    )
                    for message in closing
                )
                self._sessions[checkpoint.session_id] = replace(
                    record,
                    messages=record.messages
                    + tuple(stored_message(message, now) for message in projected),
                    updated_at=self._clock.now(),
                )
        if turn is not None and turn.status == "running":
            self._settle_turn_board_work(turn, "cancelled")
        return True

    async def get_user_input_resolution(
        self, session_id: str, request_id: str
    ) -> UserInputResolutionRecord | None:
        self._ensure_open()
        return self._user_input_resolutions.get((session_id, request_id))

    async def record_user_input_event_mark(
        self, turn_id: str, session_id: str, last_event_id: int
    ) -> None:
        self._ensure_open()
        if last_event_id < 0:
            raise ValueError("event mark must be a nonnegative sequence id")
        self._user_input_event_marks[turn_id] = last_event_id

    async def get_user_input_event_mark(self, turn_id: str) -> int | None:
        self._ensure_open()
        return self._user_input_event_marks.get(turn_id)

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
        *,
        project_id: str | None = None,
    ) -> Page[SessionSummary]:
        records = [
            record
            for record in self._sessions.values()
            if (agent_id is None or record.agent_id == agent_id)
            and (project_id is None or record.project_id == project_id)
        ]
        records.sort(key=lambda record: (record.updated_at, record.id), reverse=True)

        start = 0
        if cursor is not None:
            try:
                cursor_updated, cursor_id = cursor.split("|", 1)
                cursor_dt = datetime.fromisoformat(cursor_updated)
            except (ValueError, IndexError) as exc:
                raise StorageError(f"invalid cursor: {cursor}") from exc
            # Records are sorted newest-first, so skip every record that is
            # newer than or equal to the cursor (already returned on a previous
            # page) and start at the first older record.
            while start < len(records):
                record = records[start]
                if (record.updated_at, record.id) >= (cursor_dt, cursor_id):
                    start += 1
                else:
                    break

        page = records[start : start + limit]
        has_more = start + limit < len(records)
        next_cursor: str | None = None
        if page:
            last = page[-1]
            next_cursor = f"{last.updated_at.isoformat()}|{last.id}"
            if not has_more:
                next_cursor = None

        return Page(
            items=tuple(
                SessionSummary(
                    id=record.id,
                    agent_id=record.agent_id,
                    title=record.title,
                    created_at=record.created_at.isoformat(),
                    updated_at=record.updated_at.isoformat(),
                    message_count=len(record.messages),
                    role_ids=record.role_ids,
                )
                for record in page
            ),
            cursor=next_cursor,
        )

    async def set_title(self, session_id: str, title: str) -> None:
        await self.update_session(session_id, title=title)

    async def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        project_id: str | None = None,
        update_project: bool = False,
        workspace_id: str | None = None,
        panel: SessionPanel | None = None,
    ) -> None:
        self._ensure_open()
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if update_project and record.project_id is not None:
            current_project = self._require_project(record.project_id)
            if current_project.workspace_id != workspace_id:
                raise ProjectNotFound(record.project_id)
        project_changed = update_project and project_id != record.project_id
        if project_changed and project_id is not None:
            self._require_project(project_id, workspace_id)
        if project_changed:
            active_turn = next(
                (
                    turn
                    for turn in self._turns.values()
                    if turn.session_id == session_id and turn.status == "running"
                ),
                None,
            )
            if active_turn is not None:
                raise SessionBusy(session_id, active_turn.id)
            if self._compaction_reserved(session_id):
                raise SessionBusy(session_id)
        changes: dict[str, object] = {}
        if title is not None:
            changes["title"] = title
            changes["task_title_eligible"] = False
        if project_changed:
            changes["project_id"] = project_id
        if panel is not None:
            changes["panel"] = panel
        if title is not None or project_changed:
            changes["updated_at"] = self._clock.now()
        if changes:
            self._sessions[session_id] = replace(record, **changes)

    async def get_session_panel(self, session_id: str) -> SessionPanel:
        record = self._sessions.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        return record.panel

    async def set_session_panel(self, session_id: str, panel: SessionPanel) -> None:
        await self.update_session(session_id, panel=panel)

    async def delete(self, session_id: str) -> None:
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        del self._sessions[session_id]
        self._relation_reviews = {
            key: review
            for key, review in self._relation_reviews.items()
            if review.preview.source.session_id != session_id
        }
        self._task_chat_receipts = {
            key: receipt
            for key, receipt in self._task_chat_receipts.items()
            if key[0] != session_id
        }
        self._tool_approvals = {
            approval_id: approval
            for approval_id, approval in self._tool_approvals.items()
            if approval.session_id != session_id
        }
        self._tool_approval_requests = {
            request_id: request
            for request_id, request in self._tool_approval_requests.items()
            if request.session_id != session_id
        }
        self._board_edit_users = {
            request_id: user
            for request_id, user in self._board_edit_users.items()
            if request_id in self._tool_approval_requests
        }
        self._compaction_reservations.pop(session_id, None)
        self._command_event_ids.difference_update(
            event.id for event in self._command_events.pop(session_id, ())
        )
        self._command_feed.pop(session_id, None)
        for invocation_id in [
            item.id for item in self._command_invocations.values() if item.session_id == session_id
        ]:
            self._command_invocations.pop(invocation_id)
            self._command_owners.pop(invocation_id, None)
        # Resolution identity and event marks follow their session, matching
        # the foreign-key cascade of the durable store.
        self._user_input_resolutions = {
            key: record
            for key, record in self._user_input_resolutions.items()
            if key[0] != session_id
        }
        session_turns = {turn.id for turn in self._turns.values() if turn.session_id == session_id}
        for turn_id in session_turns:
            del self._turns[turn_id]
            self._backend_error_placements.pop(turn_id, None)
            self._user_input.pop(turn_id, None)
        self._user_input_event_marks = {
            turn_id: mark
            for turn_id, mark in self._user_input_event_marks.items()
            if turn_id not in session_turns
        }

    async def create_tool_approval(self, approval: ToolApproval) -> None:
        self._ensure_open()
        record = self._sessions.get(approval.session_id)
        if record is None:
            raise SessionNotFound(approval.session_id)
        if approval.participant_id not in record.participant_ids():
            raise ParticipantReferenceError(approval.participant_id)
        if (
            await self.find_tool_approval(
                approval.session_id, approval.participant_id, approval.tool_id
            )
            is None
        ):
            self._tool_approvals[approval.id] = approval

    async def find_tool_approval(
        self, session_id: str, participant_id: str, tool_id: str
    ) -> ToolApproval | None:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        return next(
            (
                item
                for item in self._tool_approvals.values()
                if item.session_id == session_id
                and item.participant_id == participant_id
                and item.tool_id == tool_id
            ),
            None,
        )

    async def list_tool_approvals(self, session_id: str) -> tuple[ToolApproval, ...]:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        return tuple(
            sorted(
                (item for item in self._tool_approvals.values() if item.session_id == session_id),
                key=lambda item: (item.created_at, item.id),
            )
        )

    async def revoke_tool_approval(self, session_id: str, approval_id: str) -> bool:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        approval = self._tool_approvals.get(approval_id)
        if approval is None or approval.session_id != session_id:
            return False
        del self._tool_approvals[approval_id]
        return True

    async def revoke_tool_approvals_for_tool(
        self, session_id: str, participant_id: str, tool_id: str
    ) -> int:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        ids = [
            item.id
            for item in self._tool_approvals.values()
            if item.session_id == session_id
            and item.participant_id == participant_id
            and item.tool_id == tool_id
        ]
        for approval_id in ids:
            del self._tool_approvals[approval_id]
        return len(ids)

    async def create_tool_approval_request(self, request: ToolApprovalRequest) -> None:
        if request.preview is not None:
            raise ValueError("board edit requests require reviewed admission")
        self._add_tool_approval_request(request)

    def _add_tool_approval_request(self, request: ToolApprovalRequest) -> None:
        self._ensure_open()
        record = self._sessions.get(request.session_id)
        turn = self._turns.get(request.turn_id)
        if record is None or turn is None or turn.session_id != request.session_id:
            raise SessionNotFound(request.session_id)
        if turn.status != "running":
            raise SessionConflict(request.session_id)
        if request.participant_id not in record.participant_ids():
            raise ParticipantReferenceError(request.participant_id, request.session_id)
        if request.id in self._tool_approval_requests or any(
            current.turn_id == request.turn_id and current.tool_call_id == request.tool_call_id
            for current in self._tool_approval_requests.values()
        ):
            raise StorageError("tool approval request already exists for this call")
        self._tool_approval_requests[request.id] = request

    async def get_tool_approval_request(
        self, session_id: str, request_id: str
    ) -> ToolApprovalRequest | None:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        request = self._tool_approval_requests.get(request_id)
        return request if request is not None and request.session_id == session_id else None

    async def list_pending_tool_approval_requests(
        self, session_id: str
    ) -> tuple[ToolApprovalRequest, ...]:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        return tuple(
            sorted(
                (
                    request
                    for request in self._tool_approval_requests.values()
                    if request.session_id == session_id
                    and request.status is ToolApprovalRequestStatus.pending
                ),
                key=lambda request: (request.created_at or "", request.id),
            )
        )

    async def resolve_artifact_approval(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
        *,
        current: bool,
    ) -> ToolApprovalRequest | None:
        request = await self.get_tool_approval_request(session_id, request_id)
        if (
            request is None
            or (preview := request.artifact_preview) is None
            or preview.reviewer != user
        ):
            return None
        if not validate_artifact_decision(request, decision, preview_id):
            return request
        applied = False
        if decision == "allow_once" and current:
            try:
                self._require_task_link_membership(session_id, preview.link.project_id)
                applied = await self.remove_board_input_artifact(
                    preview.workspace_id, preview.link, card_revision=preview.card_revision
                )
            except (LookupError, TaskChatProjectMismatch):
                pass
        saved = settle_artifact_decision(request, decision, applied, updated_at)
        self._tool_approval_requests[request_id] = saved
        return saved

    async def resolve_tool_approval_request(
        self,
        session_id: str,
        request_id: str,
        decision: str,
        updated_at: str,
        approval: ToolApproval | None = None,
    ) -> tuple[ToolApprovalRequest, bool] | None:
        request = await self.get_tool_approval_request(session_id, request_id)
        if request is None:
            return None
        if any((request.preview, request.relation_preview, request.artifact_preview)):
            raise ValueError("board edit requests require an exact review decision")
        if request.status is not ToolApprovalRequestStatus.pending:
            if (
                request.status is ToolApprovalRequestStatus.answered
                and request.decision == decision
            ):
                return request, False
            raise ToolApprovalDecisionConflict(request.status.value)
        approval_id = None
        if decision == "allow_in_session":
            if not request.eligible_for_reuse or approval is None:
                raise ToolApprovalDecisionConflict("tool is not eligible for reusable approval")
            if (
                approval.session_id != session_id
                or approval.participant_id != request.participant_id
                or approval.tool_id != request.tool_id
            ):
                raise ToolApprovalDecisionConflict("approval does not match the pending request")
            existing = await self.find_tool_approval(
                session_id, request.participant_id, request.tool_id
            )
            if existing is None:
                await self.create_tool_approval(approval)
                approval_id = approval.id
            else:
                approval_id = existing.id
        resolved = replace(
            request,
            status=ToolApprovalRequestStatus.answered,
            decision=decision,
            approval_id=approval_id,
            updated_at=updated_at,
        )
        self._tool_approval_requests[request_id] = resolved
        return resolved, True

    def _close_board_reviews(
        self,
        project_id: str,
        *,
        outcome: BoardEditOutcome,
        card_id: str | None = None,
        revision: int | None = None,
        updated_at: str | None = None,
    ) -> tuple[ToolApprovalRequest, ...]:
        closed = []
        for request in self._tool_approval_requests.values():
            preview = request.preview
            if (
                request.status is ToolApprovalRequestStatus.pending
                and preview is not None
                and preview.project_id == project_id
                and (
                    card_id is None or (preview.card_id == card_id and preview.revision == revision)
                )
            ):
                resolved = replace(
                    request,
                    status=ToolApprovalRequestStatus.failed,
                    edit_outcome=outcome,
                    updated_at=updated_at or self._clock.now().isoformat(),
                )
                self._tool_approval_requests[request.id] = resolved
                closed.append(resolved)
        return tuple(closed)

    async def create_board_edit_request(
        self,
        request: ToolApprovalRequest,
        workspace_id: str,
        intended_user: Author,
        preview: BoardEditPreview,
    ) -> None:
        record = self._sessions.get(request.session_id)
        if record is None or record.project_id != preview.project_id:
            raise SessionNotFound(request.session_id)
        card = self._board_card_record(workspace_id, preview.project_id, preview.card_id)
        preview.apply(card.current, card.revision)
        self._add_tool_approval_request(replace(request, preview=preview))
        self._board_edit_users[request.id] = intended_user

    async def resolve_board_edit_request(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
        allowed_types: Collection[BoardTaskType],
    ) -> BoardEditResolution | None:
        request = await self.get_tool_approval_request(session_id, request_id)
        if request is None or request.preview is None or self._board_edit_users[request_id] != user:
            return None
        preview = request.preview
        if request.status is not ToolApprovalRequestStatus.pending:
            if (
                request.status is not ToolApprovalRequestStatus.answered
                or request.decision != decision
            ):
                raise ToolApprovalDecisionConflict(request.status.value)
            validate_board_edit_decision(preview, decision, preview_id)
            assert request.edit_outcome is not None
            return BoardEditResolution(request, request.edit_outcome, request.edit_receipt, False)
        validate_board_edit_decision(preview, decision, preview_id)
        turn = self._turns.get(request.turn_id)
        project = self._projects.get(preview.project_id)
        if (
            turn is None
            or turn.status != "running"
            or project is None
            or not project.board_enabled
            or self._sessions[session_id].project_id != project.id
        ):
            self._tool_approval_requests[request_id] = replace(
                request, status=ToolApprovalRequestStatus.failed, updated_at=updated_at
            )
            raise ToolApprovalDecisionConflict("review no longer actionable")
        receipt = None
        outcome = BoardEditOutcome.denied
        if decision == "allow_once":
            card = self._board_cards[project.id][preview.card_id]
            updated = preview.apply(card.current, card.revision)
            if (
                updated.task_type != card.current.task_type
                and updated.task_type not in allowed_types
            ):
                self._tool_approval_requests[request_id] = replace(
                    request, status=ToolApprovalRequestStatus.failed, updated_at=updated_at
                )
                raise ToolApprovalDecisionConflict("reviewed type is unavailable")
            receipt = BoardEditReceipt(request_id, request.tool_call_id, updated)
            outcome = BoardEditOutcome.applied
        saved = replace(
            request,
            status=ToolApprovalRequestStatus.answered,
            decision=decision,
            updated_at=updated_at,
            edit_outcome=outcome,
            edit_receipt=receipt,
        )
        self._tool_approval_requests[request_id] = saved
        invalidated = (
            self._write_board_card(project.id, receipt.card, updated_at=updated_at)
            if receipt is not None
            else ()
        )
        return BoardEditResolution(saved, outcome, receipt, True, invalidated)

    async def list_board_edit_reviews(
        self, session_id: str, limit: int, cursor: str | None
    ) -> Page[BoardEditReview]:
        self._ensure_open()
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        if not 1 <= limit <= 200:
            raise ValueError("review page limit must be between 1 and 200")
        reviews = []
        for item in self._tool_approval_requests.values():
            if item.session_id != session_id or item.preview is None:
                continue
            outcome = item.board_edit_outcome
            if outcome is not None and item.updated_at is not None:
                reviews.append(
                    BoardEditReview(
                        item.id,
                        item.turn_id,
                        item.participant_id,
                        item.tool_call_id,
                        item.preview,
                        item.updated_at,
                        outcome,
                    )
                )
        reviews.sort(key=lambda review: (review.resolved_at, review.request_id), reverse=True)
        if cursor is not None:
            try:
                start = next(
                    index for index, review in enumerate(reviews) if review.request_id == cursor
                )
            except StopIteration:
                raise ValueError("invalid board edit review cursor") from None
            reviews = reviews[start + 1 :]
        return Page(
            tuple(reviews[:limit]), reviews[limit - 1].request_id if len(reviews) > limit else None
        )

    async def close_tool_approval_requests(
        self, turn_id: str, status: ToolApprovalRequestStatus, updated_at: str
    ) -> int:
        if status not in (
            ToolApprovalRequestStatus.cancelled,
            ToolApprovalRequestStatus.failed,
            ToolApprovalRequestStatus.expired,
        ):
            raise ValueError("turn close status must be terminal")
        closed = 0
        for request_id, request in tuple(self._tool_approval_requests.items()):
            if request.turn_id == turn_id and request.status is ToolApprovalRequestStatus.pending:
                self._tool_approval_requests[request_id] = replace(
                    request, status=status, updated_at=updated_at
                )
                closed += 1
        return closed

    async def expire_interrupted_tool_approval_requests(self, updated_at: str) -> int:
        expired = 0
        for request_id, request in tuple(self._tool_approval_requests.items()):
            turn = self._turns.get(request.turn_id)
            if request.status is ToolApprovalRequestStatus.pending and (
                turn is not None and turn.status == "running"
            ):
                self._tool_approval_requests[request_id] = replace(
                    request, status=ToolApprovalRequestStatus.expired, updated_at=updated_at
                )
                expired += 1
        return expired

    async def resolve_id(self, prefix: str) -> str:
        matches = [session_id for session_id in self._sessions if session_id.startswith(prefix)]
        if not matches:
            raise SessionNotFound(prefix)
        if len(matches) > 1:
            raise AmbiguousSessionId(prefix, len(matches))
        return matches[0]

    async def aclose(self) -> None:
        self._closed = True
