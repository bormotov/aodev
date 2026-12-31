"""Core domain objects.

Every object is immutable and uses opaque string identifiers. No node, host or
placement concept appears here. Mapping fields (tool arguments and parameter
schemas) are treated as read-only by convention: ``frozen=True`` is shallow and
does not deep-freeze their contents.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import InitVar, dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal

from aodev_core.agent_roles import AccessScope, AgentRole, AgentRoleSettings, AgentSettingValues
from aodev_core.delegation import AssignmentDisposition, DelegatedAssignment, DelegationSettings
from aodev_core.errors import ParticipantReferenceError, ProjectWorkspaceMismatch
from aodev_core.scenario_runs import ScenarioProgress
from aodev_core.session_panel import SessionPanel
from aodev_core.skill_refs import SkillAttachment, legacy_attachments

if TYPE_CHECKING:
    from aodev_core.protocols import ToolExecutor

Role = Literal["system", "user", "assistant", "tool"]


class ToolMode(StrEnum):
    """How an inference backend handles advertised tools."""

    none = "none"
    client = "client"
    native = "native"


@dataclass(frozen=True, slots=True)
class Capabilities:
    """Static capability metadata declared by an inference backend."""

    tool_mode: ToolMode | None = None
    stateful: bool | None = None
    reports_usage: bool | None = None


ROLES: tuple[Role, ...] = ("system", "user", "assistant", "tool")


@dataclass(frozen=True, slots=True)
class Author:
    """Identity of the producer of a transcript message.

    ``kind`` identifies the producer category (human, agent, tool, unknown) and
    ``id`` is an opaque producer identifier. Tool ids distinguish sources.
    """

    kind: str
    id: str

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError("author kind is required")
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("author id is required")


SessionParticipantKind = Literal["user", "agent"]


@dataclass(frozen=True, slots=True)
class SessionAgentMemberConfig:
    """Creation-time settings for one ordered agent membership."""

    agent_id: str
    display_name: str
    role_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.agent_id, str) or not self.agent_id:
            raise ValueError("agent membership requires an agent ID")
        if not isinstance(self.display_name, str):
            raise ValueError("agent membership display name must be text")
        name = self.display_name.strip()
        if not name or len(name) > 64:
            raise ValueError("agent membership display name must contain 1 to 64 characters")
        object.__setattr__(self, "display_name", name)
        if not isinstance(self.role_ids, tuple) or any(
            not isinstance(role_id, str) or not role_id for role_id in self.role_ids
        ):
            raise ValueError("agent membership role IDs must be nonempty strings")
        if len(set(self.role_ids)) != len(self.role_ids):
            raise ValueError("agent membership role IDs must be distinct")


@dataclass(frozen=True, slots=True)
class SessionParticipant:
    """One fixed membership of a chat.

    Membership ids are opaque, unique within the session and confer no
    authority. Exactly one user and one to four agent memberships belong to
    each session. Each agent membership references a stored agent and owns an
    independent chat-specific role selection.
    """

    id: str
    kind: SessionParticipantKind
    agent_id: str | None = None
    role_ids: tuple[str, ...] = ()
    display_name: str | None = None
    role_labels: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("session participant id is required")
        if self.kind not in ("user", "agent"):
            raise ValueError("session participant kind must be user or agent")
        if not isinstance(self.role_ids, tuple) or any(
            not isinstance(role_id, str) or not role_id for role_id in self.role_ids
        ):
            raise ValueError("session participant role IDs must be nonempty strings")
        if len(set(self.role_ids)) != len(self.role_ids):
            raise ValueError("session participant role IDs must be distinct")
        if not isinstance(self.role_labels, tuple) or any(
            not isinstance(label, str) or not label for label in self.role_labels
        ):
            raise ValueError("session participant role labels must be nonempty strings")
        if self.kind == "agent":
            if not isinstance(self.agent_id, str) or not self.agent_id:
                raise ValueError("the agent participant references an agent")
            if self.display_name is not None:
                if not isinstance(self.display_name, str):
                    raise ValueError("agent participant display name must be a string")
                normalized = self.display_name.strip()
                if not normalized or len(normalized) > 64:
                    raise ValueError(
                        "agent participant display name must contain 1 to 64 characters"
                    )
                object.__setattr__(self, "display_name", normalized)
        elif self.agent_id is not None or self.role_ids:
            raise ValueError("the user participant has no agent or role references")
        elif self.display_name is not None:
            raise ValueError("the user participant has no display name")


@dataclass(frozen=True, slots=True)
class ToolApproval:
    """Reusable approval owned by one membership in one session."""

    id: str
    session_id: str
    participant_id: str
    tool_id: str
    tool_name: str
    created_at: str

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value
            for value in (
                self.id,
                self.session_id,
                self.participant_id,
                self.tool_id,
                self.tool_name,
            )
        ):
            raise ValueError("tool approval identifiers and name are required")


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A request from the model to invoke a tool."""

    id: str
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    label: str | None = None
    participant_id: str | None = None
    approval_id: str | None = None

    def __post_init__(self) -> None:
        _validate_participant_id(self.participant_id)
        _validate_participant_id(self.approval_id)


@dataclass(frozen=True, slots=True)
class TextPart:
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("text must be a string")


@dataclass(frozen=True, slots=True)
class ReasoningPart:
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("reasoning must be a string")


@dataclass(frozen=True, slots=True)
class UnknownPart:
    type: str
    data: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not self.type or self.type in {"text", "reasoning"}:
            raise ValueError("unknown part must have an unrecognized type")
        if self.data.get("type") != self.type:
            raise ValueError("unknown part data must carry the same type")


ContentPart = TextPart | ReasoningPart | UnknownPart


def _validate_parts(content: tuple[ContentPart, ...], *, reasoning: bool, unknown: bool) -> None:
    if not isinstance(content, tuple):
        raise ValueError("content must be a tuple of parts")
    for part in content:
        if isinstance(part, TextPart):
            continue
        if isinstance(part, ReasoningPart) and reasoning:
            continue
        if isinstance(part, UnknownPart) and unknown:
            continue
        raise ValueError("content part is not valid for this message")


def _validate_author(author: Author | None) -> None:
    if author is not None and not isinstance(author, Author):
        raise ValueError("author must be an Author")


def _validate_participant_id(participant_id: str | None) -> None:
    if participant_id is not None and (not isinstance(participant_id, str) or not participant_id):
        raise ValueError("participant id must be nonempty text")


def _validate_turn_id(turn_id: str | None) -> None:
    if turn_id is not None and (not isinstance(turn_id, str) or not turn_id):
        raise ValueError("turn id must be nonempty text")


class _MessageText:
    __slots__ = ()
    content: tuple[ContentPart, ...]

    @property
    def text(self) -> str:
        return "".join(part.text for part in self.content if isinstance(part, TextPart))


@dataclass(frozen=True, slots=True)
class Interruption:
    """Structured record of a harness-detected interruption.

    ``kind`` names why generation stopped, ``part`` the content part the
    detection triggered on, and ``sample`` a short verbatim excerpt of one
    repeating copy. ``turn_id`` is filled in by runtimes that own the turn.
    """

    kind: str
    part: str
    sample: str
    turn_id: str | None = None

    def __post_init__(self) -> None:
        if not self.kind:
            raise ValueError("interruption kind is required")
        if self.part not in ("text", "reasoning"):
            raise ValueError("interruption part must be text or reasoning")
        if not self.sample:
            raise ValueError("interruption sample is required")


@dataclass(frozen=True, slots=True)
class GenerationInfo:
    backend_id: str
    model: str | None = None
    finish_reason: str | None = None
    usage: Usage | None = None
    duration_ms: int | None = None
    interruption: Interruption | None = None

    def __post_init__(self) -> None:
        if not self.backend_id:
            raise ValueError("backend_id is required")
        if self.duration_ms is not None and self.duration_ms < 0:
            raise ValueError("duration_ms must be nonnegative")


type CommandSource = Literal["system", "project", "workspace", "global", "built-in"]


@dataclass(frozen=True, slots=True)
class CommandArgumentRange:
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class CommandDisplay:
    command_line: str
    argument_ranges: tuple[CommandArgumentRange, ...]
    default_positions: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CommandProvenance:
    invocation_id: str
    name: str
    source: CommandSource
    display: CommandDisplay | None = None


@dataclass(frozen=True, slots=True)
class UserMessage(_MessageText):
    id: str
    content: tuple[ContentPart, ...]
    created_at: str | None = None
    author: Author | None = None
    participant_id: str | None = None
    allow_unknown: InitVar[bool] = False
    command: CommandProvenance | None = None
    delegation: DelegatedAssignment | None = None
    turn_id: str | None = None
    addressed_participant_ids: tuple[str, ...] | None = None
    mentions_applied: bool | None = None
    role: Literal["user"] = field(default="user", init=False)

    def __post_init__(self, allow_unknown: bool) -> None:
        if not self.id:
            raise ValueError("message id is required")
        _validate_parts(self.content, reasoning=False, unknown=allow_unknown)
        _validate_author(self.author)
        _validate_participant_id(self.participant_id)
        _validate_turn_id(self.turn_id)
        if self.addressed_participant_ids is not None and (
            not isinstance(self.addressed_participant_ids, tuple)
            or any(not isinstance(item, str) or not item for item in self.addressed_participant_ids)
            or len(set(self.addressed_participant_ids)) != len(self.addressed_participant_ids)
        ):
            raise ValueError("addressed participant IDs must be distinct nonempty strings")


@dataclass(frozen=True, slots=True)
class AssistantMessage(_MessageText):
    id: str
    content: tuple[ContentPart, ...]
    tool_calls: tuple[ToolCall, ...] = ()
    generation: GenerationInfo | None = None
    created_at: str | None = None
    author: Author | None = None
    participant_id: str | None = None
    allow_unknown: InitVar[bool] = False
    turn_id: str | None = None
    needs_user_attention: bool | None = None
    role: Literal["assistant"] = field(default="assistant", init=False)

    def __post_init__(self, allow_unknown: bool) -> None:
        if not self.id:
            raise ValueError("message id is required")
        _validate_parts(self.content, reasoning=True, unknown=allow_unknown)
        _validate_author(self.author)
        _validate_participant_id(self.participant_id)
        _validate_turn_id(self.turn_id)
        if not isinstance(self.tool_calls, tuple) or not all(
            isinstance(c, ToolCall) for c in self.tool_calls
        ):
            raise ValueError("tool_calls must be a tuple of tool calls")


@dataclass(frozen=True, slots=True)
class ToolMessage(_MessageText):
    id: str
    tool_call_id: str
    content: tuple[ContentPart, ...]
    created_at: str | None = None
    author: Author | None = None
    participant_id: str | None = None
    allow_unknown: InitVar[bool] = False
    turn_id: str | None = None
    loaded_skill_id: str | None = field(default=None, repr=False)
    # Inherited public attribution can map a same-agent peer to the branch owner.
    skill_load_owner_verified: bool = field(default=True, repr=False)
    role: Literal["tool"] = field(default="tool", init=False)

    def __post_init__(self, allow_unknown: bool) -> None:
        if not self.id:
            raise ValueError("message id is required")
        if not self.tool_call_id:
            raise ValueError("tool_call_id is required")
        _validate_parts(self.content, reasoning=False, unknown=allow_unknown)
        _validate_author(self.author)
        _validate_participant_id(self.participant_id)
        _validate_turn_id(self.turn_id)


@dataclass(frozen=True, slots=True)
class SystemMessage(_MessageText):
    id: str
    content: tuple[ContentPart, ...]
    created_at: str | None = None
    role: Literal["system"] = field(default="system", init=False)

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("message id is required")
        _validate_parts(self.content, reasoning=False, unknown=False)


Message = UserMessage | AssistantMessage | ToolMessage | SystemMessage


@dataclass(frozen=True, slots=True)
class DeferredSystemInput:
    """Durable system-originated input waiting for an idle session."""

    delivery_id: str
    session_id: str
    content: str
    author: Author
    received_at: str

    def __post_init__(self) -> None:
        if not self.delivery_id or not self.session_id or not self.content:
            raise ValueError("deferred system input requires identity, session and content")
        _validate_author(self.author)


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """The description of a tool advertised to an inference backend."""

    name: str
    description: str = ""
    parameters: Mapping[str, Any] = field(default_factory=dict)
    reusable_approval_eligible: bool = True
    requires_approval: bool = False


@dataclass(frozen=True, slots=True)
class ToolResult:
    """The outcome of a tool invocation, linked to the originating call.

    ``author`` names the producer of ``content``: the registry entry that was
    actually invoked, or the runtime that synthesized an error. It travels with
    the outcome so both execution modes attribute a result the same way.
    """

    tool_call_id: str
    content: str
    author: Author | None = None
    assignment_disposition: AssignmentDisposition | None = None
    loaded_skill_id: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Usage:
    """Token counts reported by an inference backend."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    def __post_init__(self) -> None:
        if any(
            value is not None and value < 0
            for value in (self.prompt_tokens, self.completion_tokens)
        ):
            raise ValueError("token counts must be nonnegative")


@dataclass(frozen=True, slots=True)
class Completion:
    """A backend response: either text, tool calls, or both."""

    content: tuple[TextPart | ReasoningPart, ...] = ()
    tool_calls: tuple[ToolCall, ...] = ()
    finish_reason: str = "stop"
    usage: Usage | None = None
    model: str | None = None

    @property
    def text(self) -> str:
        return "".join(part.text for part in self.content if isinstance(part, TextPart))


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    """A prompt sent to an inference backend.

    ``tool_executor`` is the loop-owned executor handed to native-mode
    backends; it is ``None`` for client and none tool modes.
    ``model`` is the effective turn binding, or ``None`` to use the backend default.
    """

    messages: tuple[Message, ...] = ()
    tools: tuple[ToolSpec, ...] = ()
    temperature: float | None = None
    max_tokens: int | None = None
    conversation_id: str | None = None
    tool_executor: ToolExecutor | None = None
    model: str | None = None
    participant_id: str | None = None


@dataclass(frozen=True, slots=True)
class TextDelta:
    """A fragment of assistant text produced by a backend.

    ``incremental`` marks output the backend produced while generation was
    still in progress. Completed-response output that is merely wrapped in
    deltas leaves it unset so consumers can tell streamed fragments apart
    from a batched reply.
    """

    text: str
    incremental: bool = False


@dataclass(frozen=True, slots=True)
class ReasoningDelta:
    """A fragment of model reasoning, not replayed in prompts.

    See :class:`TextDelta` for the meaning of ``incremental``.
    """

    text: str
    incremental: bool = False


@dataclass(frozen=True, slots=True)
class ToolCallChunk:
    """A complete tool call produced by a backend."""

    call: ToolCall


@dataclass(frozen=True, slots=True)
class Done:
    """The final chunk of a completion stream."""

    finish_reason: str = "stop"
    usage: Usage | None = None
    model: str | None = None
    duration_ms: int | None = None


CompletionChunk = TextDelta | ReasoningDelta | ToolCallChunk | Done


@dataclass(frozen=True, slots=True)
class BackendStatus:
    """The result of a backend readiness check."""

    ok: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class BackendConfig:
    """A named inference backend resource."""

    id: str
    kind: str
    params: Mapping[str, Any] = field(default_factory=dict)
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class SkillFile:
    """Imported UTF-8 reference material stored with a Skill."""

    path: str
    content: str


@dataclass(frozen=True, slots=True)
class SkillProvenance:
    """Immutable source revision for the latest confirmed Skill import."""

    source_url: str
    commit: str


@dataclass(frozen=True, slots=True)
class Skill:
    """Reusable Markdown instructions with a stable, opaque identity."""

    id: str
    name: str
    description: str
    body: str
    project_label: str | None = None
    files: tuple[SkillFile, ...] = ()
    provenance: SkillProvenance | None = None

    def __post_init__(self) -> None:
        for field_name in ("id", "name"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"skill {field_name} is required")
        if not isinstance(self.description, str):
            raise ValueError("skill description must be text")
        if not isinstance(self.body, str):
            raise ValueError("skill body must be text")
        if self.project_label is not None and not isinstance(self.project_label, str):
            raise ValueError("skill project label must be text")
        if any(not isinstance(item, SkillFile) for item in self.files):
            raise ValueError("skill files must contain SkillFile values")


@dataclass(frozen=True, slots=True)
class SkillMetadata:
    """Managed catalog fields without instruction bodies or attached files."""

    id: str
    name: str
    description: str


@dataclass(frozen=True, slots=True)
class SkillContext:
    """Explicit session context used when resolving workspace and project Skills."""

    workspace_id: str | None = None
    workspace_root: str | None = None
    project_id: str | None = None
    project_root: str | None = None
    project_alias_id: str | None = None

    def __post_init__(self) -> None:
        if (self.workspace_id is None) != (self.workspace_root is None):
            raise ValueError("workspace identity and root must be supplied together")
        if self.project_root is not None and self.project_id is None:
            raise ValueError("a project root requires a project identity")
        if self.project_id is not None and self.workspace_id is None:
            raise ValueError("a project context requires a workspace identity")
        if self.project_alias_id is not None and self.project_id is None:
            raise ValueError("a project alias requires a project identity")


@dataclass(frozen=True, slots=True)
class EffectiveSkill:
    """A captured Skill definition and the layer that supplied it."""

    skill: Skill
    origin: str

    def __post_init__(self) -> None:
        if self.origin not in {"global", "workspace", "project", "built-in"}:
            raise ValueError("invalid Skill origin")


def _validate_integration_ids(ids: tuple[str, ...]) -> None:
    if not isinstance(ids, tuple) or not all(
        isinstance(item, str) and item.strip() for item in ids
    ):
        raise ValueError("integration IDs must be a tuple of nonempty strings")
    if len(set(ids)) != len(ids):
        raise ValueError("integration IDs must be unique")


class MemoryPermission(StrEnum):
    read = "memory_read"
    add = "memory_add"
    update = "memory_update"
    delete = "memory_delete"


class MemoryToolName(StrEnum):
    list = "memory_list"
    search = "memory_search"
    read = "memory_read"
    add = "memory_add"
    update = "memory_update"
    delete = "memory_delete"


def _validate_memory_tools(tools: tuple[str, ...]) -> None:
    if not isinstance(tools, tuple) or not all(
        isinstance(name, str) and name in MemoryPermission for name in tools
    ):
        raise ValueError("memory tools must be a tuple of known names")
    if len(set(tools)) != len(tools):
        raise ValueError("memory tool names must be unique")


def _validate_system_information_enabled(value: bool) -> None:
    if type(value) is not bool:
        raise ValueError("system_information_enabled must be a boolean")


def _validate_change_plan_policy(enabled: bool, ceiling: tuple[str, ...] | None) -> None:
    if type(enabled) is not bool:
        raise ValueError("change_plans_enabled must be a boolean")
    if ceiling is not None and (
        not isinstance(ceiling, tuple)
        or any(not isinstance(capability, str) or not capability.strip() for capability in ceiling)
        or len(ceiling) != len(set(ceiling))
    ):
        raise ValueError("capability_ceiling must contain unique capability names")


@dataclass(frozen=True, slots=True)
class AgentConfig:
    """Resolved agent settings, with optional turn-local overrides."""

    id: str
    name: str
    system_prompt: str = ""
    max_steps: int = 100
    backend_id: str = "stub"
    model: str | None = None
    skills: tuple[Skill, ...] = ()
    workspace_id: str | None = None
    skill_names: tuple[str, ...] = ()
    skill_origins: tuple[str, ...] = ()
    skill_attachments: tuple[SkillAttachment, ...] = ()
    integration_ids: tuple[str, ...] = ()
    memory_tools: tuple[str, ...] = ()
    memory_save_on_events: bool | None = None
    system_information_enabled: bool = False
    change_plans_enabled: bool = False
    capability_ceiling: tuple[str, ...] | None = None
    delegation: DelegationSettings = DelegationSettings()
    role_settings: AgentRoleSettings | None = None
    role: AgentRole | None = None
    access_scope: AccessScope | None = None
    disabled_tools: frozenset[str] = frozenset()
    captured_role_values: AgentSettingValues | None = None
    session_skill_grants: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_integration_ids(self.integration_ids)
        _validate_memory_tools(self.memory_tools)
        _validate_system_information_enabled(self.system_information_enabled)
        _validate_change_plan_policy(self.change_plans_enabled, self.capability_ceiling)
        if not isinstance(self.session_skill_grants, tuple) or any(
            not isinstance(reference, str) or not reference
            for reference in self.session_skill_grants
        ):
            raise ValueError("session Skill grants must be a tuple of nonempty references")
        if self.memory_save_on_events is not None and type(self.memory_save_on_events) is not bool:
            raise ValueError("memory_save_on_events must be a boolean or null")
        if not isinstance(self.skills, tuple) or not all(
            isinstance(skill, Skill) for skill in self.skills
        ):
            raise ValueError("captured skills must be a tuple of Skill records")
        if len({skill.id for skill in self.skills}) != len(self.skills):
            raise ValueError("captured skill IDs must be unique")
        if self.skill_origins and len(self.skill_origins) != len(self.skills):
            raise ValueError("Skill origins must align with captured Skills")

    def for_turn(
        self,
        *,
        backend_id: str | None = None,
        max_steps: int | None = None,
        backend_model: str | None = None,
    ) -> AgentConfig:
        selected_backend = self.backend_id if backend_id is None else backend_id
        return replace(
            self,
            backend_id=selected_backend,
            model=self.model if selected_backend == self.backend_id else backend_model,
            max_steps=self.max_steps if max_steps is None else max_steps,
        )


@dataclass(frozen=True, slots=True)
class Agent:
    """A durable agent identity and its current configuration."""

    id: str
    name: str
    system_prompt: str = ""
    max_steps: int = 100
    backend_id: str = "stub"
    model: str | None = None
    project_label: str | None = None
    archived: bool = False
    skill_ids: tuple[str, ...] = ()
    workspace_id: str | None = None
    skill_names: tuple[str, ...] = ()
    skill_attachments: tuple[SkillAttachment, ...] = ()
    integration_ids: tuple[str, ...] = ()
    memory_tools: tuple[str, ...] = ()
    memory_save_on_events: bool | None = None
    system_information_enabled: bool = False
    change_plans_enabled: bool = False
    capability_ceiling: tuple[str, ...] | None = None
    delegation: DelegationSettings = DelegationSettings()
    role_settings: AgentRoleSettings | None = None
    role: AgentRole | None = None

    def is_eligible_in_workspace(self, workspace_id: str | None) -> bool:
        return self.workspace_id is None or self.workspace_id == workspace_id

    def __post_init__(self) -> None:
        _validate_integration_ids(self.integration_ids)
        _validate_memory_tools(self.memory_tools)
        _validate_system_information_enabled(self.system_information_enabled)
        _validate_change_plan_policy(self.change_plans_enabled, self.capability_ceiling)
        if self.memory_save_on_events is not None and type(self.memory_save_on_events) is not bool:
            raise ValueError("memory_save_on_events must be a boolean or null")
        if not self.id:
            raise ValueError("agent ID cannot be empty")
        if not isinstance(self.skill_ids, tuple) or not all(
            isinstance(skill_id, str) and skill_id.strip() for skill_id in self.skill_ids
        ):
            raise ValueError("attached skill IDs must be a tuple of nonempty strings")
        if len(set(self.skill_ids)) != len(self.skill_ids):
            raise ValueError("attached skill IDs must be unique")
        if not isinstance(self.skill_names, tuple) or not all(
            isinstance(name, str) and name.strip() for name in self.skill_names
        ):
            raise ValueError("attached skill names must be a tuple of nonempty strings")
        if len({name.strip() for name in self.skill_names}) != len(self.skill_names):
            raise ValueError("attached skill names must be unique after trimming")
        if self.skill_attachments:
            if len(self.skill_attachments) != len(set(self.skill_attachments)):
                raise ValueError("attached Skill references must be unique")
            if self.skill_ids != tuple(
                dict.fromkeys(
                    item.managed_id
                    for item in self.skill_attachments
                    if item.managed_id is not None
                )
            ):
                raise ValueError("attached Skill IDs must match the managed reference projection")

    @property
    def ordered_skill_attachments(self) -> tuple[SkillAttachment, ...]:
        return self.skill_attachments or legacy_attachments(self.skill_names, self.skill_ids)

    def with_skill_attachments(self, attachments: tuple[SkillAttachment, ...]) -> Agent:
        ids = tuple(
            dict.fromkeys(item.managed_id for item in attachments if item.managed_id is not None)
        )
        names = tuple(
            item.ref.name for item in attachments if item.ref is not None and item.ref.legacy
        )
        return replace(
            self,
            skill_ids=ids,
            skill_names=names,
            skill_attachments=() if attachments == legacy_attachments(names, ids) else attachments,
        )

    @classmethod
    def from_snapshot(cls, snapshot: AgentConfig) -> Agent:
        """Seed durable settings from an inline or historical configuration.

        Captured skills belong to the session. Live links are set separately.
        """
        return cls(
            id=snapshot.id,
            name=snapshot.name,
            system_prompt=snapshot.system_prompt,
            max_steps=snapshot.max_steps,
            backend_id=snapshot.backend_id,
            model=snapshot.model,
            workspace_id=snapshot.workspace_id,
            skill_names=snapshot.skill_names,
            skill_ids=tuple(
                dict.fromkeys(
                    item.managed_id
                    for item in snapshot.skill_attachments
                    if item.managed_id is not None
                )
            ),
            skill_attachments=snapshot.skill_attachments,
            integration_ids=snapshot.integration_ids,
            memory_tools=snapshot.memory_tools,
            memory_save_on_events=snapshot.memory_save_on_events,
            system_information_enabled=snapshot.system_information_enabled,
            change_plans_enabled=snapshot.change_plans_enabled,
            capability_ceiling=snapshot.capability_ceiling,
            delegation=snapshot.delegation,
            role_settings=snapshot.role_settings,
            role=snapshot.role,
        )

    def snapshot(
        self, *, default_model: str | None = None, skills: tuple[Skill, ...] = ()
    ) -> AgentConfig:
        """Capture this record with its backend's configured model, if needed."""
        if tuple(skill.id for skill in skills) != self.skill_ids:
            raise ValueError("captured skills must match the agent attachments in order")
        return AgentConfig(
            id=self.id,
            name=self.name,
            system_prompt=self.system_prompt,
            max_steps=self.max_steps,
            backend_id=self.backend_id,
            model=self.model if self.model is not None else default_model,
            skills=skills,
            workspace_id=self.workspace_id,
            skill_names=self.skill_names,
            skill_attachments=self.skill_attachments,
            integration_ids=self.integration_ids,
            memory_tools=self.memory_tools,
            memory_save_on_events=self.memory_save_on_events,
            system_information_enabled=self.system_information_enabled,
            change_plans_enabled=self.change_plans_enabled,
            capability_ceiling=self.capability_ceiling,
            delegation=self.delegation,
            role_settings=self.role_settings,
            role=self.role,
        )


