"""Tests for wiring the submit tool into eligible regular server turns."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.change_plans import ChangePlanApproval
from aodev_core.domain import (
    Agent,
    Capabilities,
    Done,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMode,
    UserMessage,
)
from aodev_core.runtime import Uuid4IdGenerator
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_service import SUBMIT_CHANGE_PLAN_TOOL
from aodev_server.config import ServerSettings
from aodev_server.runtime.turn_runner import TurnRunner
from aodev_store import InMemorySessionStore, SqliteSessionStore


class _Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class _NoTools:
    def get(self, name):
        raise LookupError(name)

    def author_for(self, name):
        raise LookupError(name)

    def specs(self):
        return ()


class _RecordingBackend:
    """Records requests and returns plain text."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        yield TextDelta("ok")
        yield Done()


class _ToolCallBackend:
    """Submits the plan once, then replies with text."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, plan: dict) -> None:
        self._plan = plan
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        if len(self.requests) == 1:
            yield ToolCallChunk(
                ToolCall(id="submit-1", name=SUBMIT_CHANGE_PLAN_TOOL, arguments=self._plan)
            )
        else:
            yield TextDelta("thanks")
        yield Done()


class _ApproveAttemptBackend(_RecordingBackend):
    """Attempts to call an approval tool the server never registers."""

    def __init__(self, plan_id: str) -> None:
        super().__init__()
        self._plan_id = plan_id

    async def stream(self, request):
        self.requests.append(request)
        yield ToolCallChunk(
            ToolCall(
                id="approve-1",
                name="approve_change_plan",
                arguments={"plan_id": self._plan_id},
            )
        )
        yield Done()


class _GatedToolCallBackend(_ToolCallBackend):
    """Blocks before emitting the submit call so the turn can be cancelled."""

    def __init__(self, plan: dict) -> None:
        super().__init__(plan)
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def stream(self, request):
        self.requests.append(request)
        self.started.set()
        await self.release.wait()
        yield ToolCallChunk(
            ToolCall(id="submit-1", name=SUBMIT_CHANGE_PLAN_TOOL, arguments=self._plan)
        )
        yield Done()


def _settings() -> ServerSettings:
    return ServerSettings(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=(),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=1000,
        max_events_per_turn=100_000,
        max_request_bytes=1_048_576,
        cancel_wait_seconds=5,
        shutdown_grace_seconds=10,
    )


def _runner(
    store,
    backend,
    *,
    settings: ChangePlanSettings | None = None,
    change_plans_enabled: bool = True,
    backend_models: dict[str, str | None] | None = None,
) -> TurnRunner:
    return TurnRunner(
        store=store,
        turn_store=store,
        backends={"stub": backend},
        tools=_NoTools(),
        change_plan_settings=settings
        or ChangePlanSettings(
            workspace_parent=Path("/host/workspaces"),
            global_proposer_ids=frozenset({"agent"}),
        ),
        change_plans_enabled=change_plans_enabled,
        backend_models=backend_models or {},
        clock=_Clock(),
        ids=Uuid4IdGenerator(),
        settings=_settings(),
    )


def _plan() -> dict:
    return {"items": [{"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"}]}


def _user_message() -> UserMessage:
    return UserMessage(id="msg-1", content=(TextPart("set things up"),))


async def _terminal(runner: TurnRunner, turn_id: str) -> str:
    deadline = asyncio.get_event_loop().time() + 3.0
    while True:
        turn = await runner.get_turn(turn_id)
        if turn is not None and turn.status != "running":
            return turn.status
        if asyncio.get_event_loop().time() > deadline:
            raise AssertionError("turn did not finish")
        await asyncio.sleep(0.01)


async def _opted_in_agent(store) -> tuple[Agent, object]:
    agent = await store.create_agent(
        Agent("agent", "Agent", backend_id="stub", change_plans_enabled=True)
    )
    session = await store.create_for_agent(agent.id)
    return agent, session


@pytest.mark.asyncio
async def test_opted_in_agent_is_offered_the_submit_tool(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    backend = _RecordingBackend()
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"
    advertised = {tool.name for tool in backend.requests[0].tools}
    assert SUBMIT_CHANGE_PLAN_TOOL in advertised


@pytest.mark.asyncio
async def test_opted_out_agent_is_not_offered_the_submit_tool(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent = await store.create_agent(Agent("agent", "Agent", backend_id="stub"))
    session = await store.create_for_agent(agent.id)
    backend = _RecordingBackend()
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"
    assert SUBMIT_CHANGE_PLAN_TOOL not in {tool.name for tool in backend.requests[0].tools}


@pytest.mark.asyncio
async def test_ephemeral_store_is_not_offered_the_submit_tool():
    store = InMemorySessionStore()
    agent = await store.create_agent(
        Agent("agent", "Agent", backend_id="stub", change_plans_enabled=True)
    )
    session = await store.create_for_agent(agent.id)
    backend = _RecordingBackend()
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"
    assert SUBMIT_CHANGE_PLAN_TOOL not in {tool.name for tool in backend.requests[0].tools}


@pytest.mark.asyncio
async def test_conformance_mode_is_not_offered_the_submit_tool(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    backend = _RecordingBackend()
    runner = _runner(store, backend, change_plans_enabled=False)
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"
    assert SUBMIT_CHANGE_PLAN_TOOL not in {tool.name for tool in backend.requests[0].tools}


@pytest.mark.asyncio
async def test_archived_agent_is_not_offered_the_submit_tool(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    await store.archive_agent(agent.id)
    backend = _RecordingBackend()
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    # An archived agent may still finish the stored session's turn, but it
    # cannot submit a plan.
    await _terminal(runner, turn.id)
    assert SUBMIT_CHANGE_PLAN_TOOL not in {tool.name for tool in backend.requests[0].tools}


@pytest.mark.asyncio
async def test_submission_stores_pending_plan_without_creating_resources(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    before_agents = len((await store.list_agents(limit=200)).items)
    backend = _ToolCallBackend(_plan())
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"

    plans = await store.list_change_plans(session.id, "local-human")
    assert len(plans) == 1
    assert plans[0].proposer_id == agent.id
    assert plans[0].turn_id == turn.id
    assert "Team" in plans[0].payload_json

    # Stored as a plan only: no workspace, project, agent or Skill was created.
    assert await store.list_registered_workspaces() == ()
    assert len((await store.list_agents(limit=200)).items) == before_agents
    assert await store.list_skills() == ()
    assert await store.list_projects() == ()


@pytest.mark.asyncio
async def test_sensitive_plan_arguments_never_enter_history_or_events(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    backend = _ToolCallBackend(_plan())
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"

    stored = await store.get(session.id)
    assistant_calls = [
        call
        for message in stored.messages
        for call in getattr(message, "tool_calls", ())
        if call.name == SUBMIT_CHANGE_PLAN_TOOL
    ]
    assert assistant_calls
    assert all(call.arguments == {} for call in assistant_calls)
    assert all("teams/team" not in message.text for message in stored.messages)
    assert all("Team" not in message.text for message in stored.messages)

    called = []
    async for item in runner.stream_events(turn.id, None):
        if not isinstance(item, tuple):
            continue
        event = item[1]
        event_type = getattr(event, "type", None)
        if getattr(event_type, "value", None) == "tool.called":
            called.append(event)
    assert called
    # The emitted event carries the scrubbed call, never the raw plan.
    serialized = json.dumps([event.model_dump(mode="json") for event in called])
    assert "teams/team" not in serialized
    assert "Team" not in serialized


@pytest.mark.asyncio
async def test_cancellation_before_submit_leaves_no_plan(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    backend = _GatedToolCallBackend(_plan())
    runner = _runner(store, backend)
    turn = await runner.start_turn(session.id, _user_message())
    await backend.started.wait()
    await runner.cancel_turn(turn.id)
    assert await _terminal(runner, turn.id) == "cancelled"
    backend.release.set()
    assert await store.list_change_plans(session.id, "local-human") == ()


@pytest.mark.asyncio
async def test_agent_cannot_approve_through_a_tool_call(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    runner = _runner(store, _ToolCallBackend(_plan()))
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"
    plan_id = (await store.list_change_plans(session.id, "local-human"))[0].id

    backend = _ApproveAttemptBackend(plan_id)
    runner2 = _runner(store, backend)
    turn2 = await runner2.start_turn(session.id, _user_message())
    assert await _terminal(runner2, turn2.id) == "failed"
    advertised = {tool.name for tool in backend.requests[0].tools}
    assert SUBMIT_CHANGE_PLAN_TOOL in advertised
    assert "approve_change_plan" not in advertised

    # Still unapproved: a first explicit human approval records this timestamp.
    approval = await store.record_change_plan_approval(
        ChangePlanApproval(
            plan_id=plan_id,
            reviewer_id="local-human",
            approved_at="2000-01-01T00:00:00+00:00",
        )
    )
    assert approval is not None
    assert approval.approved_at == "2000-01-01T00:00:00+00:00"


@pytest.mark.asyncio
async def test_replay_keeps_only_scrubbed_plan_arguments(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent, session = await _opted_in_agent(store)
    runner = _runner(store, _ToolCallBackend(_plan()))
    turn = await runner.start_turn(session.id, _user_message())
    assert await _terminal(runner, turn.id) == "finished"

    # A later turn rebuilds its prompt from the stored history. The raw plan
    # never reappears: only the scrubbed call and the safe acknowledgment.
    replay = _RecordingBackend()
    runner2 = _runner(store, replay)
    turn2 = await runner2.start_turn(session.id, _user_message())
    assert await _terminal(runner2, turn2.id) == "finished"
    prompt_text = "\n".join(message.text for message in replay.requests[0].messages)
    assert "teams/team" not in prompt_text
    assert "Team" not in prompt_text
