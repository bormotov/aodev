"""Project board models and the shared workflow."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from aodev_core.debate import DebateAssignment, DebateContinuation
from aodev_core.domain import (
    AgentConfig,
    Author,
    Session,
    SessionAgentMemberConfig,
    SessionParticipant,
    Turn,
)
from aodev_core.review import ReviewThread
from aodev_core.scenario_runs import ScenarioPhase, ScenarioProgress, ScenarioStatus
from aodev_core.skill_refs import SkillRef

if TYPE_CHECKING:
    from aodev_core.board_artifacts import ArtifactBatch, BoardWorkArtifact
    from aodev_core.board_relations import BoardWorkRelation, RelationInput


class ColumnRole(StrEnum):
    BACKLOG = "backlog"
    IN_PROGRESS = "in_progress"
    DONE = "done"


DEFAULT_COLUMNS = (
    (ColumnRole.BACKLOG, "Backlog"),
    (ColumnRole.IN_PROGRESS, "In progress"),
    (ColumnRole.DONE, "Done"),
)


class BoardAction(StrEnum):
    TAKE = "take"
    FINISH = "finish"


class BoardWorkerOrigin(StrEnum):
    TAKE = "take"
    AGENT_TAKE = "agent_take"
    TAKE_INTO_CHAT = "take_into_chat"
    RUN = "run"


class BoardWorkOutcome(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BoardTaskType(StrEnum):
    TASK = "task"
    BUG = "bug"
    FEATURE = "feature"
    IMPROVEMENT = "improvement"
    IDEAS = "ideas"
    REVIEW = "review"
    DEBATE = "debate"


_WORKFLOW = {
    (ColumnRole.BACKLOG, BoardAction.TAKE): ColumnRole.IN_PROGRESS,
    (ColumnRole.IN_PROGRESS, BoardAction.FINISH): ColumnRole.DONE,
}


class BoardUnavailable(LookupError):
    """The project has no enabled board."""


class BoardColumnNotFound(LookupError):
    """The column is absent from the selected board."""


class BoardCardNotFound(LookupError):
    """The card is absent from the selected board."""


class BoardMoveConflict(RuntimeError):
    """The requested action is unavailable in the card's current column."""


class BoardWorkerConflict(RuntimeError):
    """The selected worker cannot accept the requested result."""


class BoardWorkRequestConflict(RuntimeError):
    """The workflow request ID is already bound to different input."""


class BoardCreationConflict(RuntimeError):
    """The creation identifier was already used with different input."""


class BoardRunConflict(RuntimeError):
    """A launch identifier was reused with different input."""


class BoardResultNotFound(LookupError):
    """A completed result is unavailable in the selected project."""


class BoardReviewCommentNotFound(LookupError):
    """A Review comment is unavailable in the selected run."""


class BoardReviewCommentConflict(RuntimeError):
    """The requested human decision is incompatible with the committed state."""


class BoardDebateNotFound(LookupError):
    """A Debate run is unavailable in the selected scope."""


class BoardDebateConflict(RuntimeError):
    """A Debate continuation is incompatible with the committed state."""


class BoardTaskTypeConflict(RuntimeError):
    """The card task type changed after a launch was reviewed."""


type BoardTaker = Author


@dataclass(frozen=True, slots=True)
class BoardWorkerMember:
    membership_id: str
    agent_id: str
    name: str


def board_agent_membership(
    participants: tuple[SessionParticipant, ...],
    participant_id: str | None,
    agent_id: str,
) -> SessionParticipant | None:
    """Resolve the acting membership from the current session roster."""
    eligible = tuple(
        member
        for member in participants
        if member.kind == "agent"
        and member.agent_id == agent_id
        and (participant_id is None or member.id == participant_id)
    )
    return eligible[0] if len(eligible) == 1 else None