@dataclass(frozen=True, slots=True)
class Project:
    """A named session grouping owned by a workspace."""

    id: str
    workspace_id: str
    name: str
    directory: str | None = None
    legacy_scope_id: str | None = None
    board_enabled: bool = False
    openspec_enabled: bool = False

    def __post_init__(self) -> None:
        for field_name in ("id", "workspace_id", "name"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"project {field_name} is required")
        if self.directory is not None and (
            not isinstance(self.directory, str) or not self.directory.strip()
        ):
            raise ValueError("project directory must be nonblank text")
        if self.legacy_scope_id is not None and not self.legacy_scope_id.strip():
            raise ValueError("legacy project scope must be nonblank text")
        if not isinstance(self.board_enabled, bool):
            raise ValueError("project board switch must be boolean")
        if not isinstance(self.openspec_enabled, bool):
            raise ValueError("project OpenSpec switch must be boolean")

    def require_workspace(self, workspace_id: str | None) -> None:
        if self.workspace_id != workspace_id:
            raise ProjectWorkspaceMismatch("project does not belong to the session workspace")


@dataclass(frozen=True, slots=True)
class SessionCompaction:
    """A committed compact summary and the last message it replaces.

    ``boundary_message_id`` identifies the final stored message covered by the
    summary. Later messages, including the retained suffix, stay in the prompt.
    """

    summary: str
    boundary_message_id: str
    created_at: str

    def __post_init__(self) -> None:
        if not self.summary.strip():
            raise ValueError("compaction summary is required")
        if not self.boundary_message_id:
            raise ValueError("compaction boundary is required")
        if not self.created_at:
            raise ValueError("compaction timestamp is required")


