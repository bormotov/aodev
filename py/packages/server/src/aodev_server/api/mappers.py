"""Domain <-> DTO mappers.

The domain layer (``aodev_core``) never depends on pydantic or HTTP concepts.
Mapping lives here, explicitly, so every shape difference between the domain
and the contract is visible in one place.

Generated DTO modules reuse class names (``Message``, ``Turn``, ``ToolCall``,
``Status``, ``Overrides``) so they are referenced through their modules.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime

from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    BackendConfig,
    GenerationInfo,
    Message,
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
    session as session_models,
)
from aodev_server.api.models import (
    turn as turn_models,
)


def backend_config_to_dto(backend: BackendConfig) -> backend_models.Backend:
    return backend_models.Backend(
        id=backend.id,
        kind=backend.kind,
        model=backend.params.get("model"),
        node=backend.params.get("node"),
    )


def info_dto(*, version: str, implementation: str, capabilities: list[str]) -> info_models.Info:
    return info_models.Info(
        version=version,
        implementation=implementation,
        capabilities=capabilities,
    )


def agent_config_to_dto(agent: AgentConfig) -> session_models.Agent:
    return session_models.Agent(
        system_prompt=agent.system_prompt,
        backend_id=agent.backend_id,
        max_steps=agent.max_steps,
    )


def session_to_dto(
    session: Session,
    summary: SessionSummary,
    active_turn_id: str | None = None,
) -> session_models.Session:
    return session_models.Session(
        id=session.id,
        agent=agent_config_to_dto(session.agent) if session.agent is not None else None,
        title=session.title,
        active_turn_id=active_turn_id,
        created_at=_parse_aware(summary.created_at),
        updated_at=_parse_aware(summary.updated_at),
        message_count=summary.message_count,
    )


def message_to_dto(message: Message) -> message_models.Message:
    parts = [
        {"type": "text", "text": part.text}
        if isinstance(part, TextPart)
        else {"type": "reasoning", "text": part.text}
        if isinstance(part, ReasoningPart)
        else dict(part.data)
        for part in message.content
    ]
    data = {"id": message.id, "role": message.role, "content": parts}
    if message.created_at:
        data["created_at"] = message.created_at
    if isinstance(message, AssistantMessage):
        data["tool_calls"] = [asdict(call) for call in message.tool_calls]
        if message.generation:
            data["generation"] = asdict(message.generation)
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
        id=data["id"], content=parts, created_at=data.get("created_at"), allow_unknown=True
    )
    if data["role"] == "user":
        return UserMessage(**common)
    if data["role"] == "tool":
        return ToolMessage(**common, tool_call_id=data["tool_call_id"])
    generation = data.get("generation")
    if generation and generation.get("usage"):
        generation["usage"] = Usage(**generation["usage"])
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
        user_message_id=turn.input_message_id,
        started_at=_parse_aware(turn.started_at) if turn.started_at else None,
        finished_at=_parse_aware(turn.finished_at) if turn.finished_at else None,
        overrides=None,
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
) -> problem_models.Problem:
    return problem_models.Problem(
        type=typ,
        title=title,
        status=status,
        code=code,  # type: ignore[arg-type]
        detail=detail,
        instance=instance,
        errors=errors,
    )


def event_from_core(
    core_event,
    turn_id: str,
    turn: turn_models.Turn | None = None,
) -> event_models.TurnEvent:
    """Map a core :class:`aodev_core.events.AgentEvent` to a contract TurnEvent.

    ``turn`` (a standalone DTO from ``turn.json``) is converted to the event's
    nested ``Turn`` and only included for terminal events, where the contract
    allows it; core terminal events do not carry timing, so the runner supplies
    the turn DTO when it has one.
    """

    from aodev_core.events import (
        MemoryRecalled,
        ModelDelta,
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
        return event_models.TurnEvent(type=event_models.Type.memory_recalled, turn_id=turn_id)
    if isinstance(core_event, ModelRequested):
        return event_models.TurnEvent(
            type=event_models.Type.model_requested, turn_id=turn_id, step=core_event.step
        )
    if isinstance(core_event, ModelDelta):
        return event_models.TurnEvent(
            type=event_models.Type.model_delta,
            turn_id=turn_id,
            step=core_event.step,
            part=event_models.Part(core_event.part),
            text=core_event.text,
        )
    if isinstance(core_event, ModelResponded):
        kwargs: dict = {
            "type": event_models.Type.model_responded,
            "turn_id": turn_id,
            "step": core_event.step,
        }
        if core_event.message is not None:
            kwargs["message"] = event_models.Message.model_validate(
                message_to_dto(core_event.message).model_dump(mode="json", exclude_none=True)
            )
        return event_models.TurnEvent(**kwargs)  # type: ignore[arg-type]
    if isinstance(core_event, ToolCalled):
        return event_models.TurnEvent(
            type=event_models.Type.tool_called,
            turn_id=turn_id,
            tool_call=event_models.ToolCall(
                id=core_event.call.id,
                name=core_event.call.name,
                arguments=dict(core_event.call.arguments),
            ),
        )
    if isinstance(core_event, ToolReturned):
        return event_models.TurnEvent(
            type=event_models.Type.tool_returned,
            turn_id=turn_id,
            tool_call_id=core_event.result.tool_call_id,
            tool_result=core_event.result.content,
            message=event_models.Message.model_validate(
                message_to_dto(core_event.message).model_dump(mode="json", exclude_none=True)
            )
            if core_event.message
            else None,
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