@dataclass(frozen=True, slots=True)
class BoardWorker:
    id: str
    origin: BoardWorkerOrigin
    started_at: str
    actor: Author | None = None
    roster: tuple[BoardWorkerMember, ...] = ()
    session_id: str | None = None
    participant_id: str | None = None
    launch_id: str | None = None
    scenario_controlled: bool = False

    def __post_init__(self) -> None:
        if not self.id or not self.started_at or (self.actor is None and not self.roster):
            raise ValueError("worker requires an identity, start time and actor or roster")
        if not isinstance(self.roster, tuple):
            raise ValueError("worker roster must be an ordered tuple")
        if (self.launch_id or self.participant_id) and not self.session_id:
            raise ValueError("worker launch and participant require a session")
        if self.scenario_controlled and not self.launch_id:
            raise ValueError("scenario worker requires a launch")

    def is_assigned_to(self, session_id: str, participant_id: str | None) -> bool:
        return (
            participant_id is not None
            and self.session_id == session_id
            and (
                self.participant_id == participant_id
                or any(member.membership_id == participant_id for member in self.roster)
            )
        )


@dataclass(frozen=True, slots=True)
class BoardWorkSnapshot:
    title: str
    description: str | None
    result_ceiling: int
    relations: tuple[BoardWorkRelation, ...] = ()
    artifacts: tuple[BoardWorkArtifact, ...] = ()

    def __post_init__(self) -> None:
        if self.result_ceiling < 0:
            raise ValueError("result ceiling cannot be negative")
        if not isinstance(self.relations, tuple):
            raise ValueError("snapshot relations must be an ordered tuple")


@dataclass(frozen=True, slots=True)
class BoardWork:
    worker: BoardWorker
    snapshot: BoardWorkSnapshot
    turn_id: str | None = None
    input_message_id: str | None = None


@dataclass(frozen=True, slots=True)
class BoardColumn:
    id: str
    role: ColumnRole
    label: str

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("column label must be nonblank")


@dataclass(frozen=True, slots=True)
class BoardCard:
    id: str
    column_id: str
    title: str
    description: str | None = None
    taker: BoardTaker | None = None
    task_type: BoardTaskType = BoardTaskType.TASK
    active_workers: tuple[BoardWorker, ...] = ()
    result_count: int = 0

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("card title must be nonblank")
        try:
            object.__setattr__(self, "task_type", BoardTaskType(self.task_type))
        except ValueError as exc:
            raise ValueError("card task type is invalid") from exc

    def is_stalled(self, role: ColumnRole) -> bool:
        return role == ColumnRole.IN_PROGRESS and not self.active_workers

    def start_work(self, worker: BoardWorker, in_progress_id: str) -> BoardCard:
        if any(current.id == worker.id for current in self.active_workers):
            raise BoardWorkerConflict("worker has already started")
        taker = self.taker
        if taker is None and worker.origin != BoardWorkerOrigin.RUN:
            taker = worker.actor
        return replace(
            self,
            column_id=in_progress_id,
            taker=taker,
            active_workers=(*self.active_workers, worker),
        )

    def settle_work(
        self,
        worker_id: str,
        outcome: BoardWorkOutcome,
        in_progress_id: str,
        done_id: str,
        *,
        automatic: bool = False,
    ) -> BoardCard:
        target = next((worker for worker in self.active_workers if worker.id == worker_id), None)
        if target is None or (target.scenario_controlled and not automatic):
            raise BoardWorkerConflict("worker is unavailable for this outcome")
        remaining = tuple(worker for worker in self.active_workers if worker.id != worker_id)
        done = not remaining and outcome == BoardWorkOutcome.COMPLETED
        return replace(
            self,
            column_id=done_id if done else in_progress_id,
            active_workers=remaining,
            result_count=self.result_count + 1,
        )


@dataclass(frozen=True, slots=True)
class BoardWorkStartReceipt:
    card: BoardCard
    work: BoardWork
    reused: bool = False


class BoardTakeAssignmentConflict(RuntimeError):
    """Agent Take found multiple assignments or a scenario-controlled assignment."""

    def __init__(self, candidates: tuple[BoardWorker, ...]) -> None:
        self.candidates = candidates
        self.reason = "ambiguous_assignment" if len(candidates) > 1 else "scenario_controlled"
        super().__init__(self.reason)


def board_take_assignment(
    card: BoardCard, session_id: str, participant_id: str
) -> BoardWorker | None:
    matches = tuple(
        worker
        for worker in card.active_workers
        if worker.is_assigned_to(session_id, participant_id)
    )
    if len(matches) > 1 or (matches and matches[0].scenario_controlled):
        raise BoardTakeAssignmentConflict(matches)
    return matches[0] if matches else None