@dataclass(frozen=True, slots=True)
class ParticipantState:
    """Stored context for one membership in a session."""

    compaction: SessionCompaction | None = None
    usage: Usage = Usage()
    context_size_bytes: int | None = None

    def __post_init__(self) -> None:
        size = self.context_size_bytes
        if size is not None and (type(size) is not int or size < 0):
            raise ValueError("context size must be a nonnegative byte count")

    def with_model_step(self, usage: Usage | None, context_size_bytes: int) -> ParticipantState:
        def add(known: int | None, count: int | None) -> int | None:
            return known if count is None else (known or 0) + count

        reported = usage or Usage()
        return replace(
            self,
            usage=Usage(
                add(self.usage.prompt_tokens, reported.prompt_tokens),
                add(self.usage.completion_tokens, reported.completion_tokens),
            ),
            context_size_bytes=context_size_bytes,
        )


@dataclass(frozen=True, slots=True)
class SessionLineage:
    """Immediate parent and inclusive inherited message position."""

    parent_session_id: str
    kind: str
    message_position: int


@dataclass(frozen=True, slots=True)
class Session:
    """A conversation context and its ordered history.

    ``agent_id`` is the durable reference. ``agent`` is a transient resolution
    of the current configuration and is never stored with the session.
    """

    id: str
    messages: tuple[Message, ...] = ()
    agent: AgentConfig | None = None
    title: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    agent_id: str | None = None
    project_id: str | None = None
    compaction: SessionCompaction | None = None
    panel: SessionPanel = SessionPanel()
    lineage: SessionLineage | None = None
    assignment: DelegatedAssignment | None = None
    role_ids: tuple[str, ...] = ()
    participants: tuple[SessionParticipant, ...] = ()
    selected_participant_ids: tuple[str, ...] = ()
    pending_turns: tuple[Turn, ...] = ()
    cancelled_turns: tuple[Turn, ...] = ()
    turn_inputs: tuple[tuple[str, str], ...] = ()
    scenario: ScenarioProgress | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.role_ids, tuple) or any(
            not isinstance(role_id, str) or not role_id for role_id in self.role_ids
        ):
            raise ValueError("session role IDs must be a tuple of nonempty strings")
        if len(set(self.role_ids)) != len(self.role_ids):
            raise ValueError("session role IDs must be distinct")
        if not isinstance(self.participants, tuple) or any(
            not isinstance(participant, SessionParticipant) for participant in self.participants
        ):
            raise ValueError("session participants must be SessionParticipant records")
        if not isinstance(self.selected_participant_ids, tuple) or any(
            not isinstance(participant_id, str) or not participant_id
            for participant_id in self.selected_participant_ids
        ):
            raise ValueError("selected participant IDs must be nonempty strings")
        if len(set(self.selected_participant_ids)) != len(self.selected_participant_ids):
            raise ValueError("selected participant IDs must be distinct")
        if not self.participants:
            return
        user_count = sum(participant.kind == "user" for participant in self.participants)
        agents = tuple(
            participant for participant in self.participants if participant.kind == "agent"
        )
        if user_count != 1 or not 1 <= len(agents) <= 4:
            raise ValueError("a session has exactly one user and one to four agent participants")
        if self.participants[0].kind != "user":
            raise ValueError("the user participant precedes ordered agent memberships")
        if len({participant.id for participant in self.participants}) != len(self.participants):
            raise ValueError("session participant IDs must be distinct")
        agent_ids = tuple(participant.id for participant in agents)
        if not self.selected_participant_ids:
            object.__setattr__(self, "selected_participant_ids", agent_ids)
        if self.selected_participant_ids and any(
            participant_id not in agent_ids for participant_id in self.selected_participant_ids
        ):
            raise ValueError("selected recipients must be agent memberships in the session")
        if self.selected_participant_ids and self.selected_participant_ids != tuple(
            participant_id
            for participant_id in agent_ids
            if participant_id in self.selected_participant_ids
        ):
            raise ValueError("selected recipients must follow membership order")
        if len(agents) > 1:
            names = [participant.display_name for participant in agents]
            if any(name is None for name in names):
                raise ValueError("group agent participants require display names")
            normalized_names = [name.casefold() for name in names if name is not None]
            if len(set(normalized_names)) != len(normalized_names):
                raise ValueError("group agent participant display names must be distinct")
        agent = agents[0]
        if self.agent_id is not None and agent.agent_id != self.agent_id:
            raise ValueError("the agent participant references the session agent")
        if self.role_ids and self.role_ids != agent.role_ids:
            raise ValueError("session role IDs belong to the agent participant")
        if self.role_ids != agent.role_ids:
            object.__setattr__(self, "role_ids", agent.role_ids)

    @property
    def user_participant(self) -> SessionParticipant | None:
        return next(
            (participant for participant in self.participants if participant.kind == "user"),
            None,
        )

    @property
    def agent_participant(self) -> SessionParticipant | None:
        return next(
            (participant for participant in self.participants if participant.kind == "agent"),
            None,
        )

    @property
    def agent_participants(self) -> tuple[SessionParticipant, ...]:
        """Agent memberships in their fixed execution order."""
        return tuple(
            participant for participant in self.participants if participant.kind == "agent"
        )

    @property
    def mentions_enabled(self) -> bool:
        """Whether this roster can use group mention syntax."""
        from aodev_core.mentions import mention_eligible

        return mention_eligible(self.participants)

    def require_participant(self, participant_id: str) -> SessionParticipant:
        for participant in self.participants:
            if participant.id == participant_id:
                return participant
        raise ParticipantReferenceError(participant_id, self.id)

    @property
    def selected_role_ids(self) -> tuple[str, ...]:
        """Role selection owned by the agent membership, falling back to legacy input."""
        agent = self.agent_participant
        return agent.role_ids if agent is not None else self.role_ids

    def role_ids_for_participant(self, participant_id: str) -> tuple[str, ...]:
        """Return only the role grants owned by one agent membership."""
        participant = self.require_participant(participant_id)
        if participant.kind != "agent":
            raise ValueError("session roles belong to an agent participant")
        return participant.role_ids


