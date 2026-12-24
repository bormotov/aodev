"""Errors shared by the agent loop and its adapters."""

from __future__ import annotations

from enum import StrEnum


class BackendErrorKind(StrEnum):
    """The machine-readable reason an inference backend call failed."""

    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    MODEL_REQUIRED = "model_required"
    MODEL_NOT_FOUND = "model_not_found"
    REJECTED = "rejected"
    SERVER_ERROR = "server_error"
    BAD_RESPONSE = "bad_response"
    LOAD_FAILED = "load_failed"
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
    RATE_LIMITED = "rate_limited"
    REFUSED = "refused"
    UNSUPPORTED_LANGUAGE = "unsupported_language"


class BackendError(RuntimeError):
    """A classified inference backend failure.

    ``str(error)`` is the human-readable detail; the kind is never parsed from
    that text.
    """

    def __init__(
        self,
        kind: BackendErrorKind,
        detail: str,
        status_code: int | None = None,
        *,
        diagnostic: str | None = None,
    ) -> None:
        self.kind = kind
        self.detail = detail
        self.status_code = status_code
        # Safe external metadata (status/code/type/message) retained for
        # server logs. It never becomes model or client-visible content.
        self.diagnostic = diagnostic
        super().__init__(detail)


class SessionNotFound(LookupError):
    """Raised when a session store does not know the requested session."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        super().__init__(f"session not found: {session_id}")


class MemoryNotFound(LookupError):
    """Raised when the requested memory entry is missing or ineligible."""

    def __init__(self, memory_id: str) -> None:
        self.memory_id = memory_id
        super().__init__(f"memory entry not found: {memory_id}")


class MemoryReadOnly(RuntimeError):
    """Raised when a mutation targets read-only built-in documentation."""

    def __init__(self, memory_id: str) -> None:
        self.memory_id = memory_id
        super().__init__(f"memory entry is read-only: {memory_id}")


class AgentNotFound(LookupError):
    """Raised when the requested agent does not exist."""

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id
        super().__init__(f"agent not found: {agent_id}")


class AgentConflict(RuntimeError):
    """Raised when an agent mutation conflicts with persisted state."""

    def __init__(self, agent_id: str, detail: str) -> None:
        self.agent_id = agent_id
        super().__init__(f"agent conflict for {agent_id!r}: {detail}")


class AgentNameConflict(AgentConflict):
    """Raised when another active agent already uses a requested name."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(agent_id, "name is already used by another active agent")


class AgentArchived(RuntimeError):
    """Raised when a new session or a managed update selects an archived agent."""

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id
        super().__init__(f"agent is archived: {agent_id}")


class RoleNotFound(LookupError):
    def __init__(self, role_id: str) -> None:
        super().__init__(f"Role {role_id!r} was not found.")


class RoleArchived(RuntimeError):
    def __init__(self, role_id: str) -> None:
        super().__init__(f"Role {role_id!r} is archived.")


class RoleInUse(RuntimeError):
    def __init__(self, role_id: str) -> None:
        super().__init__(f"Role {role_id!r} is still assigned to one or more agents.")


class RoleNameConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Another active role already uses this name.")


class ProjectNotFound(LookupError):
    """Raised when the requested project does not exist."""

    def __init__(self, project_id: str) -> None:
        self.project_id = project_id
        super().__init__(f"project not found: {project_id!r}")


class ProjectWorkspaceMismatch(ValueError):
    """Raised when a project cannot be used in the selected session workspace."""


class ProjectConflict(RuntimeError):
    """Raised when a project mutation conflicts with persisted state."""

    def __init__(self, project_id: str, detail: str = "identity already exists") -> None:
        self.project_id = project_id
        super().__init__(f"project conflict for {project_id!r}: {detail}")


class ProjectNameConflict(ProjectConflict):
    """Raised when a project name is already used in its workspace."""

    def __init__(self, project_id: str) -> None:
        super().__init__(project_id, "name is already used in this workspace")