@dataclass(frozen=True, slots=True)
class BoardAssignment:
    card_id: str
    title: str
    task_type: BoardTaskType
    column: BoardColumn
    worker: BoardWorker


class BoardRunSkillUnavailable(RuntimeError):
    """The requested Skill is unavailable to the admitted membership."""


@dataclass(frozen=True, slots=True)
class BoardRequestedSkill:
    skill_ref: str
    skill_name: str


type BoardRunSkillResolver = Callable[
    [AgentConfig, tuple[str, ...]], Awaitable[tuple[BoardRequestedSkill, str | None] | None]
]


def _quote_skill_value(value: str) -> str:
    encoded = json.dumps(value, ensure_ascii=False)
    return "".join(
        char if char.isprintable() else json.dumps(char, ensure_ascii=True)[1:-1]
        for char in encoded
    )


def board_run_opening_message(
    description: str,
    skill: BoardRequestedSkill | None = None,
    *,
    ambiguous_skill_id: str | None = None,
) -> str:
    if not description.strip():
        raise ValueError("card description must be nonblank to start a run")
    if skill is None:
        return description
    name = _quote_skill_value(skill.skill_name)
    if ambiguous_skill_id is not None:
        skill_id = _quote_skill_value(ambiguous_skill_id)
        name += f" (skill_id {skill_id})"
    return f"Use the Skill {name} for this task.\n\n{description}"


@dataclass(frozen=True, slots=True)
class BoardRunLaunch:
    """Validated, one-launch input captured from a project board card."""

    launch_id: str
    task_type: BoardTaskType
    description: str | None
    participants: tuple[SessionAgentMemberConfig, ...]
    max_proposals: int | None = None
    input_result_id: str | None = None
    holder_index: int | None = None
    max_rounds: int | None = None
    work_actor: Author | None = None
    skill_ref: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.launch_id, str) or not self.launch_id.strip():
            raise ValueError("launch identifier must be nonblank")
        try:
            object.__setattr__(self, "task_type", BoardTaskType(self.task_type))
        except ValueError as exc:
            raise ValueError("launch task type is invalid") from exc
        if self.description is None and self.work_actor is not None:
            # The versioned workflow captures the current brief inside admission.
            pass
        elif not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("launch description must be nonblank")
        if not isinstance(self.participants, tuple) or any(
            not isinstance(member, SessionAgentMemberConfig) for member in self.participants
        ):
            raise ValueError("launch participants must be session agent member configs")
        if self.task_type in (BoardTaskType.IDEAS, BoardTaskType.REVIEW, BoardTaskType.DEBATE):
            if not 2 <= len(self.participants) <= 4:
                raise ValueError(
                    f"{self.task_type.title()} launch must contain two to four agent memberships"
                )
        if not 1 <= len(self.participants) <= 4:
            raise ValueError("launch must contain between one and four agent memberships")
        if self.skill_ref is not None:
            if self.work_actor is None or len(self.participants) != 1:
                raise ValueError("skill_ref requires an ordinary single-agent v2 run")
            if not isinstance(self.skill_ref, str) or SkillRef.parse(self.skill_ref).legacy:
                raise ValueError("skill_ref must be a canonical qualified Skill reference")
        names = tuple(member.display_name.casefold() for member in self.participants)
        if len(names) != len(set(names)):
            raise ValueError("launch participant names must be distinct")
        if self.task_type is BoardTaskType.IDEAS:
            if self.max_proposals is None:
                object.__setattr__(self, "max_proposals", 3)
            elif (
                isinstance(self.max_proposals, bool)
                or not isinstance(self.max_proposals, int)
                or not 1 <= self.max_proposals <= 10
            ):
                raise ValueError("Ideas proposal limit must be an integer from one to ten")
        elif self.max_proposals is not None:
            raise ValueError("proposal limit is only valid for Ideas launches")
        if self.task_type is BoardTaskType.REVIEW:
            if type(self.holder_index) is not int or not 0 <= self.holder_index < len(
                self.participants
            ):
                raise ValueError("Review requires the holder index in the confirmed roster")
        elif self.holder_index is not None:
            raise ValueError("holder index is only valid for Review launches")
        if self.task_type in (BoardTaskType.REVIEW, BoardTaskType.DEBATE):
            if self.max_rounds is None:
                object.__setattr__(self, "max_rounds", 3)
            elif type(self.max_rounds) is not int or not 1 <= self.max_rounds <= 10:
                raise ValueError("round limit must be an integer from one to ten")
        elif self.max_rounds is not None:
            raise ValueError("round limit is only valid for Review and Debate launches")
        if self.input_result_id is not None and (
            not isinstance(self.input_result_id, str) or not self.input_result_id.strip()
        ):
            raise ValueError("input result identifier must be nonblank")