class MemoryMode(StrEnum):
    """Selects the set of memory entries eligible for recall."""

    relevant = "relevant"
    all = "all"


class MemoryScopeKind(StrEnum):
    system = "system"
    workspace = "workspace"
    project = "project"
    agent = "agent"
    user = "user"


class MemoryOrigin(StrEnum):
    """Where a memory record is served from."""

    stored = "stored"
    built_in = "built-in"


class MemoryAudience(StrEnum):
    """An audience assigned to built-in documentation chunks."""

    user = "user"
    developer = "developer"


class MemoryWriteMethod(StrEnum):
    """The trusted entry point that created a memory record."""

    tool = "tool"
    automatic = "automatic"
    compaction = "compaction"
    api = "api"


@dataclass(frozen=True, slots=True)
class MemoryScope:
    kind: MemoryScopeKind = MemoryScopeKind.system
    binding_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind == MemoryScopeKind.system:
            if self.binding_id is not None:
                raise ValueError("system memory has no binding ID")
        elif not self.binding_id:
            raise ValueError("scoped memory requires a binding ID")


@dataclass(frozen=True, slots=True)
class MemoryContext:
    workspace_id: str | None = None
    project_id: str | None = None
    agent_id: str | None = None
    user_id: str | None = None


@dataclass(frozen=True, slots=True)
class MemoryQuery:
    context: MemoryContext = MemoryContext()
    mode: MemoryMode = MemoryMode.relevant
    include_deleted: bool = False
    exact_scope: MemoryScope | None = None
    origin: MemoryOrigin = MemoryOrigin.stored
    audience: MemoryAudience | None = None

    def __post_init__(self) -> None:
        if self.audience is not None and self.origin is not MemoryOrigin.built_in:
            raise ValueError("an audience selects built-in documentation")
        if self.exact_scope is None:
            return
        if self.exact_scope.kind == MemoryScopeKind.system:
            raise ValueError("exact scope filtering requires a bound scope")
        if self.mode != MemoryMode.all or self.context != MemoryContext():
            raise ValueError("exact scope filtering requires all mode without context selectors")


