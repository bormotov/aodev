"""Domain <-> DTO mappers.

The domain layer (``aodev_core``) never depends on pydantic or HTTP concepts.
Mapping lives here, explicitly, so every shape difference between the domain
and the contract is visible in one place.

Generated DTO modules reuse class names (``Message``, ``Turn``, ``ToolCall``,
``Status``, ``Overrides``) so they are referenced through their modules.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aodev_core.authors import (
    TOOL_KIND,
    agent_author,
    local_human_author,
    tool_author_id,
    unknown_author,
)
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    BackendConfig,
    GenerationInfo,
    Interruption,
    Message,
    Project,
    ReasoningPart,
    Session,
    SessionSummary,
    TextPart,
    ToolCall,
    ToolMessage,
    Turn,
    UnknownPart,
    Usage,
    UserMessage,
)
from aodev_core.scenario_runs import ScenarioProgress
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_core.user_input import UserInputCheckpoint

from aodev_server.api.models import (
    agent as agent_models,
)
from aodev_server.api.models import (
    backend as backend_models,
)
from aodev_server.api.models import (
    event as event_models,
)
from aodev_server.api.models import (
    info as info_models,
)
from aodev_server.api.models import (
    message as message_models,
)
from aodev_server.api.models import (
    problem as problem_models,
)
from aodev_server.api.models import (
    project as project_models,
)
from aodev_server.api.models import (
    session as session_models,
)
from aodev_server.api.models import (
    turn as turn_models,
)
from aodev_server.board_artifacts import artifact_preview_payload
from aodev_server.board_relations_view import relation_preview_payload


def backend_config_to_dto(backend: BackendConfig) -> backend_models.Backend:
    return backend_models.Backend(
        id=backend.id,
        kind=backend.kind,
        model=backend.params.get("model"),
        node=backend.params.get("node"),
    )


def info_dto(
    *,
    version: str,
    server_version: str | None = None,
    implementation: str,
    capabilities: list[str],
    active_workspace_id: str | None = None,
) -> info_models.Info:
    return info_models.Info(
        version=version,
        server_version=server_version,
        implementation=implementation,
        capabilities=capabilities,
        active_workspace_id=active_workspace_id,
    )


def agent_config_to_dto(agent: AgentConfig) -> session_models.Agent:
    skills = []
    for skill in agent.skills:
        data = {key: value for key, value in asdict(skill).items() if key != "files"}
        if skill.provenance is None:
            data.pop("provenance", None)
        skills.append(data)
    return session_models.Agent(
        system_prompt=agent.system_prompt,
        backend_id=agent.backend_id,
        max_steps=agent.max_steps,
        model=agent.model,
        skills=skills,
    )


def agent_to_dto(agent: Agent) -> agent_models.Agent:
    return agent_models.Agent(
        id=agent.id,
        name=agent.name,
        backend_id=agent.backend_id,
        model=agent.model,
        system_prompt=agent.system_prompt,
        max_steps=agent.max_steps,
        archived=agent.archived,
        workspace_id=agent.workspace_id,
        skill_ids=list(agent.skill_ids),
        integration_ids=list(agent.integration_ids),
        memory_tools=list(agent.memory_tools),
        memory_save_on_events=agent.memory_save_on_events,
        system_information_enabled=agent.system_information_enabled,
        delegation=agent_models.DelegationSettings.model_validate(asdict(agent.delegation)),
    )


def project_to_dto(project: Project, workspace_root: Path) -> project_models.Project:
    directory = None
    if project.directory is not None:
        stored = Path(project.directory)
        if stored.is_relative_to(workspace_root) and ".." not in stored.parts:
            directory = stored.relative_to(workspace_root).as_posix()
    return project_models.Project(
        id=project.id,
        workspace_id=project.workspace_id,
        name=project.name,
        directory=directory,
        board_enabled=project.board_enabled,
        openspec_enabled=project.openspec_enabled,
    )


def message_author(message: Message, *, agent: AgentConfig | None = None) -> Author:
    """The author of a message, derived when its producer supplied none.

    Producers set authors at the boundary that knows them, so this only covers
    messages written before that landed. It reads only what every caller has —
    the role, the session agent and the originating call id — so the history
    and event representations of one message always agree.
    """
    if message.author is not None:
        return message.author
    if message.role == "user":
        return local_human_author()
    if isinstance(message, AssistantMessage):
        if agent is not None:
            return agent_author(agent.id)
        return unknown_author("assistant")
    if isinstance(message, ToolMessage):
        # Without the registry that resolved the call, key the id to the call
        # itself so the result stays distinct from the calling agent and the
        # streamed event reports the same identity as the stored message.
        return Author(kind=TOOL_KIND, id=tool_author_id("call", "", message.tool_call_id))
    return unknown_author(message.role)


def participants_from_session(session: Session) -> list[session_models.Participant]:
    """Participants derived from the stored agent and committed history.

    The configured agent comes first when present, then distinct authors in
    transcript order, keyed by ``(kind, id)``. Labels come from the agent
    snapshot; other participants carry none until a display name is known.
    """

    participants: list[session_models.Participant] = []
    seen: set[tuple[str, str]] = set()

    def add(author: Author, label: str | None = None) -> None:
        key = (author.kind, author.id)
        if key in seen:
            return
        seen.add(key)
        participants.append(session_models.Participant(kind=author.kind, id=author.id, label=label))

    if session.agent is not None:
        add(agent_author(session.agent.id), session.agent.name or None)
    for message in session.messages:
        add(message_author(message, agent=session.agent))
    return participants


def session_to_dto(
    session: Session,
    summary: SessionSummary,
    active_turn_id: str | None = None,
    *,
    waiting_for_user: bool | None = None,
    include_panel: bool = False,
    agent_role_ids: Sequence[str] | None = None,
    session_role_ids: Sequence[str] | None = None,
    unavailable_session_role_ids: Sequence[str] | None = None,
) -> session_models.Session:
    fields: dict[str, Any] = {
        "id": session.id,
        "project_id": session.project_id,
        "agent_id": session.agent_id,
        "agent": agent_config_to_dto(session.agent) if session.agent is not None else None,
        "title": session.title,
        "active_turn_id": active_turn_id,
        "created_at": _parse_aware(summary.created_at),
        "updated_at": _parse_aware(summary.updated_at),
        "message_count": summary.message_count,
        "mentions_enabled": session.mentions_enabled,
        "participants": participants_from_session(session),
        "session_participants": [
            session_models.SessionParticipant.model_validate(
                {
                    "kind": participant.kind,
                    "id": participant.id,
                    **(
                        {"agent_id": participant.agent_id}
                        if participant.agent_id is not None
                        else {}
                    ),
                    **(
                        {"display_name": participant.display_name}
                        if participant.display_name is not None
                        else {}
                    ),
                    **(
                        {"session_role_ids": list(participant.role_ids)}
                        if participant.kind == "agent"
                        else {}
                    ),
                }
            )
            for participant in session.participants
        ],
    }
    if len(session.agent_participants) > 1:
        fields["recipient_ids"] = list(session.selected_participant_ids)
        fields["pending_turns"] = [
            session_models.PendingTurn(
                id=turn.id,
                participant_id=turn.participant_id,
                user_message_id=turn.input_message_id,
                status="queued",
            )
            for turn in session.pending_turns
            if turn.participant_id is not None and turn.input_message_id is not None
        ]
        fields["cancelled_turns"] = [
            session_models.CancelledQueuedTurn(
                id=turn.id,
                participant_id=turn.participant_id,
                user_message_id=turn.input_message_id,
                status="cancelled",
            )
            for turn in session.cancelled_turns
            if turn.participant_id is not None and turn.input_message_id is not None
        ]
    if agent_role_ids is not None:
        fields["agent_role_ids"] = list(agent_role_ids)
    if session_role_ids is not None:
        fields["session_role_ids"] = list(session_role_ids)
    if unavailable_session_role_ids is not None:
        fields["unavailable_session_role_ids"] = list(unavailable_session_role_ids)
    if session.lineage is not None:
        fields["lineage"] = asdict(session.lineage)
    if session.assignment is not None:
        fields["assignment"] = {
            key: value for key, value in asdict(session.assignment).items() if value is not None
        }
    if session.scenario is not None:
        fields["scenario"] = scenario_progress_to_dto(session.scenario)
    if waiting_for_user is not None:
        fields["waiting_for_user"] = waiting_for_user
    if include_panel:
        fields["panel"] = {"open": session.panel.open, "tab": session.panel.tab}
    return session_models.Session(**fields)


def scenario_progress_to_dto(scenario: ScenarioProgress) -> session_models.ScenarioProgress:
    fields: dict[str, Any] = {
        "message_id": scenario.message_id,
        "phase": scenario.phase.value,
        "completed_steps": scenario.completed_steps,
        "total_steps": scenario.total_steps,
        "failure_count": scenario.failure_count,
        "status": scenario.status.value,
        "result_id": scenario.result_id,
    }
    if scenario.review is not None:
        fields["review"] = session_models.ReviewProgress.model_validate(scenario.review.to_dict())
    if scenario.debate is not None:
        debate_payload = asdict(scenario.debate)
        for idea in debate_payload["ideas"]:
            if idea.get("withdrawal") is None:
                idea.pop("withdrawal", None)
        fields["debate"] = session_models.DebateProgress.model_validate(debate_payload)
    return session_models.ScenarioProgress(**fields)


def session_to_json(
    session: Session,
    summary: SessionSummary,
    active_turn_id: str | None = None,
    *,
    include_project_id: bool = False,
    waiting_for_user: bool | None = None,
    include_panel: bool = False,
    agent_role_ids: Sequence[str] | None = None,
    session_role_ids: Sequence[str] | None = None,
    unavailable_session_role_ids: Sequence[str] | None = None,
) -> dict:
    """Serialize a session for the wire, leaving absent labels out entirely.

    The contract types ``label`` as a plain optional string, so a participant
    without a display name must omit the key rather than send ``null``. Other
    nullable fields keep their explicit ``null``. ``waiting_for_user`` is
    omitted entirely unless the caller passes it, matching the contract note
    that it appears when the user-input capability is advertised.
    """

    data = session_to_dto(
        session,
        summary,
        active_turn_id=active_turn_id,
        waiting_for_user=waiting_for_user,
        include_panel=include_panel,
        agent_role_ids=agent_role_ids,
        session_role_ids=session_role_ids,
        unavailable_session_role_ids=unavailable_session_role_ids,
    ).model_dump(
        mode="json", exclude_unset=True, exclude=None if include_project_id else {"project_id"}
    )
    data["participants"] = [
        {key: value for key, value in participant.items() if value is not None}
        for participant in data["participants"]
    ]
    return data


def user_input_request_to_json(checkpoint: UserInputCheckpoint) -> dict:
    """Serialize a pending continuation as the public request shape.

    Question and option display data passes through verbatim; optional option
    descriptions are omitted rather than sent as null.
    """
    return {
        "id": checkpoint.request.id,
        "turn_id": checkpoint.turn_id,
        "questions": [
            {
                "id": question.id,
                "text": question.text,
                "mode": question.mode.value,
                "options": [
                    {
                        "id": option.id,
                        "label": option.label,
                        **(
                            {"description": option.description}
                            if option.description is not None
                            else {}
                        ),
                    }
                    for option in question.options
                ],
            }
            for question in checkpoint.request.questions
        ],
    }


def tool_approval_request_to_json(request: ToolApprovalRequest) -> dict:
    """Map a durable tool approval request to its HTTP and stream shape."""
    return {
        "id": request.id,
        "turn_id": request.turn_id,
        "participant_id": request.participant_id,
        "tool_call_id": request.tool_call_id,
        "tool_id": request.tool_id,
        "tool_name": request.tool_name,
        "eligible_for_reuse": request.eligible_for_reuse,
        "status": request.status.value,
        **(
            {"artifact_preview": artifact_preview_payload(request.artifact_preview)}
            if request.artifact_preview is not None
            else {}
        ),
        **({"preview": asdict(request.preview)} if request.preview is not None else {}),
        **(
            {"relation_preview": relation_preview_payload(request.relation_preview)}
            if request.relation_preview is not None
            else {}
        ),
    }


def message_to_dto(
    message: Message,
    *,
    agent: AgentConfig | None = None,
    include_command: bool = False,
) -> message_models.Message:
    parts = [
        {"type": "text", "text": part.text}
        if isinstance(part, TextPart)
        else {"type": "reasoning", "text": part.text}
        if isinstance(part, ReasoningPart)
        else dict(part.data)
        for part in message.content
    ]
    author = message_author(message, agent=agent)
    data = {
        "id": message.id,
        "role": message.role,
        "content": parts,
        "author": {"kind": author.kind, "id": author.id},
    }
    if message.created_at:
        data["created_at"] = message.created_at
    participant_id = getattr(message, "participant_id", None)
    if participant_id is not None:
        data["participant_id"] = participant_id
    if getattr(message, "turn_id", None) is not None:
        data["turn_id"] = message.turn_id
    if include_command and isinstance(message, UserMessage) and message.command is not None:
        data["command"] = asdict(message.command)
    if isinstance(message, UserMessage) and message.delegation is not None:
        data["delegation"] = asdict(message.delegation)
    if isinstance(message, UserMessage):
        if message.addressed_participant_ids is not None:
            data["addressed_participant_ids"] = list(message.addressed_participant_ids)
        if message.mentions_applied is not None:
            data["mentions_applied"] = message.mentions_applied
    if isinstance(message, AssistantMessage):
        if message.needs_user_attention is not None:
            data["needs_user_attention"] = message.needs_user_attention
        data["tool_calls"] = [asdict(call) for call in message.tool_calls]
        if message.generation:
            generation = asdict(message.generation)
            # Ordinary messages keep the interruption object absent.
            if generation.get("interruption") is None:
                generation.pop("interruption", None)
            data["generation"] = generation
    elif isinstance(message, ToolMessage):
        data["tool_call_id"] = message.tool_call_id
    return message_models.Message.model_validate(data)


def message_dto_to_domain(message: message_models.Message) -> Message:
    data = message.model_dump(mode="json", exclude_none=True)
    parts = tuple(
        TextPart(p["text"])
        if p["type"] == "text"
        else ReasoningPart(p["text"])
        if p["type"] == "reasoning"
        else UnknownPart(p["type"], p)
        for p in data["content"]
    )
    common = dict(
        id=data["id"],
        content=parts,
        created_at=data.get("created_at"),
        author=Author(**data["author"]) if data.get("author") is not None else None,
        participant_id=data.get("participant_id"),
        turn_id=data.get("turn_id"),
        allow_unknown=True,
    )
    if data["role"] == "user":
        return UserMessage(**common)
    if data["role"] == "tool":
        return ToolMessage(**common, tool_call_id=data["tool_call_id"])
    generation = data.get("generation")
    if generation and generation.get("usage"):
        generation["usage"] = Usage(**generation["usage"])
    if generation and generation.get("interruption"):
        generation["interruption"] = Interruption(**generation["interruption"])
    return AssistantMessage(
        **common,
        tool_calls=tuple(ToolCall(**call) for call in data.get("tool_calls", [])),
        generation=GenerationInfo(**generation) if generation else None,
    )


def turn_to_dto(turn: Turn) -> turn_models.Turn:
    return turn_models.Turn(
        id=turn.id,
        session_id=turn.session_id,
        status=turn.status,  # type: ignore[arg-type]
        reason=turn.reason,
        error_kind=turn.error_kind,
        detail=turn.detail,
        source=turn_models.Author(**asdict(turn.source))
        if turn.status == "failed" and turn.source is not None
        else None,
        user_message_id=turn.input_message_id,
        started_at=_parse_aware(turn.started_at) if turn.started_at else None,
        finished_at=_parse_aware(turn.finished_at) if turn.finished_at else None,
        overrides=None,
        participant_id=(
            turn.participant_id
            or (turn.execution.participant_id if turn.execution is not None else None)
        ),
    )


def problem_dto(
    *,
    typ: str,
    title: str,
    status: int,
    code: str,
    detail: str | None = None,
    instance: str | None = None,
    errors: list[str] | None = None,
    active_turn_id: str | None = None,
    blocking_session_ids: tuple[str, ...] = (),
    blockers: tuple[dict[str, str], ...] = (),
    cycle: tuple[dict[str, str], ...] = (),
    archive_candidates: list[dict[str, Any]] | None = None,
    section_candidates: list[dict[str, Any]] | None = None,
) -> problem_models.Problem:
    return problem_models.Problem(
        type=typ,
        title=title,
        status=status,
        code=code,  # type: ignore[arg-type]
        detail=detail,
        instance=instance,
        errors=errors,
        active_turn_id=active_turn_id,
        blocking_session_ids=[
            problem_models.BlockingSessionId(session_id) for session_id in blocking_session_ids
        ]
        or None,
        blockers=[problem_models.BoardCardReference(**item) for item in blockers] or None,
        cycle=problem_models.BoardRelationCycle(
            [problem_models.BoardRelationCycleCard(**item) for item in cycle]
        )
        if cycle
        else None,
        archive_candidates=[
            problem_models.OpenspecArchiveCandidate.model_validate(item)
            for item in archive_candidates
        ]
        if archive_candidates is not None
        else None,
        section_candidates=[
            problem_models.OpenspecSection.model_validate(item) for item in section_candidates
        ]
        if section_candidates is not None
        else None,
    )


def event_from_core(
    core_event,
    turn_id: str,
    turn: turn_models.Turn | None = None,
    agent: AgentConfig | None = None,
) -> event_models.TurnEvent:
    """Map a core :class:`aodev_core.events.AgentEvent` to a contract TurnEvent.

    ``turn`` (a standalone DTO from ``turn.json``) is converted to the event's
    nested ``Turn`` and only included for terminal events, where the contract
    allows it; core terminal events do not carry timing, so the runner supplies
    the turn DTO when it has one. ``agent`` lets an embedded message report the
    same author it has in session history.
    """

    from aodev_core.events import (
        MemoryRecalled,
        ModelDelta,
        ModelInterrupted,
        ModelRequested,
        ModelResponded,
        ToolCalled,
        ToolReturned,
        TurnFailed,
        TurnFinished,
        TurnStarted,
    )

    event_turn: event_models.Turn | None = None
    if turn is not None and turn.started_at is not None:
        event_turn = event_models.Turn.model_validate(turn.model_dump(mode="json"))

    if isinstance(core_event, TurnStarted):
        # turn.started is not terminal: the contract reserves `turn` for terminal events.
        return event_models.TurnEvent(
            type=event_models.Type.turn_started,
            turn_id=turn_id,
        )
    if isinstance(core_event, MemoryRecalled):
        return event_models.TurnEvent(
            type=event_models.Type.memory_recalled,
            turn_id=turn_id,
            author=event_models.Author(**asdict(core_event.author)),
        )
    if isinstance(core_event, ModelRequested):
        return event_models.TurnEvent(
            type=event_models.Type.model_requested,
            turn_id=turn_id,
            step=core_event.step,
            author=event_models.Author(**asdict(core_event.author)),
            participant_id=core_event.participant_id,
        )
    if isinstance(core_event, ModelDelta):
        return event_models.TurnEvent(
            type=event_models.Type.model_delta,
            turn_id=turn_id,
            step=core_event.step,
            part=event_models.Part(core_event.part),
            text=core_event.text,
            author=event_models.Author(**asdict(core_event.author)),
            participant_id=core_event.participant_id,
        )
    if isinstance(core_event, (ModelResponded, ToolReturned)):
        # Read the event author from the serialized message, including any
        # legacy fallback that also applies to session history.
        message = event_models.Message.model_validate(
            message_to_dto(core_event.message, agent=agent).model_dump(
                mode="json", exclude_none=True
            )
        )
        if isinstance(core_event, ModelResponded):
            return event_models.TurnEvent(
                type=event_models.Type.model_responded,
                turn_id=turn_id,
                step=core_event.step,
                message=message,
                author=message.root.author,
                participant_id=message.root.participant_id,
            )
        return event_models.TurnEvent(
            type=event_models.Type.tool_returned,
            turn_id=turn_id,
            tool_call_id=core_event.result.tool_call_id,
            tool_result=core_event.result.content,
            message=message,
            author=message.root.author,
            participant_id=message.root.participant_id,
        )
    if isinstance(core_event, ModelInterrupted):
        interruption = core_event.interruption
        assert interruption is not None  # the loop always records one
        author = message_author(core_event.message, agent=agent)
        return event_models.TurnEvent(
            type=event_models.Type.model_interrupted,
            turn_id=turn_id,
            step=core_event.step,
            author=event_models.Author(kind=author.kind, id=author.id),
            participant_id=core_event.participant_id,
            message_id=core_event.message.id,
            interruption=event_models.Interruption(
                kind=interruption.kind,
                part=interruption.part,
                sample=interruption.sample,
                # The runtime embeds its turn id in the durable record.
                turn_id=turn_id,
            ),
        )
    if isinstance(core_event, ToolCalled):
        call_participant_id = core_event.participant_id or core_event.call.participant_id
        return event_models.TurnEvent(
            type=event_models.Type.tool_called,
            turn_id=turn_id,
            author=event_models.Author(**asdict(core_event.author)),
            participant_id=call_participant_id,
            tool_author=event_models.Author(**asdict(core_event.tool_author))
            if core_event.tool_author is not None
            else None,
            tool_call=event_models.ToolCall(
                id=core_event.call.id,
                name=core_event.call.name,
                arguments=dict(core_event.call.arguments),
                label=core_event.call.label,
                participant_id=call_participant_id,
                approval_id=core_event.call.approval_id,
            ),
        )
    if isinstance(core_event, TurnFinished):
        return event_models.TurnEvent(
            type=event_models.Type.turn_finished,
            turn_id=turn_id,
            turn=event_turn,
        )
    if isinstance(core_event, TurnFailed):
        return event_models.TurnEvent(
            type=event_models.Type.turn_failed,
            turn_id=turn_id,
            turn=event_turn,
            source=event_turn.source if event_turn is not None else None,
        )
    # Defensive: unknown event type.
    return event_models.TurnEvent(
        type=event_models.Type.turn_failed,
        turn_id=turn_id,
    )


def _parse_aware(value: str) -> datetime:
    """Parse an RFC 3339 / ISO 8601 UTC timestamp into an aware datetime."""
    if not value:
        return datetime.min.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt
