"""Tests for domain <-> DTO mappers."""

from __future__ import annotations

from aodev_core.authors import agent_author, builtin_tool_author
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Author,
    BackendConfig,
    Completion,
    GenerationInfo,
    Interruption,
    Session,
    SessionParticipant,
    SessionSummary,
    TextPart,
    ToolCall,
    ToolMessage,
    ToolResult,
    Turn,
    TurnExecution,
    UserMessage,
)
from aodev_core.errors import BackendErrorKind
from aodev_core.events import (
    MemoryRecalled,
    ModelDelta,
    ModelInterrupted,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFailed,
    TurnFailureReason,
    TurnStarted,
)
from aodev_core.scenario_runs import ScenarioPhase, ScenarioProgress, ScenarioStatus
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
        agent_id="a-1",
        participants=(
            SessionParticipant(id="p-1", kind="user"),
            SessionParticipant(id="p-2", kind="agent", agent_id="a-1"),
        ),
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
    session = Session(
        id="s-1",
        title="",
        participants=(
            SessionParticipant(id="p-1", kind="user"),
            SessionParticipant(id="p-2", kind="agent", agent_id="a-1"),
        ),
    )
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


def test_session_to_dto_includes_scenario_progress_when_present() -> None:
    session = Session(
        id="s-ideas",
        scenario=ScenarioProgress(
            "m-ideas", ScenarioPhase.SCORING, 2, 4, 1, ScenarioStatus.RUNNING
        ),
        participants=(
            SessionParticipant(id="p-user", kind="user"),
            SessionParticipant(id="p-agent", kind="agent", agent_id="a-ideas"),
        ),
    )
    summary = SessionSummary(
        id="s-ideas",
        agent_id="a-ideas",
        title="Ideas",
        created_at="2026-11-11T15:30:00Z",
        updated_at="2026-11-11T15:30:00Z",
        message_count=1,
    )

    dto = session_to_dto(session, summary)

    assert dto.scenario.phase.value == "scoring"
    assert dto.scenario.completed_steps == 2
    assert dto.scenario.failure_count == 1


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


def test_turn_to_dto_maps_execution_participant() -> None:
    turn = Turn(
        id="t-1",
        session_id="s-1",
        status="running",
        started_at="2026-11-11T15:30:00Z",
        execution=TurnExecution("participant-2"),
    )

    assert turn_to_dto(turn).participant_id == "participant-2"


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


def test_message_dto_preserves_membership_and_round_trips_author() -> None:
    call = ToolCall(id="c-1", name="echo", arguments={"x": 1}, participant_id="p-2")
    message = AssistantMessage(
        id="m-1",
        content=(TextPart("hello"),),
        tool_calls=(call,),
        author=agent_author("a-1"),
        participant_id="p-2",
        turn_id="turn-1",
    )
    dto = message_to_dto(message)
    data = dto.model_dump(mode="json", exclude_none=True)
    assert data["participant_id"] == "p-2"
    assert data["tool_calls"][0]["participant_id"] == "p-2"
    back = message_dto_to_domain(dto)
    assert back.participant_id == "p-2"
    assert back.author == agent_author("a-1")
    assert data["turn_id"] == back.turn_id == "turn-1"
    assert back.tool_calls[0].participant_id == "p-2"

    tool = ToolMessage(
        id="m-2",
        tool_call_id="c-1",
        content=(TextPart("done"),),
        author=builtin_tool_author("echo"),
        participant_id="p-2",
    )
    tool_data = message_to_dto(tool).model_dump(mode="json", exclude_none=True)
    assert tool_data["participant_id"] == "p-2"
    assert "turn_id" not in tool_data
    restored = message_dto_to_domain(message_to_dto(tool))
    assert restored.participant_id == "p-2"
    assert restored.author == builtin_tool_author("echo")


def test_event_from_core_maps_participant_attribution() -> None:
    author = agent_author("a-1")
    requested = event_from_core(
        ModelRequested(step=1, message_count=2, author=author, participant_id="p-2"), "t-1"
    )
    assert requested.participant_id == "p-2"
    delta = event_from_core(
        ModelDelta(step=1, text="hi", author=author, participant_id="p-2"), "t-1"
    )
    assert delta.participant_id == "p-2"

    responded = event_from_core(
        ModelResponded(
            step=1,
            completion=Completion(content=(TextPart("reply"),)),
            duration_ms=3,
            message=AssistantMessage(
                id="m-1",
                content=(TextPart("reply"),),
                author=author,
                participant_id="p-2",
            ),
        ),
        "t-1",
    )
    assert responded.participant_id == responded.message.root.participant_id == "p-2"

    call = ToolCall(id="c-1", name="echo", arguments={}, participant_id="p-2")
    called = event_from_core(
        ToolCalled(
            call=call,
            author=author,
            tool_author=builtin_tool_author("echo"),
            participant_id="p-2",
        ),
        "t-1",
    )
    assert called.participant_id == called.tool_call.participant_id == "p-2"
    assert called.author.model_dump() == {"kind": "agent", "id": "a-1"}

    returned = event_from_core(
        ToolReturned(
            result=ToolResult(tool_call_id="c-1", content="done"),
            message=ToolMessage(
                id="m-2",
                tool_call_id="c-1",
                content=(TextPart("done"),),
                author=builtin_tool_author("echo"),
                participant_id="p-2",
            ),
        ),
        "t-1",
    )
    assert returned.participant_id == returned.message.root.participant_id == "p-2"
    assert returned.author.model_dump() == {
        "kind": "tool",
        "id": builtin_tool_author("echo").id,
    }

    interrupted = event_from_core(
        ModelInterrupted(
            step=1,
            expected_count=1,
            message=AssistantMessage(
                id="m-3",
                content=(TextPart("partial"),),
                author=author,
                participant_id="p-2",
                generation=GenerationInfo(
                    backend_id="b",
                    finish_reason="interrupted",
                    interruption=Interruption(
                        kind="repetition_detected", part="text", sample="aaaa"
                    ),
                ),
            ),
        ),
        "t-1",
    )
    assert interrupted.participant_id == "p-2"

    recall = event_from_core(
        MemoryRecalled(records=(), author=Author(kind="memory", id="mem")),
        "t-1",
    )
    assert recall.participant_id is None