DEFAULT_MEMORY_QUERY = MemoryQuery()


@dataclass(frozen=True, slots=True)
class MemorySource:
    agent_id: str | None = None
    session_id: str | None = None
    workspace_id: str | None = None
    project_id: str | None = None
    user_id: str | None = None
    turn_id: str | None = None
    backend_id: str | None = None
    model: str | None = None
    method: MemoryWriteMethod | None = None

    def __post_init__(self) -> None:
        if self.method is None:
            return
        if not isinstance(self.method, str):
            raise ValueError("memory method must be a known write method")
        try:
            object.__setattr__(self, "method", MemoryWriteMethod(self.method))
        except ValueError as exc:
            raise ValueError("memory method must be a known write method") from exc


@dataclass(frozen=True, slots=True)
class MemoryInput:
    text: str
    scope: MemoryScope = MemoryScope()
    source: MemorySource = MemorySource()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MemoryPatch:
    """Supplied fields replace the current values."""

    text: str | None = None
    scope: MemoryScope | None = None
    metadata: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class MemoryRecord:
    """A single piece of persistent knowledge."""

    id: str
    text: str
    created_at: str
    updated_at: str
    scope: MemoryScope = MemoryScope()
    source: MemorySource = MemorySource()
    metadata: Mapping[str, Any] = field(default_factory=dict)
    deleted_at: str | None = None
    origin: MemoryOrigin = MemoryOrigin.stored
    audiences: tuple[MemoryAudience, ...] = ()
    document: str | None = None
    heading: str | None = None

    def __post_init__(self) -> None:
        if self.origin is MemoryOrigin.stored:
            if self.audiences or self.document is not None or self.heading is not None:
                raise ValueError("stored memory has no documentation fields")
            return
        if not self.audiences:
            raise ValueError("built-in documentation requires an audience")
        if any(not isinstance(audience, MemoryAudience) for audience in self.audiences):
            raise ValueError("built-in documentation requires known audiences")
        if not self.document or not self.heading:
            raise ValueError("built-in documentation requires a document and heading")
        if self.scope != MemoryScope():
            raise ValueError("built-in documentation uses system scope")
        if self.source != MemorySource():
            raise ValueError("built-in documentation has no creation provenance")
        if self.deleted_at is not None:
            raise ValueError("built-in documentation is never deleted")


