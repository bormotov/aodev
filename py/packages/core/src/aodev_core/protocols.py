"""Structural interfaces the agent loop drives.

Adapters and test doubles implement these protocols structurally, without
inheriting from anything in this package.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from aodev_core.agent_roles import AgentRole, AgentRoleReference, AgentRoleSettings, RoleId
from aodev_core.board_artifacts import ArtifactRemovalPreview
from aodev_core.domain import (
    DEFAULT_MEMORY_QUERY,
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    BackendErrorHistoryEntry,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    DeferredSystemInput,
    DocumentationManifest,
    MemoryInput,
    MemoryPatch,
    MemoryQuery,
    MemoryRecord,
    MemorySaveActivity,
    Message,
    Page,
    ParticipantState,
    Project,
    Session,
    SessionAgentMemberConfig,
    SessionSummary,
    Skill,
    SkillMetadata,
    ToolApproval,
    ToolCall,
    ToolMessage,
    ToolResult,
    ToolSpec,
    Turn,
    TurnExecution,
    UserMessage,
)
from aodev_core.session_panel import SessionPanel
from aodev_core.tool_approvals import ToolApprovalRequest, ToolApprovalRequestStatus

if TYPE_CHECKING:
    from aodev_core.board_edits import BoardEditPreview, BoardEditReceipt
    from aodev_core.board_relations import RelationApprovalResolution, RelationReview
    from aodev_core.change_plans import (
        ChangePlanApproval,
        ChangePlanDetail,
        ChangePlanEvent,
        ChangePlanMetadata,
        ChangePlanStatus,
        ConfigurationSnapshot,
        PendingChangePlan,
        PlanJournalEntry,
        RegisteredWorkspace,
    )
    from aodev_core.command_history import SessionFeedEvent
    from aodev_core.user_input import (
        UserInputAnswer,
        UserInputCheckpoint,
        UserInputRequest,
        UserInputResolutionRecord,
    )


@runtime_checkable
class InferenceBackend(Protocol):
    """Streams completion chunks for a prompt."""

    def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]: ...

    async def aclose(self) -> None: ...

    @property
    def capabilities(self) -> Capabilities: ...


@runtime_checkable
class BackendHealth(Protocol):
    """Reports whether a backend is ready to serve requests."""

    async def check(self, load: bool = False) -> BackendStatus: ...


@runtime_checkable
class BackendModelCatalog(Protocol):
    """Lists model identifiers currently available from a supporting backend."""

    async def list_models(self) -> tuple[str, ...]: ...


@runtime_checkable
class ToolExecutor(Protocol):
    """Executes native tool calls on behalf of a backend.

    The loop owns the executor and hands it to native-mode backends on the
    completion request.  A backend's tool callbacks call :meth:`submit` from a
    worker thread and block until the loop resolves and executes the call,
    so the model receives the tool result inline.
    """

    def submit(self, call: ToolCall) -> ToolResult:
        """Submit a call and block the calling thread until it is resolved."""
        ...

    def reject(self, call: ToolCall, detail: str) -> None:
        """Release a submitter without executing its call."""
        ...

    def abort(self, detail: str) -> None:
        """Release every blocked submitter (turn failed or stream closed)."""
        ...


@runtime_checkable
class SkillStore(Protocol):
    """Stores reusable instructions referenced by agents."""

    async def create_skill(self, skill: Skill) -> Skill:
        """Create a skill, rejecting a duplicate identity."""
        ...

    async def get_skill(self, skill_id: str) -> Skill: ...

    async def list_skills(self) -> tuple[Skill, ...]:
        """Return skills ordered by opaque ID."""
        ...

    async def update_skill(self, skill: Skill) -> Skill: ...

    async def replace_imported_skill(self, skill: Skill) -> Skill:
        """Persist imported text files and provenance with the Skill record."""
        ...

    async def delete_skill(self, skill_id: str) -> None:
        """Delete a skill only when no durable agent references it."""
        ...


@runtime_checkable
class ManagedSkillStore(SkillStore, Protocol):
    """Atomic managed writes and bounded listing for Skill resources."""

    async def create_managed_skill(self, skill: Skill) -> Skill: ...

    async def install_managed_skill(self, skill: Skill, *, expected: Skill | None = None) -> Skill:
        """Create or compare-and-replace an imported Skill atomically."""
        ...

    async def patch_skill(self, skill_id: str, update: Callable[[Skill], Skill]) -> Skill:
        """Apply a merge patch to current values while enforcing managed name rules."""
        ...

    async def list_skill_metadata(self) -> tuple[SkillMetadata, ...]: ...

    async def list_skills_page(
        self, limit: int = 50, cursor: str | None = None, *, sort: str | None = None
    ) -> Page[Skill]: ...


ResolveSkillAttachments = Callable[[Agent, tuple[Skill, ...]], Agent]


@runtime_checkable
class AgentStore(Protocol):
    """Manages agents and resolves a selected agent for a session.

    Writes validate all attached skill IDs before changing the record."""

    async def create_agent(
        self, agent: Agent, *, resolve_attachments: ResolveSkillAttachments | None = None
    ) -> Agent:
        """Create a record and atomically check its active name for conflicts."""
        ...

    async def get_agent(self, agent_id: str) -> Agent: ...

    async def list_agents(
        self,
        limit: int = 50,
        cursor: str | None = None,
        *,
        workspace_id: str | None = None,
        sort: str | None = None,
    ) -> Page[Agent]:
        """Page through eligible active and archived agents in ascending ID order.

        A workspace includes its own agents and global agents. Without a
        workspace only global agents are eligible. The limit must be between
        1 and 200. Treat the cursor as opaque.
        """
        ...

    async def update_agent(self, agent: Agent) -> Agent:
        """Replace settings for the same ID while preserving archival state."""
        ...

    async def patch_agent(
        self,
        agent_id: str,
        update: Callable[[Agent], Agent],
        *,
        resolve_attachments: ResolveSkillAttachments | None = None,
    ) -> Agent:
        """Apply a synchronous configuration update to the current active agent.

        The callback can validate against current settings before returning a
        revised record with the same ID and archival state. Callback failures
        leave the saved record unchanged. The optional attachment resolver
        sees the managed Skills from the same transaction, before the update.
        """
        ...

    async def archive_agent(self, agent_id: str) -> Agent: ...

    async def delete_agent(self, agent_id: str) -> None: ...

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
        """Atomically select an eligible active agent and create a session.

        An out-of-scope agent raises AgentNotFound. ``role_ids`` are validated
        as active global roles under the same lock or transaction and stored
        with the session in first occurrence order.
        """
        ...

    async def create_group_for_agents(
        self,
        agent_participants: Sequence[SessionAgentMemberConfig],
        title: str | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
    ) -> Session:
        """Atomically validate and create one to four ordered memberships."""
        ...

    async def resolve_agent_for_participant(
        self, session_id: str, participant_id: str
    ) -> AgentConfig:
        """Resolve the current agent configuration referenced by one membership."""
        ...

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
        """Atomically append one input, start its first recipient and queue the rest."""
        ...


ResolveLegacySettings = Callable[
    [Agent, tuple[Skill, ...], tuple[Project, ...]], Awaitable[AgentRoleSettings]
]


@runtime_checkable
class AgentRoleStore(Protocol):
    """Global roles and references, with membership guarded by the agent write transaction."""

    async def create_role(self, role: AgentRole) -> AgentRole: ...

    async def get_role(self, role_id: RoleId) -> AgentRole: ...

    async def list_roles(
        self,
        limit: int,
        cursor: str | None,
        *,
        include_archived: bool = False,
        sort: str | None = None,
    ) -> Page[AgentRole]: ...

    async def patch_role(
        self, role_id: RoleId, update: Callable[[AgentRole], AgentRole]
    ) -> AgentRole: ...

    async def duplicate_role(self, role_id: RoleId, new_id: RoleId, name: str) -> AgentRole: ...

    async def archive_role(self, role_id: RoleId) -> AgentRole: ...

    async def restore_role(self, role_id: RoleId, name: str | None = None) -> AgentRole: ...

    async def list_role_agents(
        self, role_id: RoleId, limit: int, cursor: str | None, *, sort: str | None = None
    ) -> Page[AgentRoleReference]: ...


@runtime_checkable
class ProjectStore(Protocol):
    """Persists project metadata validated by the host."""

    async def create_project(self, project: Project) -> Project: ...

    async def get_project(self, project_id: str) -> Project: ...

    async def list_projects(self) -> tuple[Project, ...]: ...

    async def bind_project_legacy_scope(self, project_id: str, scope_id: str) -> Project: ...


@runtime_checkable
class RegisteredWorkspaceStore(Protocol):
    async def list_registered_workspaces(self) -> tuple[RegisteredWorkspace, ...]: ...


@runtime_checkable
class ConfigurationPlanSnapshotStore(Protocol):
    async def configuration_plan_snapshot(self, session_id: str) -> ConfigurationSnapshot: ...

    def configuration_transaction(self) -> AbstractAsyncContextManager[None]: ...


@runtime_checkable
class ChangePlanStore(Protocol):
    """Persists immutable change plans, approvals, and item journals.

    A plan is stored once under its proposer, session and reviewer. Approvals
    are keyed by ``(plan_id, reviewer_id)`` so only the bound reviewer can
    claim one, and item journal entries are append-only after that approval.
    """

    async def create_change_plan(self, plan: PendingChangePlan) -> bool:
        """Insert an immutable submission; a repeated ID keeps its first payload."""
        ...

    async def list_change_plans(
        self, session_id: str, reviewer_id: str
    ) -> tuple[PendingChangePlan, ...]:
        """Return the session's plans bound to ``reviewer_id`` in creation order."""
        ...

    async def list_change_plans_page(
        self,
        reviewer_id: str,
        status: ChangePlanStatus | None,
        *,
        session_id: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
        configuration: bool = False,
    ) -> Page[ChangePlanMetadata]:
        """Page plan metadata. A null status includes all states within a session."""
        ...

    async def get_change_plan(
        self, plan_id: str, reviewer_id: str, *, configuration: bool = False
    ) -> ChangePlanDetail | None: ...

    async def record_change_plan_approval(
        self,
        approval: ChangePlanApproval,
        *,
        allow_applied: bool = True,
        configuration: bool = False,
    ) -> ChangePlanApproval | None:
        """Claim or resume approval. Optionally allow replay of a completed application."""
        ...

    async def decline_change_plan(
        self, plan_id: str, reviewer_id: str, *, configuration: bool = False
    ) -> bool:
        """Close a pending plan and record its event. Return whether the transition won."""
        ...

    async def finalize_change_plan(self, plan_id: str, reviewer_id: str) -> bool:
        """Return whether the plan is applied, finalizing it if all outcomes are present."""
        ...

    async def append_change_plan_item(self, entry: PlanJournalEntry) -> bool:
        """Append the next event for an approved item, preserving terminal outcomes."""
        ...

    async def list_change_plan_items(self, plan_id: str) -> tuple[PlanJournalEntry, ...]:
        """Return every journal entry for ``plan_id`` in item and sequence order."""
        ...

    async def latest_change_plan_event(self, session_id: str, reviewer_id: str) -> int:
        """Capture the starting sequence for a new subscription to this scope."""
        ...

    async def list_change_plan_events(
        self,
        session_id: str,
        reviewer_id: str,
        *,
        after: int,
        retained_since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[ChangePlanEvent, ...] | None:
        """Read committed events after a sequence, or None if the replay anchor is unavailable."""
        ...


@runtime_checkable
class ProjectManagementStore(ProjectStore, Protocol):
    """Manages projects within an explicitly selected workspace."""

    async def get_project(self, project_id: str, *, workspace_id: str | None = None) -> Project: ...

    async def list_projects_page(
        self,
        workspace_id: str,
        limit: int = 50,
        cursor: str | None = None,
        *,
        sort: str | None = None,
    ) -> Page[Project]: ...

    async def patch_project(
        self, workspace_id: str, project_id: str, update: Callable[[Project], Project]
    ) -> Project: ...

    async def delete_project(self, workspace_id: str, project_id: str) -> None: ...

    async def set_openspec_enabled(
        self, workspace_id: str, project_id: str, enabled: bool
    ) -> Project:
        """Store the OpenSpec opt-in and record one change event in one commit."""
        ...

    async def record_openspec_event(self, project_id: str) -> None:
        """Record one OpenSpec change event for an existing project."""
        ...


@runtime_checkable
class MemorySaveStore(Protocol):
    """Claims ordinary activity once, using committed message IDs as boundaries."""

    async def claim_memory_save_activity(
        self, session_id: str, through_message_id: str, *, limit: int
    ) -> MemorySaveActivity | None:
        """Claim a new range and return its latest user and assistant messages.

        Return None when the boundary is absent, ambiguous, or already covered.
        The limit bounds the returned messages, independent of the claimed range.
        """
        ...


@runtime_checkable
class DeferredSystemInputStore(Protocol):
    """Durable idempotent inbox for system-originated session input."""

    async def enqueue_system_input(self, item: DeferredSystemInput) -> bool: ...

    async def pending_system_inputs(self, session_id: str) -> tuple[DeferredSystemInput, ...]: ...

    async def mark_system_input_delivered(
        self, session_id: str, delivery_id: str, delivered_at: str
    ) -> bool: ...


@runtime_checkable
class SessionStore(Protocol):
    """Persists sessions and their ordered message history.

    Nothing SQLite-specific (or store-specific) leaks through this protocol: ids
    and cursors are opaque strings. A session stores an agent reference; reads
    resolve its current configuration so a cluster can adopt a different store.
    """

    async def create(
        self,
        agent: AgentConfig,
        title: str | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
        role_ids: Sequence[str] = (),
    ) -> Session:
        """Create a session with its fixed user and agent memberships.

        The agent membership references the stored agent and owns ``role_ids``;
        the user membership represents the local human. Both membership IDs are
        generated once and are stable for the session's lifetime.
        """
        ...

    async def get(self, session_id: str) -> Session: ...

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> Sequence[Message]:
        """Append messages and return the stored messages (with ids and
        timestamps) so callers can report stable identifiers.

        A message's optional ``participant_id`` must name a membership of this
        session; an invalid local reference rejects the whole append.
        """
        ...

    async def list_messages(
        self,
        session_id: str,
        limit: int,
        cursor: str | None = None,
        *,
        visible_only: bool = False,
    ) -> Page[Message]:
        """List one session's messages in ascending append order, paginated by
        an opaque cursor. When requested, visibility is applied before
        pagination. Raises SessionNotFound for an unknown session."""
        ...

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
        *,
        project_id: str | None = None,
    ) -> Page[SessionSummary]: ...

    async def set_title(self, session_id: str, title: str) -> None: ...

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
        """Apply supplied session fields atomically.

        ``update_project`` distinguishes an omitted membership field from an
        explicit ``project_id=None``. A destination is checked against the
        supplied workspace in the same write operation.
        """
        ...

    async def delete(self, session_id: str) -> None: ...

    async def resolve_id(self, prefix: str) -> str: ...

    async def latest_session_feed_event(self, session_id: str, reviewer_id: str) -> int: ...

    async def list_session_feed_events(
        self,
        session_id: str,
        reviewer_id: str,
        *,
        after: int,
        retained_since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[SessionFeedEvent, ...] | None: ...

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
        """Commit one model response and its accounting under the same write.

        A committed step cannot append again or add its usage again.
        """
        ...

    async def aclose(self) -> None: ...


@runtime_checkable
class ParticipantStateStore(Protocol):
    """Persists context by session and membership."""

    async def get_participant_state(self, session_id: str, participant_id: str) -> ParticipantState:
        """Read context or default values for a member with no context yet.

        Raise SessionNotFound or ParticipantReferenceError for invalid ownership.
        """
        ...


@runtime_checkable
class ToolApprovalStore(Protocol):
    """Durable active approvals and pending user decisions for tool calls."""

    async def create_tool_approval(self, approval: ToolApproval) -> None: ...

    async def find_tool_approval(
        self, session_id: str, participant_id: str, tool_id: str
    ) -> ToolApproval | None: ...

    async def list_tool_approvals(self, session_id: str) -> tuple[ToolApproval, ...]: ...

    async def revoke_tool_approval(self, session_id: str, approval_id: str) -> bool: ...

    async def revoke_tool_approvals_for_tool(
        self, session_id: str, participant_id: str, tool_id: str
    ) -> int: ...

    async def create_tool_approval_request(self, request: ToolApprovalRequest) -> None: ...

    async def get_tool_approval_request(
        self, session_id: str, request_id: str
    ) -> ToolApprovalRequest | None: ...

    async def list_pending_tool_approval_requests(
        self, session_id: str
    ) -> tuple[ToolApprovalRequest, ...]: ...

    async def resolve_tool_approval_request(
        self,
        session_id: str,
        request_id: str,
        decision: str,
        updated_at: str,
        approval: ToolApproval | None = None,
    ) -> tuple[ToolApprovalRequest, bool] | None: ...

    async def close_tool_approval_requests(
        self, turn_id: str, status: ToolApprovalRequestStatus, updated_at: str
    ) -> int: ...

    async def expire_interrupted_tool_approval_requests(self, updated_at: str) -> int: ...

    async def record_tool_call_approval(
        self, session_id: str, call_id: str, approval_id: str
    ) -> bool: ...


class MemoryList(Protocol):
    author: Author

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]: ...


@runtime_checkable
class Memory(MemoryList, Protocol):
    """Storage adapter for persistent knowledge."""

    async def add(self, entry: MemoryInput) -> MemoryRecord: ...

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord: ...

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Sequence[MemoryRecord]: ...

    async def update(self, memory_id: str, patch: MemoryPatch) -> MemoryRecord: ...

    async def delete(self, memory_id: str, *, query: MemoryQuery | None = None) -> None: ...


@runtime_checkable
class DocumentationSource(Protocol):
    """Read-only built-in documentation loaded from the packaged artifact."""

    author: Author
    manifest: DocumentationManifest

    async def get(
        self, memory_id: str, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> MemoryRecord: ...

    async def search(
        self, text: str, limit: int, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Sequence[MemoryRecord]: ...

    async def list(
        self, limit: int, cursor: str | None = None, *, query: MemoryQuery = DEFAULT_MEMORY_QUERY
    ) -> Page[MemoryRecord]: ...

    def counts_by_audience(self) -> Mapping[str, int]: ...

    def statistics(self) -> dict[str, object]: ...


@runtime_checkable
class Tool(Protocol):
    """A capability an agent can invoke."""

    spec: ToolSpec

    async def invoke(self, call: ToolCall) -> ToolResult: ...


@runtime_checkable
class BoardEditReviewTool(Tool, Protocol):
    workspace_id: str

    async def prepare_board_edit(self, call: ToolCall, preview_id: str) -> BoardEditPreview: ...


@runtime_checkable
class BoardEditApprovalHandler(Protocol):
    async def approve_board_edit(
        self,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str,
        workspace_id: str,
        preview: BoardEditPreview,
    ) -> BoardEditReceipt: ...


@runtime_checkable
class BoardArtifactReviewTool(Tool, Protocol):
    async def prepare_artifact_removal(
        self, call: ToolCall, preview_id: str
    ) -> ArtifactRemovalPreview: ...


@runtime_checkable
class BoardArtifactApprovalHandler(Protocol):
    async def approve_board_artifact(
        self,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str,
        preview: ArtifactRemovalPreview,
    ) -> None: ...


@runtime_checkable
class BoardRelationReviewTool(Tool, Protocol):
    workspace_id: str

    def relation_review_required(self, call: ToolCall) -> bool: ...

    async def prepare_relation_review(self, call: ToolCall, preview_id: str) -> RelationReview: ...


@runtime_checkable
class BoardRelationApprovalHandler(Protocol):
    async def approve_board_relation(
        self,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str,
        workspace_id: str,
        review: RelationReview,
    ) -> RelationApprovalResolution: ...


@runtime_checkable
class LabeledTool(Protocol):
    """A tool that can name its call target for display.

    The lookup is synchronous and must not perform I/O or raise for a normal
    call. The loop treats ``None`` as unlabeled and never fails a turn because
    a label is unavailable.
    """

    def call_label(self, call: ToolCall) -> str | None: ...


@runtime_checkable
class ToolRegistry(Protocol):
    """Resolves tools by name and lists their specs.

    ``author_for`` reports the identity of the producer behind an entry, fixed
    when the entry was registered, so a result is attributed to the entry that
    was actually invoked rather than to a name a provider reported.
    """

    def get(self, name: str) -> Tool: ...

    def author_for(self, name: str) -> Author: ...

    def specs(self) -> Sequence[ToolSpec]: ...


@runtime_checkable
class ToolApprovalHandler(Protocol):
    """Runtime admission boundary for a tool call in one session turn."""

    async def sync_effective_tools(
        self, session_id: str, participant_id: str, tool_ids: frozenset[str]
    ) -> None: ...

    async def authorize(
        self,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str,
        eligible_for_reuse: bool,
    ) -> str | None: ...

    async def record_call_approval(
        self, session_id: str, call_id: str, approval_id: str
    ) -> bool: ...


@runtime_checkable
class Clock(Protocol):
    """Provides the current time."""

    def now(self) -> datetime: ...


@runtime_checkable
class IdGenerator(Protocol):
    """Produces opaque identifiers."""

    def new_id(self) -> str: ...


@runtime_checkable
class TurnStore(Protocol):
    """Persists turn records and enforces one active turn per session.

    Turns are owned by the runtime, not by any HTTP connection. A session has at
    most one running turn; the store enforces this so a second process cannot
    start a second active turn for the same session.
    """

    async def create_turn(self, turn: Turn) -> None:
        """Insert a running turn record. Rejected if the session already has a
        running turn (store raises the documented conflict error)."""
        ...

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
        """Conditionally finish a turn. Returns True when the turn was running
        and is now terminal; False when it was already terminal.
        Source is stored only for a failed outcome."""
        ...

    async def stop_group_message(
        self,
        session_id: str,
        message_id: str,
        active_turn_id: str,
        *,
        partial_message: AssistantMessage | None,
        finished_at: str,
    ) -> bool:
        """Atomically cancel the active and queued turns for one group input."""
        ...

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
        """Finish one group turn and activate its next queued turn atomically."""
        ...

    async def reconcile_group_turns(
        self, *, reason: str, detail: str, finished_at: str, source: Author
    ) -> int:
        """Fail interrupted group turns, cancel undispatched work and release queues."""
        ...

    async def get_turn(self, turn_id: str) -> Turn | None:
        """Fetch a turn record by id, or None when unknown."""
        ...

    async def active_turn_for_session(self, session_id: str) -> Turn | None:
        """Return the session's running turn, or None when none is active."""
        ...

    async def mark_orphans(
        self,
        *,
        reason: str,
        detail: str,
        finished_at: str,
        source: Author,
    ) -> int:
        """Mark every running turn without a durable user-input continuation as
        failed with the given reason, returning the number of turns marked.

        Terminal turns are unchanged, and durably suspended turns — waiting for
        an answer or holding one until resumption — remain active."""
        ...


@runtime_checkable
class TurnExecutionStore(Protocol):
    async def complete_turn_execution(
        self, turn_id: str, captured: TurnExecution
    ) -> TurnExecution | None:
        """Fill missing execution metadata on the matching running turn."""
        ...


@runtime_checkable
class BackendErrorHistoryStore(Protocol):
    async def list_backend_errors(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[BackendErrorHistoryEntry]:
        """Page backend failures in completion order, with legacy rows first.

        Raises SessionNotFound for unknown sessions and ValueError for invalid cursors.
        """
        ...


@runtime_checkable
class InterruptionStore(Protocol):
    """Atomically commits a repetition-interrupted turn.

    One guarded operation appends the interrupted partial message and records
    the turn as failed, so a committed interruption is observed exactly once
    and a competing terminal transition can never split the two writes.
    """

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
        """Append ``message`` and fail the turn in one guarded commit.

        Returns True when this call committed both writes. Returns False when
        the turn is unknown, belongs to another session, or is already
        terminal — no write is applied in that case. A message position that
        is not ``expected_count`` raises the documented conflict error, and a
        storage failure rolls both writes back.
        """
        ...


@runtime_checkable
class UserInputStore(Protocol):
    """Persists durable user-input continuations keyed by their turn.

    Store-agnostic like ``SessionStore``: ids are opaque strings and nothing
    SQLite-specific leaks through this protocol. The guarded transitions
    publish a pending request after its assistant call is committed, commit an
    accepted answer as its linked tool result, claim a ready continuation
    exactly once, and cancel a wait while finalizing its turn. Competing
    transitions are ordered by their storage commits.
    """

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
        """Publish the pending request and its continuation, returning the
        stored checkpoint.

        The waiting state is exposed only after the corresponding assistant
        call is verified as committed at the guarded history position. Raises
        ValueError when the turn is unknown or not running, a request is already
        published for the turn, or the call is not committed there.
        """
        ...

    async def get_user_input(self, turn_id: str) -> UserInputCheckpoint | None:
        """Fetch the turn's live continuation (pending or ready), if any."""
        ...

    async def list_user_input(self) -> Sequence[UserInputCheckpoint]:
        """Return every live continuation in creation order, for discovery and
        recovery independent of live tasks and event retention."""
        ...

    async def commit_user_input_answer(
        self,
        turn_id: str,
        *,
        request_id: str,
        answer: UserInputAnswer,
        actor: Author,
        producer: Author,
    ) -> ToolMessage | None:
        """Atomically append the accepted answer as the tool result linked to
        the original call and mark the continuation ready with the ``answered``
        outcome.

        Guards the request, actor and expected history position, so a stale,
        foreign or duplicate submission returns None and cannot append another
        result. The returned message is the committed result.
        """
        ...

    async def dismiss_user_input(
        self,
        turn_id: str,
        *,
        request_id: str,
        actor: Author,
        producer: Author,
    ) -> ToolMessage | None:
        """Atomically append the machine-readable declined result for the
        original call and mark the continuation ready with the ``dismissed``
        outcome.

        Uses the same guards as :meth:`commit_user_input_answer`; a stale,
        foreign or duplicate attempt returns None and cannot append another
        result. The returned message is the committed declined result.
        """
        ...

    async def claim_user_input(self, turn_id: str) -> UserInputCheckpoint | None:
        """Consume the ready continuation exactly once.

        Returns the consumed checkpoint for handoff to execution, or None when
        the continuation is pending or was already claimed.
        """
        ...

    async def cancel_user_input(
        self,
        turn_id: str,
        *,
        finished_at: str,
        reason: str | None = None,
        detail: str | None = None,
        closing: Sequence[ToolMessage] = (),
    ) -> bool:
        """Cancel the wait in one guarded transaction.

        Finalizes the turn as cancelled, invalidates its continuation and
        appends ``closing`` results for unresolved calls in the suspended
        batch, preserving the recorded call and any accepted answer. Returns
        False when no live continuation exists; an answer can never commit
        after cancellation or revive a terminal turn.
        """
        ...

    async def get_user_input_resolution(
        self, session_id: str, request_id: str
    ) -> UserInputResolutionRecord | None:
        """Return the compact resolution record for a request answered,
        dismissed or cancelled in this session, or None when unknown.

        The record survives checkpoint consumption and process restarts, so a
        retry stays distinguishable from a miss while the session exists.
        """
        ...

    async def record_user_input_event_mark(
        self, turn_id: str, session_id: str, last_event_id: int
    ) -> None:
        """Persist the event-sequence high-water mark for the turn.

        Recorded at the recoverable checkpoint and resolution boundaries
        before those events become available, so a restored stream can tell
        expired replay from fresh delivery.
        """
        ...

    async def get_user_input_event_mark(self, turn_id: str) -> int | None:
        """Return the persisted event-sequence high-water mark for the turn,
        or None when the turn has not crossed a recoverable boundary."""
        ...
