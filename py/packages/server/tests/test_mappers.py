"""Tests for domain <-> DTO mappers."""

from __future__ import annotations

from aodev_core.authors import agent_author
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    BackendConfig,
    Completion,
    Session,
    SessionSummary,
    TextPart,
    ToolCall,
    Turn,
    UserMessage,
)
from aodev_core.errors import BackendErrorKind
from aodev_core.events import (
    ModelDelta,
    ModelResponded,
    TurnFailed,
    TurnFailureReason,
    TurnStarted,
)
from aodev_server.api.mappers import (
    backend_config_to_dto,
    event_from_core,
    info_dto,
    message_dto_to_domain,
    message_to_dto,
    problem_dto,
    session_to_dto,
    turn_to_dto,
)


def test_backend_config_to_dto_maps_all_fields() -> None:
    backend = BackendConfig(
        id="b-1",
        kind="ollama",
        params={"model": "llama3", "node": "node-1", "temperature": 0.7},
    )
    dto = backend_config_to_dto(backend)
    assert dto.id == "b-1"
    assert dto.kind == "ollama"
    assert dto.model == "llama3"
    assert dto.node == "node-1"


def test_info_dto() -> None:
    dto = info_dto(
        version="1.0.0",
        server_version="1.4.0",
        implementation="python-mvp",
        capabilities=["sessions", "turns", "backends"],
    )
    assert dto.version == "1.0.0"
    assert dto.server_version == "1.4.0"
    assert dto.implementation == "python-mvp"
    assert {c.value for c in dto.capabilities} == {"sessions", "turns", "backends"}


def test_session_to_dto_includes_active_turn_and_timestamps() -> None:
    session = Session(
        id="s-1",
        agent=AgentConfig(id="a-1", name="x", system_prompt="p", backend_id="b", max_steps=4),
        title="My Session",
    )
    summary = SessionSummary(
        id="s-1",
        agent_id="a-1",
        title="My Session",
        created_at="2026-11-11T15:30:00Z",
        updated_at="2026-11-11T15:45:00Z",
        message_count=3,
    )
    dto = session_to_dto(session, summary, active_turn_id="turn-1")
    assert dto.id == "s-1"
    assert dto.title == "My Session"
    assert dto.active_turn_id == "turn-1"
    assert dto.message_count == 3
    assert dto.agent.system_prompt == "p"
    assert dto.agent.backend_id == "b"
    assert dto.agent.max_steps == 4
    assert dto.created_at.hour == 15


def test_session_to_dto_omits_agent_and_turn_when_none() -> None:
    session = Session(id="s-1", title="")
    summary = SessionSummary(
        id="s-1",
        agent_id="",
        title="",
        created_at="2026-11-11T15:30:00Z",
        updated_at="2026-11-11T15:30:00Z",
        message_count=0,
    )
    dto = session_to_dto(session, summary)
    assert dto.agent is None
    assert dto.active_turn_id is None


def test_message_to_dto_preserves_all_fields() -> None:
    message = AssistantMessage(
        id="m-1",
        content=(TextPart("hello"),),
        tool_calls=(ToolCall(id="c-1", name="echo", arguments={"x": 1}),),
        created_at="2026-11-11T15:30:00Z",
    )
    dto = message_to_dto(message).root
    assert dto.id == "m-1"
    assert dto.role == "assistant"
    assert dto.content[0].text == "hello"
    assert len(dto.tool_calls) == 1
    assert dto.tool_calls[0].id == "c-1"
    assert dto.tool_calls[0].name == "echo"
    assert dto.tool_calls[0].arguments == {"x": 1}
    assert dto.created_at is not None


def test_message_dto_to_domain_round_trip() -> None:
    message = UserMessage(id="m-1", content=(TextPart("hi"),), created_at=None)
    dto = message_to_dto(message)
    back = message_dto_to_domain(dto)
    assert back.id == message.id
    assert back.role == message.role
    assert back.content == message.content