@dataclass(frozen=True, slots=True)
class DocumentationChunk:
    """One heading-scoped chunk compiled into the documentation artifact."""

    id: str
    document: str
    title: str
    heading: str
    order: int
    audiences: tuple[MemoryAudience, ...]
    text: str
    content_hash: str

    def __post_init__(self) -> None:
        if not self.id or not self.document or not self.heading:
            raise ValueError("documentation chunk requires an identity and source")
        if not self.audiences:
            raise ValueError("documentation chunk requires an audience")
        if self.order < 0:
            raise ValueError("documentation chunk order must be non-negative")

    def to_record(self, timestamp: str) -> MemoryRecord:
        return MemoryRecord(
            id=self.id,
            text=self.text,
            created_at=timestamp,
            updated_at=timestamp,
            origin=MemoryOrigin.built_in,
            audiences=self.audiences,
            document=self.document,
            heading=self.heading,
        )


@dataclass(frozen=True, slots=True)
class DocumentationManifest:
    """The loaded description of one documentation artifact."""

    format_version: int
    source_revision: str
    source_timestamp: str
    content_hash: str
    chunk_count: int
    chunk_counts: Mapping[str, int]
    document_count: int

    def __post_init__(self) -> None:
        if self.format_version < 1:
            raise ValueError("documentation manifest format version is invalid")
        if self.chunk_count < 0 or self.document_count < 0:
            raise ValueError("documentation manifest counts must be non-negative")
        if any(value < 0 for value in self.chunk_counts.values()):
            raise ValueError("documentation manifest audience counts must be non-negative")


@dataclass(frozen=True, slots=True)
class MemoryAddResult:
    record: MemoryRecord
    created: bool


@dataclass(frozen=True, slots=True)
class SessionSummary:
    """A lightweight summary of a stored session, for listing sessions."""

    id: str
    agent_id: str
    title: str
    created_at: str  # ISO 8601 UTC
    updated_at: str  # ISO 8601 UTC
    message_count: int
    role_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Page[T]:
    """A page of results from a keyset-paginated list.

    ``cursor`` is an opaque token for fetching the next page; ``None`` means there
    are no more results.
    """

    items: tuple[T, ...]
    cursor: str | None = None


@dataclass(frozen=True, slots=True)
class MemorySaveActivity:
    """Most recent ordinary messages from a claimed session range, in append order.

    ``positions`` aligns with ``messages`` and holds each message's zero-based
    transcript position so successful saves can record durable coverage.
    """

    messages: tuple[Message, ...]
    truncated: bool
    positions: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class SaveCoverage:
    """One durable record of successfully saved transcript activity."""

    session_id: str
    from_position: int
    through_position: int
    operation_id: str | None = None
    recorded_at: str = ""

    def __post_init__(self) -> None:
        if not self.session_id:
            raise ValueError("coverage session is required")
        if self.from_position < 0 or self.through_position < self.from_position:
            raise ValueError("coverage range is invalid")
        if self.operation_id is not None and not self.operation_id:
            raise ValueError("coverage operation must be nonblank")


@dataclass(frozen=True, slots=True)
class TurnExecution:
    """Internal snapshot of the acting membership and effective selection."""

    participant_id: str
    model: str | None = None
    role_ids: tuple[str, ...] = ()
    role_values: AgentSettingValues | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.participant_id, str) or not self.participant_id:
            raise ValueError("acting participant id is required")
        if self.model is not None and (not isinstance(self.model, str) or not self.model):
            raise ValueError("model must be nonempty text when known")
        if not isinstance(self.role_ids, tuple) or any(
            not isinstance(role_id, str) or not role_id for role_id in self.role_ids
        ):
            raise ValueError("turn role IDs must be a tuple of nonempty strings")
        if len(set(self.role_ids)) != len(self.role_ids):
            raise ValueError("turn role IDs must be distinct")
        if self.role_values is not None and not isinstance(self.role_values, AgentSettingValues):
            raise ValueError("turn role values must be AgentSettingValues")

    def validate_membership(self, session: Session) -> None:
        participant = session.require_participant(self.participant_id)
        if participant.kind != "agent":
            raise ValueError("a turn must be executed by an agent participant")

    def complete_from(self, captured: TurnExecution) -> TurnExecution:
        if self.participant_id != captured.participant_id:
            raise ValueError("turn execution cannot change its acting participant")
        return replace(
            self,
            model=self.model if self.model is not None else captured.model,
            role_ids=self.role_ids if self.role_values is not None else captured.role_ids,
            role_values=self.role_values if self.role_values is not None else captured.role_values,
        )


@dataclass(frozen=True, slots=True)
class Turn:
    """A durable turn record, decoupled from any client connection.

    ``status`` is one of ``running``, ``finished``, ``failed`` or ``cancelled``.
    Exactly one terminal status applies when not running. A failed turn carries
    ``reason``, ``error_kind``, ``detail`` and, when known, the producer ``source``.
    """

    id: str
    session_id: str
    status: str
    reason: str | None = None
    error_kind: str | None = None
    detail: str | None = None
    backend_id: str | None = None
    input_message_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    source: Author | None = None
    execution: TurnExecution | None = None
    participant_id: str | None = None
    max_steps_override: int | None = None


@dataclass(frozen=True, slots=True)
class BackendErrorHistoryEntry:
    """A failed backend turn and its placement in visible message history.

    Stored detail is internal and requires sanitization before public use.
    """

    turn_id: str
    finished_at: str | None
    after_message_id: str | None
    error_kind: str | None
    stored_detail: str | None
    source: Author | None
    participant_id: str | None = None