class ProjectInUse(ProjectConflict):
    """Raised when a project still has sessions."""

    def __init__(self, project_id: str) -> None:
        super().__init__(project_id, "still has sessions")


class SkillNotFound(LookupError):
    """Raised when the requested skill does not exist."""

    def __init__(self, skill_id: str) -> None:
        self.skill_id = skill_id
        super().__init__(f"skill not found: {skill_id!r}")


class SkillConflict(RuntimeError):
    """Raised when a skill mutation conflicts with persisted state."""

    def __init__(self, skill_id: str, detail: str) -> None:
        self.skill_id = skill_id
        super().__init__(f"skill conflict for {skill_id!r}: {detail}")


class SkillNameConflict(SkillConflict):
    """Raised when a managed write would reuse another Skill's name."""

    def __init__(self, skill_id: str) -> None:
        super().__init__(skill_id, "name is already used by another skill")


class ToolExecutionError(RuntimeError):
    """A tool failure with a vetted explanation for the model and transcript.

    Build the explanation from controlled wording and safe facts. The optional
    detail keeps the existing exception text used by the reporting path.
    """

    def __init__(self, explanation: str, *, detail: str | None = None) -> None:
        self.explanation = explanation
        super().__init__(explanation if detail is None else detail)


class ToolApprovalDenied(ToolExecutionError):
    """The authenticated user declined a pending tool call."""


class ToolArgumentError(ToolExecutionError, ValueError):
    """A call did not conform to the tool's advertised arguments."""


class ToolNotFound(ToolExecutionError, LookupError):
    """Raised when a tool registry does not know the requested tool."""

    def __init__(self, name: str, *, explanation: str = "The requested tool is unknown.") -> None:
        self.name = name
        super().__init__(explanation, detail=f"tool not found: {name}")


class SessionConflict(RuntimeError):
    """Raised when an append's expected_count does not match the stored message count.

    This is optimistic concurrency control: two writers cannot silently interleave
    messages in one conversation.
    """

    def __init__(self, session_id: str, expected: int, actual: int) -> None:
        self.session_id = session_id
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"session conflict for {session_id!r}: expected {expected} messages, found {actual}"
        )


class SessionBranchError(RuntimeError):
    """An input branch or protected deletion could not be admitted."""

    def __init__(
        self, code: str, status: int, *, blocking_session_ids: tuple[str, ...] = ()
    ) -> None:
        self.code = code
        self.status = status
        self.blocking_session_ids = blocking_session_ids
        super().__init__(code)


class SessionBusy(RuntimeError):
    """A turn or compaction already reserves this session."""

    def __init__(self, session_id: str, active_turn_id: str | None = None) -> None:
        self.session_id = session_id
        self.active_turn_id = active_turn_id
        super().__init__("The session is busy.")


class AmbiguousSessionId(LookupError):
    """Raised when an id prefix matches more than one session."""

    def __init__(self, prefix: str, count: int) -> None:
        self.prefix = prefix
        self.count = count
        super().__init__(f"ambiguous session id prefix {prefix!r}: {count} sessions match")


class StorageError(RuntimeError):
    """Raised when the underlying storage cannot be opened or written.

    Covers a locked database, a corrupt file, or a schema newer than the code
    understands.
    """

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(f"storage error: {detail}")


class ParticipantReferenceError(ValueError):
    """Raised when a contribution names a participant outside its session.

    Membership references are session-scoped: a message or event may only name
    one of the fixed participants committed with its own session.
    """

    def __init__(self, participant_id: str, session_id: str) -> None:
        self.participant_id = participant_id
        self.session_id = session_id
        super().__init__(
            f"participant {participant_id!r} does not belong to session {session_id!r}"
        )


class ToolApprovalDecisionConflict(ValueError):
    """A closed approval request received a conflicting or late decision."""