def test_turn_to_dto_maps_terminal_fields() -> None:
    turn = Turn(
        id="t-1",
        session_id="s-1",
        status="failed",
        reason="backend_error",
        error_kind="timeout",
        detail="boom",
        source=agent_author("a-1"),
        backend_id="b-1",
        input_message_id="m-1",
        started_at="2026-11-11T15:30:00Z",
        finished_at="2026-11-11T15:31:00Z",
    )
    dto = turn_to_dto(turn)
    assert dto.id == "t-1"
    assert dto.session_id == "s-1"
    assert dto.status.value == "failed"
    assert dto.reason == "backend_error"
    assert dto.error_kind == "timeout"
    assert dto.detail == "boom"
    assert dto.source.model_dump() == {"kind": "agent", "id": "a-1"}
    assert dto.user_message_id == "m-1"
    assert dto.started_at is not None
    assert dto.finished_at is not None


def test_problem_dto_includes_errors() -> None:
    dto = problem_dto(
        typ="https://aodev.dev/problems/session-not-found",
        title="Session not found",
        status=404,
        code="session_not_found",
        detail="No such session.",
        instance="/v1/sessions/abc",
        errors=["session_id"],
    )
    assert dto.code.value == "session_not_found"
    assert dto.errors == ["session_id"]
    assert dto.instance == "/v1/sessions/abc"


def test_problem_dto_omits_optional_fields() -> None:
    dto = problem_dto(
        typ="https://aodev.dev/problems/internal",
        title="Internal error",
        status=500,
        code="internal_error",
    )
    assert dto.detail is None
    assert dto.instance is None
    assert dto.errors is None


def test_event_from_core_turn_delta_and_responded() -> None:
    ev = event_from_core(TurnStarted(turn_id="t-1", session_id="s-1", agent_id="a-1"), "t-1")
    assert ev.type.value == "turn.started"
    assert ev.turn_id == "t-1"
    assert ev.turn is None

    ev = event_from_core(ModelDelta(step=2, text="world", author=agent_author("a-1")), "t-1")
    assert ev.type.value == "model.delta"
    assert ev.step == 2
    assert ev.text == "world"
    assert ev.author.model_dump() == {"kind": "agent", "id": "a-1"}

    ev = event_from_core(
        ModelResponded(
            step=1,
            completion=Completion(content=(TextPart("reply"),)),
            duration_ms=3,
            message=AssistantMessage(id="m-1", content=(TextPart("reply"),)),
        ),
        "t-1",
    )
    assert ev.type.value == "model.responded"
    assert ev.message is not None
    assert ev.message.root.id == "m-1"
    assert ev.message.root.content[0].text == "reply"
    assert ev.author == ev.message.root.author


def test_event_from_core_terminal_includes_turn() -> None:
    from aodev_server.api.mappers import turn_to_dto

    turn = turn_to_dto(
        Turn(
            id="t-1",
            session_id="s-1",
            status="failed",
            reason="backend_error",
            error_kind="timeout",
            detail="boom",
            source=agent_author("a-1"),
            backend_id="b-1",
            input_message_id="m-1",
            started_at="2026-11-11T15:30:00Z",
            finished_at="2026-11-11T15:31:00Z",
        )
    )
    ev = event_from_core(
        TurnFailed(
            reason=TurnFailureReason.BACKEND_ERROR,
            detail="boom",
            error_kind=BackendErrorKind.TIMEOUT,
            source=agent_author("a-1"),
        ),
        "t-1",
        turn=turn,
    )
    assert ev.type.value == "turn.failed"
    assert ev.turn is not None
    assert ev.turn.id == "t-1"
    assert ev.turn.status.value == "failed"
    assert ev.turn.reason == "backend_error"
    assert ev.source == ev.turn.source
    assert ev.source.model_dump() == {"kind": "agent", "id": "a-1"}