@dataclass(frozen=True, slots=True)
class BoardRunHistoryRef:
    """Durable link from a card to one launched session."""

    launch_id: str
    session_id: str
    turn_id: str
    task_type: BoardTaskType
    created_at: str
    available: bool
    scenario_status: str | None = None
    result_id: str | None = None
    requested_skill: BoardRequestedSkill | None = None

    def __post_init__(self) -> None:
        if not self.launch_id or not self.session_id or not self.turn_id:
            raise ValueError("run history requires launch, session and turn identifiers")
        try:
            object.__setattr__(self, "task_type", BoardTaskType(self.task_type))
        except ValueError as exc:
            raise ValueError("run history task type is invalid") from exc
        if not self.created_at:
            raise ValueError("run history requires a creation timestamp")
        if not isinstance(self.available, bool):
            raise ValueError("run history availability must be boolean")


@dataclass(frozen=True, slots=True)
class BoardSessionLaunch:
    session_id: str
    created_at: str


@dataclass(frozen=True, slots=True)
class BoardSessionState:
    id: str
    project_id: str | None
    title: str
    active_turn_id: str | None
    waiting_actor: Author | None = None


def recent_board_sessions(
    launches: tuple[BoardSessionLaunch, ...],
    visible_sessions: dict[str, BoardSessionState],
    viewer: Author,
) -> list[BoardSessionLaunch]:
    """Rank distinct launch links using only session state visible to the caller."""

    def priority(launch: BoardSessionLaunch) -> tuple[int, datetime]:
        session = visible_sessions.get(launch.session_id)
        activity = 0
        if session is not None and session.active_turn_id is not None:
            activity = 2 if session.waiting_actor == viewer else 1
        return activity, datetime.fromisoformat(launch.created_at)

    by_id = sorted(launches, key=lambda launch: launch.session_id)
    return sorted(by_id, key=priority, reverse=True)[:3]


@runtime_checkable
class BoardSessionLaunchStore(Protocol):
    async def list_board_session_launches(
        self, workspace_id: str, project_id: str, card_id: str | None = None
    ) -> dict[str, tuple[BoardSessionLaunch, ...]]:
        """Return the newest launch per session, grouped by card."""
        ...


@runtime_checkable
class BoardSessionStateStore(Protocol):
    async def get_board_session_states(
        self, session_ids: set[str]
    ) -> dict[str, BoardSessionState]: ...


@dataclass(frozen=True, slots=True)
class BoardRunAdmission:
    """Atomic board launch result, with persistence records on a fresh admission."""

    launch_id: str
    session_id: str
    turn_id: str
    task_type: BoardTaskType
    session: Session | None
    turn: Turn | None
    replayed: bool
    input_result_id: str | None = None
    input_result_document: str | None = None
    worker_id: str | None = None
    requested_skill: BoardRequestedSkill | None = None


@dataclass(frozen=True, slots=True)
class BoardReviewTurn:
    turn: Turn
    progress: ScenarioProgress
    assigned: tuple[ReviewThread, ...]
    input_result_document: str | None


@dataclass(frozen=True, slots=True)
class BoardDebateTurn:
    turn: Turn
    progress: ScenarioProgress
    assignment: DebateAssignment
    input_result_document: str | None


@dataclass(frozen=True, slots=True)
class BoardDebateContinuation:
    session_id: str
    progress: ScenarioProgress
    replayed: bool


@dataclass(frozen=True, slots=True)
class BoardTransition:
    source_column_id: str
    action: BoardAction
    destination_column_id: str


@dataclass(frozen=True, slots=True)
class ProjectBoard:
    project_id: str
    columns: tuple[BoardColumn, ...]
    cards: tuple[BoardCard, ...]

    @property
    def transitions(self) -> tuple[BoardTransition, ...]:
        ids = {column.role: column.id for column in self.columns}
        return tuple(
            BoardTransition(ids[source], action, ids[destination])
            for (source, action), destination in _WORKFLOW.items()
        )


def board_destination(source: ColumnRole, action: BoardAction) -> ColumnRole:
    destination = _WORKFLOW.get((source, action))
    if destination is None:
        raise BoardMoveConflict(f"cannot {action} a card in {source}")
    return destination


@runtime_checkable
class ProjectBoardStore(Protocol):
    async def is_board_enabled(self, workspace_id: str, project_id: str) -> bool: ...

    async def set_board_enabled(
        self, workspace_id: str, project_id: str, enabled: bool
    ) -> None: ...

    async def get_board(self, workspace_id: str, project_id: str) -> ProjectBoard: ...

    async def rename_board_column(
        self, workspace_id: str, project_id: str, column_id: str, label: str
    ) -> BoardColumn: ...

    async def get_board_card(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> BoardCard: ...

    async def update_board_card_task_type(
        self, workspace_id: str, project_id: str, card_id: str, task_type: BoardTaskType
    ) -> BoardCard: ...

    async def create_board_card(
        self,
        workspace_id: str,
        project_id: str,
        *,
        creation_id: str,
        title: str,
        description: str | None = None,
        task_type: BoardTaskType = BoardTaskType.TASK,
        relations: tuple[RelationInput, ...] = (),
        artifacts: ArtifactBatch = (),
    ) -> BoardCard: ...

    async def take_board_card(
        self, workspace_id: str, project_id: str, card_id: str, taker: BoardTaker
    ) -> BoardCard: ...

    async def finish_board_card(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> BoardCard: ...


@runtime_checkable
class ProjectBoardRunStore(ProjectBoardStore, Protocol):
    async def list_board_card_runs(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> tuple[BoardRunHistoryRef, ...]: ...

    async def create_board_run(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        launch: BoardRunLaunch,
        *,
        resolve_skill: BoardRunSkillResolver | None = None,
    ) -> BoardRunAdmission: ...

    async def update_board_run_progress(
        self,
        session_id: str,
        *,
        expected_phase: ScenarioPhase,
        phase: ScenarioPhase,
        completed_steps: int,
        total_steps: int,
        failure_count: int,
    ) -> ScenarioProgress | None: ...

    async def save_board_run_private_response(
        self, session_id: str, phase: ScenarioPhase, membership_id: str, response_json: str
    ) -> bool: ...

    async def publish_board_run_result(
        self, session_id: str, result_id: str, created_at: str, document_json: str
    ) -> bool: ...

    async def terminate_board_run(self, session_id: str, status: ScenarioStatus) -> bool: ...


@runtime_checkable
class ProjectBoardReviewStore(ProjectBoardRunStore, Protocol):
    async def get_board_review_turn(self, session_id: str) -> BoardReviewTurn | None: ...

    async def settle_board_review_turn(
        self,
        session_id: str,
        turn_id: str,
        round_number: int,
        phase: ScenarioPhase,
        response: object,
    ) -> ScenarioProgress | None: ...

    async def close_board_review_comment(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        launch_id: str,
        comment_id: str,
        actor: Author,
        actor_name: str,
    ) -> ReviewThread: ...

    async def publish_board_review_result(
        self, session_id: str, round_number: int, result_id: str, created_at: str
    ) -> bool: ...


@runtime_checkable
class ProjectBoardDebateStore(ProjectBoardRunStore, Protocol):
    async def get_board_debate_turn(self, session_id: str) -> BoardDebateTurn | None: ...

    async def settle_board_debate_turn(
        self,
        session_id: str,
        turn_id: str,
        round_number: int,
        phase: ScenarioPhase,
        response: object,
    ) -> ScenarioProgress | None: ...

    async def continue_board_debate(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        launch_id: str,
        request: DebateContinuation,
        actor: Author,
        actor_name: str,
    ) -> BoardDebateContinuation: ...
