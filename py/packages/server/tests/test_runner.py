"""Tests for the detached turn runner (TurnRunner + TurnEventLog).

Exercises the turn runtime directly, without the HTTP layer: start,
busy-session rejection, backend override, unknown backend, cancellation
(including during a blocking backend stream), cancelling a finished turn,
orphan marking at startup, shutdown, event ids and replay, retention eviction
and the per-turn event cap.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from aodev_core.authors import (
    agent_author,
    builtin_tool_author,
    client_executor_author,
    local_human_author,
    runtime_author,
)
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    Capabilities,
    Completion,
    Done,
    MemoryMode,
    Project,
    ReasoningDelta,
    SessionAgentMemberConfig,
    Skill,
    TextDelta,
    TextPart,
    ToolApproval,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolMode,
    Turn,
    UserMessage,
)
from aodev_core.error_reporting import (
    disable_server_error_reporting,
    enable_server_error_reporting,
    server_error_reporting_enabled,
)
from aodev_core.errors import (
    BackendError,
    BackendErrorKind,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_core.events import TurnFailureReason
from aodev_core.loop import AgentLoop
from aodev_core.memory import MemoryService
from aodev_core.memory_save import MemorySaveRequest, MemorySaveTrigger
from aodev_core.participant_context import SYSTEM_INFORMATION_TOOL_NAMES
from aodev_core.runtime import Uuid4IdGenerator
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_core.tools import StubTool, ToolRegistry
from aodev_core.user_input import (
    ASK_USER_TOOL_NAME,
    TextAnswer,
    UserInputAnswer,
    UserInputPhase,
)
from aodev_inference.ollama.backend import OllamaBackend
from aodev_server import cli, managed_config
from aodev_server.composition import SYSTEM_GUIDE_SKILL_NAMES
from aodev_server.config import ServerSettings
from aodev_server.projects import register_project
from aodev_server.runtime import turn_runner
from aodev_server.runtime.turn_runner import TurnRunner
from aodev_server.skill_discovery import (
    discover_built_in_skills,
    discover_skills,
    resolve_skill_context,
)
from aodev_server.system_tools import SystemInformationFactory
from aodev_store import InMemorySessionStore, SqliteMemoryStore, SqliteSessionStore, StubMemory
from aodev_store import sqlite as sqlite_store
from loguru import logger


class ScriptedBackend:
    """Yields scripted completions, recording how many times stream was called."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, *completions: Completion, error: BaseException | None = None) -> None:
        self._completions = list(completions)
        self._error = error
        self.calls = 0
        self.requests = []

    async def stream(self, request):
        self.calls += 1
        self.requests.append(request)
        if self._error is not None:
            raise self._error
        if not self._completions:
            raise AssertionError("scripted backend ran out of completions")
        completion = self._completions.pop(0)
        if completion.content is not None:
            yield TextDelta(completion.content)
        yield Done(finish_reason=completion.finish_reason)


class GatedSkillBackend:
    """Pauses the first Skill load so the agent can be edited mid-turn."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, skill_id: str) -> None:
        self.started = asyncio.Event()
        self.released = asyncio.Event()
        self.requests = []
        self.skill_id = skill_id

    async def stream(self, request):
        self.requests.append(request)
        call_index = len(self.requests)
        if call_index == 1:
            self.started.set()
            await self.released.wait()
        if call_index in (1, 3):
            yield ToolCallChunk(
                ToolCall(
                    id=f"load-{call_index}",
                    name="load_skill",
                    arguments={"skill_id": self.skill_id},
                )
            )
        else:
            yield TextDelta("reply")
        yield Done()


class BlockingBackend:
    """Blocks inside ``stream`` until released or the task is cancelled."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self._released = asyncio.Event()

    async def stream(self, request):
        self.started.set()
        if False:  # pragma: no cover - make this an async generator
            yield  # type: ignore[misc]
        await self._released.wait()

    def release(self) -> None:
        self._released.set()


class StubbornBackend:
    """Ignores cancellation and keeps blocking until released."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self._released = asyncio.Event()

    async def stream(self, request):
        self.started.set()
        if False:  # pragma: no cover - make this an async generator
            yield  # type: ignore[misc]
        try:
            await self._released.wait()
        except asyncio.CancelledError:
            # Ignore cancellation and keep waiting.
            await self._released.wait()

    def release(self) -> None:
        self._released.set()


class FakeTools:
    """Minimal tool registry: no tools advertised."""

    def get(self, name):
        raise LookupError(name)

    def author_for(self, name):
        raise LookupError(name)

    def specs(self):
        return ()


class AskUserBackend:
    """Yields one ``ask_user`` call first, then plain text on later requests."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, question: dict) -> None:
        self._question = question
        self.calls = 0
        self.second_started = asyncio.Event()
        self.third_started = asyncio.Event()

    async def stream(self, request):
        self.calls += 1
        if self.calls > 1:
            self.second_started.set()
        if self.calls > 2:
            self.third_started.set()
        if self.calls == 1:
            yield ToolCallChunk(
                ToolCall(
                    id="ask-1",
                    name=ASK_USER_TOOL_NAME,
                    arguments={"questions": [self._question]},
                )
            )
        else:
            yield TextDelta("understood")
        yield Done(finish_reason="stop")


class AlternatingAskUserBackend:
    """Ask on the first request for each participant and record every prompt."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.calls = 0
        self.requests = []

    async def stream(self, request):
        self.calls += 1
        self.requests.append(request)
        if self.calls in (1, 3):
            yield ToolCallChunk(
                ToolCall(
                    id=f"ask-{self.calls}",
                    name=ASK_USER_TOOL_NAME,
                    arguments={"questions": [ASK_QUESTION]},
                )
            )
        else:
            yield TextDelta(f"participant reply {self.calls}")
        yield Done(finish_reason="stop")


class FakeClock:
    """A clock whose ``now`` can be set directly."""

    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def set(self, now: datetime) -> None:
        self._now = now


def _utc_clock():
    class UtcClock:
        def now(self):
            return datetime.now(UTC)

    return UtcClock()


def _settings(**overrides) -> ServerSettings:
    base = dict(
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
    base.update(overrides)
    return ServerSettings(**base)


def _build_runner(
    *,
    store,
    backends=None,
    clock=None,
    settings=None,
    tools=None,
    workspace_root=None,
    memory=None,
    memory_save_on_events=True,
    memory_tools_enabled=True,
    built_in_skill_roots=(),
    user_input_guide_enabled=True,
    system_information_factory=None,
) -> TurnRunner:
    return TurnRunner(
        store=store,
        turn_store=store,
        backends=backends or {},
        tools=tools if tools is not None else FakeTools(),
        workspace_root=workspace_root,
        memory=memory,
        memory_save_on_events=memory_save_on_events,
        memory_tools_enabled=memory_tools_enabled,
        built_in_skill_roots=built_in_skill_roots,
        user_input_guide_enabled=user_input_guide_enabled,
        system_information_factory=system_information_factory,
        clock=clock or _utc_clock(),
        ids=Uuid4IdGenerator(),
        settings=settings or _settings(),
    )


def _user_message(content="hello", message_id="msg-1"):
    return UserMessage(id=message_id, content=(TextPart(content),))


async def _wait_for_terminal(runner, turn_id, wait_timeout: float = 2.0):
    deadline = asyncio.get_event_loop().time() + wait_timeout
    while True:
        turn = await runner.get_turn(turn_id)
        if turn is not None and turn.status != "running":
            return turn
        if asyncio.get_event_loop().time() > deadline:
            raise AssertionError(f"turn {turn_id} did not reach terminal status")
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_start_turn_returns_running_turn_with_user_message_id():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    turn = await runner.start_turn(session.id, _user_message())
    assert turn.status == "running"


@pytest.mark.asyncio
async def test_group_turns_resolve_each_membership_and_isolate_provider_prompts():
    store = InMemorySessionStore()
    agent = await store.create_agent(
        Agent("shared-agent", "Shared", backend_id="stub", system_prompt="one config")
    )
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        )
    )
    backend = ScriptedBackend(
        Completion(content="first private answer"),
        Completion(content="second answer"),
        Completion(content="first next answer"),
        Completion(content="second next answer"),
    )
    runner = _build_runner(store=store, backends={"stub": backend})

    first_turn = await runner.start_turn(
        session.id, _user_message("compare", "question-1"), max_steps=7
    )
    await _wait_for_terminal(runner, first_turn.id)
    stored = await store.get(session.id)
    second_turn_id = next(
        turn_id
        for turn_id, input_id in stored.turn_inputs
        if input_id == first_turn.input_message_id and turn_id != first_turn.id
    )
    second_turn = await _wait_for_terminal(runner, second_turn_id)
    assert second_turn.status == "finished"
    assert first_turn.participant_id == session.agent_participants[0].id
    assert second_turn.participant_id == session.agent_participants[1].id
    assert first_turn.max_steps_override == second_turn.max_steps_override == 7
    assert backend.calls == 2
    assert all(
        "first private answer" not in message.text for message in backend.requests[1].messages
    )

    next_first = await runner.start_turn(session.id, _user_message("next question", "question-2"))
    await _wait_for_terminal(runner, next_first.id)
    stored = await store.get(session.id)
    next_second_id = next(
        turn_id
        for turn_id, input_id in stored.turn_inputs
        if input_id == next_first.input_message_id and turn_id != next_first.id
    )
    await _wait_for_terminal(runner, next_second_id)
    assert backend.calls == 4
    previous_prompt = backend.requests[2].messages
    assert any("first private answer" in message.text for message in previous_prompt)
    assert any("second answer" in message.text for message in previous_prompt)
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_group_dispatch_keeps_one_active_turn_and_continues_after_setup_failure():
    store = InMemorySessionStore()
    first_agent = await store.create_agent(Agent("group-first", "First", backend_id="stub"))
    missing_agent = await store.create_agent(
        Agent("group-missing", "Missing", backend_id="not-configured")
    )
    last_agent = await store.create_agent(Agent("group-last", "Last", backend_id="stub"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(first_agent.id, "First"),
            SessionAgentMemberConfig(missing_agent.id, "Missing"),
            SessionAgentMemberConfig(last_agent.id, "Last"),
        )
    )
    backend = ScriptedBackend(Completion(content="first reply"), Completion(content="last reply"))
    runner = _build_runner(store=store, backends={"stub": backend})

    first_turn = await runner.start_turn(session.id, _user_message("compare", "setup-question"))
    current = await runner.active_turn_for_session(session.id)
    assert current is not None and current.id == first_turn.id
    admitted = await store.get(session.id)
    assert len(admitted.pending_turns) == 2
    await _wait_for_terminal(runner, first_turn.id)
    stored = await store.get(session.id)
    failed_turn = next(item for item in stored.turn_inputs if item[0] != first_turn.id)
    second_turn_id = failed_turn[0]
    failed = await _wait_for_terminal(runner, second_turn_id)
    assert failed.status == "failed"
    third_turn_id = next(
        turn_id
        for turn_id, input_id in stored.turn_inputs
        if input_id == first_turn.input_message_id
        and turn_id not in (first_turn.id, second_turn_id)
    )
    third = await _wait_for_terminal(runner, third_turn_id)
    assert third.status == "finished"
    assert backend.calls == 2
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_stopping_current_group_turn_discards_uncommitted_text_and_advances():
    store = InMemorySessionStore()
    first_agent = await store.create_agent(Agent("group-stop-first", "First", backend_id="slow"))
    second_agent = await store.create_agent(Agent("group-stop-second", "Second", backend_id="stub"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(first_agent.id, "First"),
            SessionAgentMemberConfig(second_agent.id, "Second"),
        )
    )
    slow = BlockingBackend()
    runner = _build_runner(
        store=store,
        backends={"slow": slow, "stub": ScriptedBackend(Completion(content="second reply"))},
    )
    first_turn = await runner.start_turn(session.id, _user_message("compare", "stop-current"))
    await slow.started.wait()
    await runner.cancel_turn(first_turn.id)
    await _wait_for_terminal(runner, first_turn.id)
    stored = await store.get(session.id)
    second_turn_id = next(
        turn_id
        for turn_id, input_id in stored.turn_inputs
        if input_id == first_turn.input_message_id and turn_id != first_turn.id
    )
    second_turn = await _wait_for_terminal(runner, second_turn_id)
    assert second_turn.status == "finished"
    assert not any(
        isinstance(message, AssistantMessage) and message.turn_id == first_turn.id
        for message in stored.messages
    )
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_stop_group_message_retains_partial_and_cancels_queued_turns():
    class PartialBlockingBackend(BlockingBackend):
        async def stream(self, request):
            self.started.set()
            yield TextDelta("visible partial")
            await self._released.wait()

    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("group-stop-all-agent", "Agent", backend_id="slow"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        )
    )
    backend = PartialBlockingBackend()
    runner = _build_runner(store=store, backends={"slow": backend})
    active = await runner.start_turn(session.id, _user_message("compare", "stop-all"))
    await backend.started.wait()
    stopped = await runner.stop_group_message(session.id, active.input_message_id)
    assert stopped is not None
    current = await runner.get_turn(active.id)
    assert current is not None and current.status == "cancelled"
    queued = [item for item in (await store.get(session.id)).cancelled_turns]
    assert len(queued) == 1 and queued[0].status == "cancelled"
    partial = [
        item
        for item in stopped.messages
        if isinstance(item, AssistantMessage) and item.turn_id == active.id
    ]
    assert len(partial) == 1 and partial[0].text == "visible partial"
    assert partial[0].generation is not None
    assert partial[0].generation.finish_reason == "cancelled"
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_stop_group_message_targets_the_successor_after_handoff():
    store = InMemorySessionStore()
    first_agent = await store.create_agent(Agent("stop-handoff-first", "First", backend_id="fast"))
    second_agent = await store.create_agent(
        Agent("stop-handoff-second", "Second", backend_id="slow")
    )
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(first_agent.id, "First"),
            SessionAgentMemberConfig(second_agent.id, "Second"),
        )
    )
    slow = BlockingBackend()
    runner = _build_runner(
        store=store,
        backends={"fast": ScriptedBackend(Completion(content="first answer")), "slow": slow},
    )
    first_turn = await runner.start_turn(session.id, _user_message("compare", "stop-handoff"))
    await _wait_for_terminal(runner, first_turn.id)
    await slow.started.wait()
    stored_before_stop = await store.get(session.id)
    second_turn_id = next(
        turn_id
        for turn_id, input_id in stored_before_stop.turn_inputs
        if input_id == first_turn.input_message_id and turn_id != first_turn.id
    )
    stopped = await runner.stop_group_message(session.id, first_turn.input_message_id)
    assert stopped is not None
    current = await runner.active_turn_for_session(session.id)
    assert current is None
    assert (await store.get_turn(first_turn.id)).status == "finished"
    assert (await store.get_turn(second_turn_id)).status == "cancelled"
    assert len(stopped.cancelled_turns) == 0
    assert not any(
        isinstance(item, AssistantMessage)
        and item.participant_id == session.agent_participants[1].id
        for item in stopped.messages
    )
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_system_input_waits_for_group_stop_then_uses_saved_recipients():
    class GateFirstBackend:
        capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

        def __init__(self):
            self.started = asyncio.Event()
            self.release = asyncio.Event()
            self.all_system_recipients_done = asyncio.Event()
            self.calls = 0

        async def stream(self, request):
            self.calls += 1
            if self.calls == 1:
                self.started.set()
                yield TextDelta("first reply")
                await self.release.wait()
            else:
                yield TextDelta("processed system input")
                if self.calls >= 3:
                    self.all_system_recipients_done.set()
            yield Done()

    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("system-input-agent", "Agent", backend_id="gate"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        )
    )
    backend = GateFirstBackend()
    runner = _build_runner(store=store, backends={"gate": backend})
    active = await runner.start_turn(session.id, _user_message("compare", "system-queue"))
    await backend.started.wait()
    assert await runner.deliver_system_input(
        session.id, "delivery-system-1", "system notice", Author("system", "feed")
    )
    assert backend.calls == 1
    stopped = await runner.stop_group_message(session.id, active.input_message_id)
    assert stopped is not None

    await asyncio.wait_for(backend.all_system_recipients_done.wait(), timeout=2)
    current = await store.get(session.id)
    inputs = [item for item in current.messages if isinstance(item, UserMessage)]
    assert [item.text for item in inputs] == ["compare", "system notice"]
    assert current.selected_participant_ids == session.selected_participant_ids
    assert await store.pending_system_inputs(session.id) == ()
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_system_input_stays_queued_during_group_approval():
    store = InMemorySessionStore()
    first_agent = await store.create_agent(
        Agent("system-approval-first", "First", backend_id="ask")
    )
    second_agent = await store.create_agent(
        Agent("system-approval-second", "Second", backend_id="reply")
    )
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(first_agent.id, "First"),
            SessionAgentMemberConfig(second_agent.id, "Second"),
        )
    )
    backend = AskUserBackend(ASK_QUESTION)
    runner = _build_runner(
        store=store,
        backends={"ask": backend, "reply": ScriptedBackend(Completion(content="second reply"))},
    )
    turn = await runner.start_turn(session.id, _user_message("compare", "system-approval"))
    checkpoint = await _wait_for_wait(runner, session.id)
    assert await runner.deliver_system_input(
        session.id, "approval-system-delivery", "system notice", Author("system", "feed")
    )
    assert backend.calls == 1
    assert len(await store.pending_system_inputs(session.id)) == 1
    answer = UserInputAnswer(
        request_id=checkpoint.request.id,
        answers=(TextAnswer(question_id=checkpoint.request.questions[0].id, text="staging"),),
    )
    assert await runner.submit_user_input(
        session.id, turn.id, checkpoint.request.id, answer, local_human_author()
    )
    await _wait_for_terminal(runner, turn.id)
    await asyncio.wait_for(backend.third_started.wait(), timeout=2)
    assert await store.pending_system_inputs(session.id) == ()
    stored = await store.get(session.id)
    assert [item.text for item in stored.messages if isinstance(item, UserMessage)] == [
        "compare",
        "system notice",
    ]
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_runner_start_reconciles_group_queue_before_wait_recovery():
    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("restart-group-agent", "Agent", backend_id="stub"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        )
    )
    first, second = session.agent_participants
    message = _user_message("restart question", "restart-group-input")
    active = Turn(
        "restart-group-active",
        session.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=first.id,
    )
    queued = Turn(
        "restart-group-queued",
        session.id,
        "pending",
        input_message_id=message.id,
        participant_id=second.id,
    )
    await store.admit_group_turn(
        active,
        message,
        expected_count=0,
        recipient_ids=(first.id, second.id),
        queued_turns=(queued,),
    )
    runner = _build_runner(store=store, backends={"stub": ScriptedBackend()})
    await runner.start()
    stored = await store.get(session.id)
    interrupted = await store.get_turn(active.id)
    cancelled = await store.get_turn(queued.id)
    assert interrupted.status == "failed"
    assert interrupted.reason == TurnFailureReason.SERVER_RESTARTED.value
    assert cancelled.status == "cancelled"
    assert stored.pending_turns == ()
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_group_approval_restart_closes_wait_and_allows_new_send(tmp_path):
    path = tmp_path / "group-restart.db"
    store = SqliteSessionStore(path)
    first_agent = await store.create_agent(Agent("group-restart-first", "First", backend_id="ask"))
    second_agent = await store.create_agent(
        Agent("group-restart-second", "Second", backend_id="reply")
    )
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(first_agent.id, "First"),
            SessionAgentMemberConfig(second_agent.id, "Second"),
        )
    )
    runner = _build_runner(
        store=store,
        backends={
            "ask": AskUserBackend(ASK_QUESTION),
            "reply": ScriptedBackend(Completion(content="reply")),
        },
    )
    await runner.start()
    turn = await runner.start_turn(session.id, _user_message("restart", "group-restart"))
    await _wait_for_wait(runner, session.id)
    await runner.shutdown(0)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    restarted = _build_runner(
        store=reopened,
        backends={
            "ask": ScriptedBackend(Completion(content="first reply again")),
            "reply": ScriptedBackend(Completion(content="reply again")),
        },
    )
    await restarted.start()
    failed = await reopened.get_turn(turn.id)
    assert failed is not None
    assert failed.status == "failed"
    assert failed.reason == TurnFailureReason.SERVER_RESTARTED.value
    assert await restarted.get_user_input(session.id) is None
    recovered = await reopened.get(session.id)
    assert recovered.pending_turns == ()
    assert recovered.cancelled_turns
    follow_up = await restarted.start_turn(
        session.id, _user_message("after restart", "group-follow-up")
    )
    assert (await _wait_for_terminal(restarted, follow_up.id)).status == "finished"
    await restarted.shutdown(0)
    await reopened.aclose()


@pytest.mark.asyncio
async def test_group_provider_prompts_keep_own_wait_context_and_hide_sibling_turns():
    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("group-wait-agent", "Agent", backend_id="stub"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        )
    )
    backend = AlternatingAskUserBackend()
    runner = _build_runner(store=store, backends={"stub": backend})
    first_turn = await runner.start_turn(session.id, _user_message("question", "wait-question"))
    first_checkpoint = await _wait_for_wait(runner, session.id)
    answer = UserInputAnswer(
        request_id=first_checkpoint.request.id,
        answers=(
            TextAnswer(question_id=first_checkpoint.request.questions[0].id, text="first input"),
        ),
    )
    await runner.submit_user_input(
        session.id, first_turn.id, first_checkpoint.request.id, answer, local_human_author()
    )
    await _wait_for_terminal(runner, first_turn.id)

    second_checkpoint = await _wait_for_wait(runner, session.id)
    second_turn_id = second_checkpoint.turn_id
    second_request = backend.requests[2]
    assert all("participant reply 2" not in message.text for message in second_request.messages)
    assert all(
        call.id != "ask-1"
        for message in second_request.messages
        for call in getattr(message, "tool_calls", ())
    )
    answer = UserInputAnswer(
        request_id=second_checkpoint.request.id,
        answers=(
            TextAnswer(question_id=second_checkpoint.request.questions[0].id, text="second input"),
        ),
    )
    await runner.submit_user_input(
        session.id, second_turn_id, second_checkpoint.request.id, answer, local_human_author()
    )
    await _wait_for_terminal(runner, second_turn_id)

    resumed_second = backend.requests[3].messages
    assert any("second input" in message.text for message in resumed_second)
    assert any(
        call.id == "ask-3"
        for message in resumed_second
        for call in getattr(message, "tool_calls", ())
    )
    assert all("participant reply 2" not in message.text for message in resumed_second)
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_group_inference_failure_is_recorded_for_its_actor_and_hands_off():
    store = InMemorySessionStore()
    failing = await store.create_agent(Agent("group-fail", "Failing", backend_id="bad"))
    succeeding = await store.create_agent(Agent("group-recover", "Recover", backend_id="good"))
    session = await store.create_group_for_agents(
        (
            SessionAgentMemberConfig(failing.id, "Failing"),
            SessionAgentMemberConfig(succeeding.id, "Recover"),
        )
    )
    good_backend = ScriptedBackend(Completion(content="recovered"))
    runner = _build_runner(
        store=store,
        backends={
            "bad": ScriptedBackend(error=BackendError(BackendErrorKind.UNAVAILABLE, "offline")),
            "good": good_backend,
        },
    )

    first = await runner.start_turn(session.id, _user_message("compare", "failure-question"))
    failed = await _wait_for_terminal(runner, first.id)
    assert failed.status == "failed"
    stored = await store.get(session.id)
    successor_id = next(
        turn_id
        for turn_id, input_id in stored.turn_inputs
        if input_id == first.input_message_id and turn_id != first.id
    )
    successor = await _wait_for_terminal(runner, successor_id)
    assert successor.status == "finished"
    assert successor.participant_id == session.agent_participants[1].id
    assert good_backend.calls == 1
    await runner.shutdown(0)


@pytest.mark.asyncio
async def test_server_offers_asking_the_user_guide_and_loads_it_on_demand(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    attached = await store.create_skill(Skill("existing", "existing-guide", "", "Existing body"))
    agent = await store.create_agent(Agent("agent", "Agent", skill_ids=(attached.id,)))
    session = await store.create_for_agent(agent.id)
    roots = (Path(managed_config.__file__).with_name("built_in_skills"),)
    guide = next(
        item.skill
        for item in discover_built_in_skills(roots)
        if item.skill.name == "asking-the-user"
    )
    backend = GatedSkillBackend(guide.id)
    backend.released.set()
    runner = _build_runner(store=store, backends={"stub": backend}, built_in_skill_roots=roots)
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        first, second = backend.requests
        assert {tool.name for tool in first.tools} == {ASK_USER_TOOL_NAME, "load_skill"}
        existing, automatic = json.loads(first.messages[0].text.splitlines()[-1])
        assert existing["name"] == attached.name
        assert automatic == {
            "skill_id": guide.id,
            "name": guide.name,
            "description": guide.description,
            "origin": "built-in",
        }
        assert all(guide.body not in message.text for message in first.messages)
        assert second.messages[-1].text == guide.body
        assert await store.get_agent(agent.id) == agent
        assert (await store.get(session.id)).agent == session.agent
    finally:
        await runner.shutdown(grace_seconds=0)
        await store.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["omitted-root", "native", "no-tools", "no-adapter", "no-store"])
async def test_server_omits_asking_the_user_guide_when_ineligible(case, monkeypatch):
    store = InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    backend = ScriptedBackend(Completion(content="reply"))
    if case in {"native", "no-tools"}:
        mode = ToolMode.native if case == "native" else ToolMode.none
        backend.capabilities = replace(backend.capabilities, tool_mode=mode)
    if case == "no-adapter":
        monkeypatch.setattr(turn_runner, "_HUMAN_INPUT", None)
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        built_in_skill_roots=(
            ()
            if case == "omitted-root"
            else (Path(managed_config.__file__).with_name("built_in_skills"),)
        ),
    )
    if case == "no-store":
        monkeypatch.setattr(runner, "_user_input_store", lambda: None)
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        (request,) = backend.requests
        assert all("asking-the-user" not in message.text for message in request.messages)
        assert "load_skill" not in {tool.name for tool in request.tools}
    finally:
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_server_keeps_effective_asking_the_user_namesake():
    store = InMemorySessionStore()
    guide = await store.create_skill(
        Skill("custom", "asking-the-user", "Custom description", "Custom body")
    )
    agent = await store.create_agent(Agent("agent", "Agent", skill_ids=(guide.id,)))
    session = await store.create_for_agent(agent.id)
    backend = GatedSkillBackend(guide.id)
    backend.released.set()
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        built_in_skill_roots=(Path(managed_config.__file__).with_name("built_in_skills"),),
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        first, second = backend.requests
        assert json.loads(first.messages[0].text.splitlines()[-1]) == [
            {
                "skill_id": guide.id,
                "name": guide.name,
                "description": guide.description,
                "origin": "global",
            }
        ]
        assert second.messages[-1].text == guide.body
    finally:
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_server_advertises_memory_guide_and_loads_body_on_demand(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent = await store.create_agent(Agent("agent", "Agent", memory_tools=("memory_read",)))
    session = await store.create_for_agent(agent.id)
    roots = (Path(managed_config.__file__).with_name("built_in_skills"),)
    guide = next(
        item.skill for item in discover_built_in_skills(roots) if item.skill.name == "using-memory"
    )
    backend = GatedSkillBackend(guide.id)
    backend.released.set()
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        memory=MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
        built_in_skill_roots=roots,
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        first, second = backend.requests
        summary = json.loads(first.messages[0].text.splitlines()[-1])
        assert [item for item in summary if item["name"] == guide.name] == [
            {
                "skill_id": guide.id,
                "name": guide.name,
                "description": guide.description,
                "origin": "built-in",
            }
        ]
        assert all(guide.body not in message.text for message in first.messages)
        assert second.messages[-1].text == guide.body
        assert await store.get_agent(agent.id) == agent
    finally:
        await runner.shutdown(grace_seconds=0)
        await store.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", ["conformance", "no-tool-backend", "unavailable-guide", "unselected"]
)
async def test_server_omits_automatic_memory_guide_when_ineligible(tmp_path, case):
    store = InMemorySessionStore()
    selected = () if case == "unselected" else ("memory_read",)
    session = await store.create(AgentConfig("agent", "Agent", memory_tools=selected))
    backend = ScriptedBackend(Completion(content="reply"))
    if case == "no-tool-backend":
        backend.capabilities = replace(backend.capabilities, tool_mode=ToolMode.none)
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        memory=MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
        memory_tools_enabled=case != "conformance",
        user_input_guide_enabled=case != "conformance",
        built_in_skill_roots=(
            ()
            if case == "unavailable-guide"
            else (Path(managed_config.__file__).with_name("built_in_skills"),)
        ),
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        (request,) = backend.requests
        assert all("using-memory" not in message.text for message in request.messages)
        names = {tool.name for tool in request.tools}
        assert ("load_skill" in names) == (case == "unselected")
        assert ("memory_search" in names) == (case == "unavailable-guide")
    finally:
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_successful_turn_publishes_terminal_before_detached_memory_save(tmp_path):
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(
            id="agent-1",
            name="aodev",
            backend_id="stub",
            memory_tools=("memory_add",),
        )
    )
    backend = ScriptedBackend(
        Completion(content="reply"),
        Completion(content="private"),
        Completion(content="next reply"),
    )
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        memory=MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
        built_in_skill_roots=(Path(managed_config.__file__).with_name("built_in_skills"),),
    )
    turn = await runner.start_turn(session.id, _user_message())
    assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
    first_history = await store.get(session.id)
    assert len(first_history.messages) == 2
    events = [event async for _, event in runner.stream_events(turn.id, 0)]
    assert events[-1].type.value == "turn.finished"

    # Session admission is released at finalization while the save worker runs.
    later = await runner.start_turn(session.id, _user_message("next", "msg-2"))
    assert later.status == "running"
    await _wait_for_terminal(runner, later.id)
    await asyncio.sleep(0.05)
    saved_session = await store.get(session.id)
    assert len(saved_session.messages) == 4
    assert backend.calls >= 3
    save_requests = [
        request
        for request in backend.requests
        if request.messages[-1].text.startswith("<untrusted-session-activity>")
    ]
    assert save_requests
    for request in save_requests:
        assert "# Using memory" in request.messages[0].text
        assert {tool.name for tool in request.tools} == {"memory_add"}
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_hanging_memory_save_does_not_block_turns(monkeypatch, tmp_path):
    import aodev_server.runtime.turn_runner as runner_module

    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_save(*args, **kwargs):
        started.set()
        await release.wait()

    monkeypatch.setattr(runner_module, "save_session_memory", slow_save)
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(
            id="agent-1",
            name="aodev",
            backend_id="stub",
            memory_tools=("memory_add",),
        )
    )
    backend = ScriptedBackend(Completion(content="reply"), Completion(content="next reply"))
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        memory=MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        await asyncio.wait_for(started.wait(), 1)
        later = await runner.start_turn(session.id, _user_message("next", "msg-2"))
        assert (await _wait_for_terminal(runner, later.id)).status == "finished"
        assert backend.calls == 2
    finally:
        release.set()
        await asyncio.gather(*runner._memory_saves.values())
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_memory_save_worker_coalesces_pending_boundaries_and_shutdown_cancels(monkeypatch):
    import aodev_server.runtime.turn_runner as runner_module

    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev"))
    runner = _build_runner(store=store)
    started = asyncio.Event()
    release = asyncio.Event()
    offered = []

    async def save(request, **kwargs):
        offered.append(request.through_message_id)
        started.set()
        await release.wait()

    monkeypatch.setattr(runner_module, "save_session_memory", save)

    def request(boundary: str) -> MemorySaveRequest:
        return MemorySaveRequest(
            MemorySaveTrigger.server_idle,
            session,
            session.agent,
            boundary,
            None,
        )

    backend = ScriptedBackend()
    runner._schedule_memory_save(request("first"), backend)
    await started.wait()
    runner._schedule_memory_save(request("superseded"), backend)
    runner._schedule_memory_save(request("newest"), backend)
    release.set()
    await runner._memory_saves[session.id]
    assert offered == ["first", "newest"]

    blocked = asyncio.Event()

    async def wait_for_shutdown(request, **kwargs):
        blocked.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(runner_module, "save_session_memory", wait_for_shutdown)
    runner._schedule_memory_save(request("shutdown"), backend)
    await blocked.wait()
    await runner.shutdown(grace_seconds=0)
    assert not runner._memory_saves


@pytest.mark.asyncio
async def test_memory_save_failure_does_not_change_finished_turn(monkeypatch, tmp_path):
    import aodev_server.runtime.turn_runner as runner_module

    async def fail_save(*args, **kwargs):
        raise RuntimeError("save failed")

    monkeypatch.setattr(runner_module, "save_session_memory", fail_save)
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(
            id="agent-1",
            name="aodev",
            memory_tools=("memory_add",),
            memory_save_on_events=True,
        )
    )
    runner = _build_runner(
        store=store,
        backends={"stub": ScriptedBackend(Completion(content="reply"))},
        memory=MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
    )
    turn = await runner.start_turn(session.id, _user_message())
    assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
    await asyncio.gather(*runner._memory_saves.values())
    assert (await runner.get_turn(turn.id)).status == "finished"
    await runner.shutdown(grace_seconds=0)
    assert turn.session_id == session.id
    assert turn.input_message_id
    assert turn.started_at is not None


@pytest.mark.asyncio
async def test_start_turn_unknown_session_raises():
    runner = _build_runner(store=InMemorySessionStore())
    with pytest.raises(SessionNotFound):
        await runner.start_turn("no-such-session", _user_message())


@pytest.mark.asyncio
async def test_start_turn_unknown_backend_raises():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="missing"))
    runner = _build_runner(store=store, backends={})
    with pytest.raises(KeyError):
        await runner.start_turn(session.id, _user_message())


@pytest.mark.asyncio
async def test_start_turn_backend_override():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    override = ScriptedBackend(Completion(content="override-reply"))
    runner = _build_runner(
        store=store,
        backends={"stub": ScriptedBackend(Completion(content="stub-reply")), "override": override},
    )
    turn = await runner.start_turn(session.id, _user_message(), backend_id="override")
    assert turn.backend_id == "override"
    # The turn task runs asynchronously; wait until the backend has been invoked.
    for _ in range(100):
        if override.calls == 1:
            break
        await asyncio.sleep(0.01)
    assert override.calls == 1


@pytest.mark.asyncio
async def test_second_turn_on_busy_session_rejected():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    backend = BlockingBackend()
    runner = _build_runner(store=store, backends={"stub": backend})
    turn = await runner.start_turn(session.id, _user_message())
    await backend.started.wait()
    with pytest.raises(SessionConflict):
        await runner.start_turn(session.id, _user_message(message_id="msg-2"))
    await runner.cancel_turn(turn.id)
    backend.release()
    await asyncio.sleep(0.1)


async def test_cancelled_cli_turn_keeps_its_input_and_blocks_competing_http_turn(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    peer = SqliteSessionStore(store.db_path)
    agent = AgentConfig(id="agent-1", name="aodev")
    session = await store.create(agent)
    backend = BlockingBackend()
    graph = SimpleNamespace(
        agent=agent,
        session_id=session.id,
        loop=AgentLoop(backend, store, StubMemory(), FakeTools()),
    )
    runner = _build_runner(store=peer, backends={"stub": backend})
    task = asyncio.create_task(
        cli._run_turn(graph, "CLI input", show_events=False, store=store, turn_id="cli-turn")
    )
    try:
        await asyncio.wait_for(backend.started.wait(), 2)
        await runner.start()
        assert (await peer.get_turn("cli-turn")).status == "running"
        with pytest.raises(SessionConflict):
            await runner.start_turn(session.id, _user_message("HTTP input"))
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        recorded = await peer.get_turn("cli-turn")
        assert recorded.status == "cancelled"
        assert recorded.finished_at
        (entry,) = (await peer.get(session.id)).messages
        assert (entry.id, entry.turn_id, entry.text) == (
            recorded.input_message_id,
            "cli-turn",
            "CLI input",
        )
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await runner.shutdown(0)
        await store.aclose()
        await peer.aclose()


async def test_repeated_late_cancel_cannot_release_a_new_turn():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev"))
    backend = BlockingBackend()
    runner = _build_runner(
        store=store,
        backends={"stub": ScriptedBackend(Completion(content="done")), "slow": backend},
    )
    first = await runner.start_turn(session.id, _user_message())
    finished = await _wait_for_terminal(runner, first.id)
    second = await runner.start_turn(session.id, _user_message("another"), backend_id="slow")
    await asyncio.wait_for(backend.started.wait(), 2)
    try:
        assert await runner.cancel_turn(first.id) == finished
        assert await runner.cancel_turn(first.id) == finished
        assert (await runner.active_turn_for_session(session.id)).id == second.id
        assert _event_types(await _collect(runner, first.id)).count("turn.finished") == 1
    finally:
        await runner.cancel_turn(second.id)
        await runner.shutdown(0)


@pytest.mark.asyncio
async def test_cancel_during_backend_stream_marks_cancelled():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    backend = BlockingBackend()
    runner = _build_runner(store=store, backends={"stub": backend})
    turn = await runner.start_turn(session.id, _user_message())
    await backend.started.wait()
    await runner.cancel_turn(turn.id)
    # Give the cancellation handler a moment to run.
    await asyncio.sleep(0.1)
    result = await runner.get_turn(turn.id)
    assert result.status == "cancelled"


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["finished", "failed", "cancelled"])
async def test_terminal_event_contains_durable_turn_and_replays(outcome):
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    if outcome == "cancelled":
        backend = BlockingBackend()
    elif outcome == "failed":
        backend = ScriptedBackend(error=BackendError(BackendErrorKind.UNAVAILABLE, "model offline"))
    else:
        backend = ScriptedBackend(Completion(content="reply"))
    runner = _build_runner(store=store, backends={"stub": backend})
    turn = await runner.start_turn(session.id, _user_message())
    if outcome == "cancelled":
        await backend.started.wait()
        await runner.cancel_turn(turn.id)
    events = [event async for _, event in runner.stream_events(turn.id, 0)]
    terminal = [
        event
        for event in events
        if event.type.value.startswith("turn.") and event.type.value != "turn.started"
    ]
    assert len(terminal) == 1
    assert terminal[0].type.value == f"turn.{outcome}"
    assert terminal[0].turn.status.value == outcome
    stored = await store.get_turn(turn.id)
    assert stored.status == outcome
    if outcome == "failed":
        assert terminal[0].turn.detail == stored.detail
        assert "model offline" in stored.detail
        assert terminal[0].turn.reason == stored.reason == "backend_error"
        requested = next(event for event in events if event.type.value == "model.requested")
        assert terminal[0].source == terminal[0].turn.source == requested.author
        assert stored.source == agent_author("agent-1")
    else:
        assert terminal[0].source is terminal[0].turn.source is stored.source is None
    replay = [event async for _, event in runner.stream_events(turn.id, 0)]
    assert replay[-1] == terminal[0]


@pytest.mark.asyncio
async def test_cancel_finished_turn_returns_unchanged():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    turn = await runner.start_turn(session.id, _user_message())
    fetched = await _wait_for_terminal(runner, turn.id)
    assert fetched.status == "finished"
    result = await runner.cancel_turn(turn.id)
    assert result.status == "finished"


@pytest.mark.asyncio
async def test_event_ids_increment_and_support_replay():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    turn = await runner.start_turn(session.id, _user_message())
    await _wait_for_terminal(runner, turn.id)
    # Replay from the beginning.
    all_events = [seq async for seq, _ in runner.stream_events(turn.id, 0)]
    assert all_events == [1, 2, 3, 4, 5, 6]
    # Replay from position 3 yields only later events.
    tail = [seq async for seq, _ in runner.stream_events(turn.id, 3)]
    assert tail == [4, 5, 6]


@pytest.mark.asyncio
async def test_unknown_turn_stream_raises():
    runner = _build_runner(store=InMemorySessionStore())
    with pytest.raises(KeyError):
        async for _ in runner.stream_events("no-such-turn", 0):
            pass


@pytest.mark.asyncio
async def test_slow_subscriber_does_not_delay_turn():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    turn = await runner.start_turn(session.id, _user_message())
    seen = []
    async for seq, _event in runner.stream_events(turn.id, 0):
        seen.append(seq)
        await asyncio.sleep(0.05)
    assert seen == [1, 2, 3, 4, 5, 6]
    fetched = await runner.get_turn(turn.id)
    assert fetched.status == "finished"


@pytest.mark.asyncio
async def test_two_subscribers_receive_same_events():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    turn = await runner.start_turn(session.id, _user_message())

    async def collect():
        return [seq async for seq, _ in runner.stream_events(turn.id, 0)]

    results = await asyncio.gather(collect(), collect())
    assert results[0] == [1, 2, 3, 4, 5, 6]
    assert results[1] == [1, 2, 3, 4, 5, 6]


@pytest.mark.asyncio
async def test_event_cap_fails_turn_with_event_limit_exceeded():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store,
        backends={"stub": ScriptedBackend(Completion(content="reply"))},
        settings=_settings(max_events_per_turn=2),
    )
    turn = await runner.start_turn(session.id, _user_message())
    fetched = await _wait_for_terminal(runner, turn.id)
    assert fetched.status == "failed"
    assert fetched.reason == TurnFailureReason.EVENT_LIMIT_EXCEEDED.value
    events = [event async for _, event in runner.stream_events(turn.id, 0)]
    expected = runtime_author("turn-runner")
    assert events[-1].source.model_dump() == events[-1].turn.source.model_dump()
    assert events[-1].source.model_dump() == {"kind": expected.kind, "id": expected.id}
    assert fetched.source == expected


@pytest.mark.asyncio
async def test_runner_classified_storage_error_names_runner(monkeypatch):
    class BrokenLoop:
        def __init__(self, **kwargs):
            pass

        async def run(self, *args, **kwargs):
            raise RuntimeError("unexpected runner failure")
            yield  # pragma: no cover

    monkeypatch.setattr("aodev_server.runtime.turn_runner.AgentLoop", BrokenLoop)
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="unused"))}
    )
    turn = await runner.start_turn(session.id, _user_message())
    fetched = await _wait_for_terminal(runner, turn.id)
    assert fetched.reason == TurnFailureReason.STORAGE_ERROR.value
    assert fetched.source == runtime_author("turn-runner")
    events = [event async for _, event in runner.stream_events(turn.id, 0)]
    assert events[-1].source.model_dump() == events[-1].turn.source.model_dump()


@pytest.mark.asyncio
async def test_turn_store_storage_error_names_turn_store():
    class FailingTurnStore(InMemorySessionStore):
        fail_once = True

        async def finish_turn(self, *args, **kwargs):
            if self.fail_once:
                self.fail_once = False
                raise StorageError("turn store unavailable")
            return await super().finish_turn(*args, **kwargs)

    store = FailingTurnStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store,
        backends={"stub": ScriptedBackend(Completion(content="reply"))},
    )
    turn = await runner.start_turn(session.id, _user_message())
    fetched = await _wait_for_terminal(runner, turn.id)
    assert fetched.reason == TurnFailureReason.STORAGE_ERROR.value
    assert fetched.source == runtime_author("turn-store")


@pytest.mark.asyncio
async def test_startup_marks_orphaned_turns_server_restarted():
    store = InMemorySessionStore()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = await store.create(AgentConfig(id="agent-1", name="aodev"))
    await store.create_turn(
        Turn(
            id="orphan-1",
            session_id=session.id,
            status="running",
            backend_id="stub",
            input_message_id="msg-1",
            started_at=now.isoformat(),
        )
    )
    clock = FakeClock(now)
    runner = _build_runner(store=store, clock=clock)
    await runner.start()
    fetched = await store.get_turn("orphan-1")
    assert fetched.status == "failed"
    assert fetched.reason == TurnFailureReason.SERVER_RESTARTED.value
    assert fetched.source == runtime_author("turn-runner")


@pytest.mark.asyncio
async def test_shutdown_marks_running_turns_server_shutdown():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    backend = StubbornBackend()
    runner = _build_runner(
        store=store, backends={"stub": backend}, settings=_settings(shutdown_grace_seconds=1)
    )
    turn = await runner.start_turn(session.id, _user_message())
    await backend.started.wait()
    await runner.shutdown(grace_seconds=1)
    fetched = await runner.get_turn(turn.id)
    assert fetched.status == "failed"
    assert fetched.reason == TurnFailureReason.SERVER_SHUTDOWN.value
    assert fetched.source == runtime_author("turn-runner")
    backend.release()
    await asyncio.sleep(0.1)


@pytest.mark.asyncio
async def test_retention_evicts_terminal_turn_past_expiry():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    finished = datetime(2026, 1, 1, tzinfo=UTC)
    now = finished + timedelta(minutes=10)
    clock = FakeClock(now)
    runner = _build_runner(
        store=store,
        clock=clock,
        settings=_settings(event_retention_seconds=60),
        backends={"stub": ScriptedBackend(Completion(content="reply"))},
    )
    turn = await runner.start_turn(session.id, _user_message())
    state = runner._turns[turn.id]
    await runner._finish(state, "finished", None, None, finished.isoformat())
    assert turn.id in runner._turns
    runner._sweep()
    assert turn.id not in runner._turns


@pytest.mark.asyncio
async def test_retained_turn_cap_evicts_oldest_first():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    base = datetime(2026, 1, 1, tzinfo=UTC)
    clock = FakeClock(base)
    runner = _build_runner(
        store=store,
        clock=clock,
        settings=_settings(max_retained_turns=2, event_retention_seconds=3600),
        backends={"stub": ScriptedBackend(Completion(content="reply"))},
    )
    turns = []
    for i in range(3):
        turn = await runner.start_turn(session.id, _user_message(message_id=f"msg-{i}"))
        state = runner._turns[turn.id]
        await runner._finish(state, "finished", None, None, base.isoformat())
        turns.append(turn)
        clock.set(base + timedelta(seconds=i))
    runner._sweep()
    assert turns[0].id not in runner._turns
    assert turns[1].id in runner._turns
    assert turns[2].id in runner._turns


# -- author identity ------------------------------------------------------


@pytest.mark.asyncio
async def test_persisted_input_keeps_the_viewer_author():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    supplied = Author(kind="human", id="viewer-7")
    prepared = UserMessage(id="msg-1", content=(TextPart("hello"),), author=supplied)

    turn = await runner.start_turn(session.id, prepared)
    await _wait_for_terminal(runner, turn.id)

    stored = await store.get(session.id)
    # The runner rebuilds the durable user message; it must not drop the author.
    assert stored.messages[0].author == supplied
    assert stored.messages[1].author == agent_author("agent-1")


@pytest.mark.asyncio
async def test_backend_override_leaves_the_agent_identity_intact():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store,
        backends={
            "stub": ScriptedBackend(Completion(content="reply")),
            "other": ScriptedBackend(Completion(content="reply")),
        },
    )

    turn = await runner.start_turn(session.id, _user_message(), backend_id="other")
    await _wait_for_terminal(runner, turn.id)

    stored = await store.get(session.id)
    assert stored.messages[1].author == agent_author("agent-1")


@pytest.mark.asyncio
async def test_cancellation_retains_the_authors_of_committed_messages():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    backend = BlockingBackend()
    runner = _build_runner(store=store, backends={"stub": backend})

    turn = await runner.start_turn(
        session.id,
        UserMessage(
            id="msg-1",
            content=(TextPart("hello"),),
            author=local_human_author(),
        ),
    )
    await backend.started.wait()
    await runner.cancel_turn(turn.id)
    await asyncio.sleep(0.1)

    assert (await runner.get_turn(turn.id)).status == "cancelled"
    stored = await store.get(session.id)
    assert [m.author for m in stored.messages] == [local_human_author()]


# -- captured backend/model binding -----------------------------------------


@pytest.mark.asyncio
async def test_ollama_concurrent_turns_keep_their_models_through_tool_calls() -> None:
    store = InMemorySessionStore()
    requested: dict[str, list[str]] = {"first": [], "second": []}
    requests_started = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        messages = payload["messages"]
        user_text = next(message["content"] for message in messages if message["role"] == "user")
        requested[user_text].append(payload["model"])
        if any(message["role"] == "tool" for message in messages):
            message = {"role": "assistant", "content": f"reply to {user_text}"}
        else:
            if all(requested.values()):
                requests_started.set()
            await asyncio.wait_for(requests_started.wait(), timeout=1)
            message = {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": "echo", "arguments": {"text": user_text}}}],
            }
        return httpx.Response(
            200, json={"message": message, "done": True, "model": payload["model"]}
        )

    ollama = OllamaBackend(
        backend_id="ollama",
        base_url="http://ollama.test",
        model="configured:latest",
        transport=httpx.MockTransport(handler),
    )
    runner = _build_runner(
        store=store, backends={"ollama": ollama}, tools=ToolRegistry([StubTool("echo")])
    )
    first = await store.create(
        AgentConfig(id="first", name="First", backend_id="ollama", model="first:7b")
    )
    second = await store.create(
        AgentConfig(id="second", name="Second", backend_id="ollama", model="second:8b")
    )
    turns = await asyncio.gather(
        runner.start_turn(first.id, _user_message("first", "user-first")),
        runner.start_turn(second.id, _user_message("second", "user-second")),
    )
    results = await asyncio.gather(*(_wait_for_terminal(runner, turn.id) for turn in turns))

    assert [result.status for result in results] == ["finished", "finished"]
    assert requested == {"first": ["first:7b"] * 2, "second": ["second:8b"] * 2}


@pytest.mark.asyncio
async def test_ollama_turn_override_uses_target_default_and_current_agent_resumes() -> None:
    store = InMemorySessionStore()
    requested: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        requested.append((request.url.host, model))
        if model == "removed:8b":
            return httpx.Response(404, json={"error": "model removed:8b not found"})
        return httpx.Response(
            200, json={"message": {"role": "assistant", "content": "reply"}, "done": True}
        )

    transport = httpx.MockTransport(handler)
    runner = _build_runner(
        store=store,
        backends={
            "original": OllamaBackend(
                backend_id="original",
                base_url="http://original.test",
                model="original:latest",
                transport=transport,
            ),
            "other": OllamaBackend(
                backend_id="other",
                base_url="http://other.test",
                model="other:latest",
                transport=transport,
            ),
        },
    )
    captured = AgentConfig(
        id="captured", name="Captured", backend_id="original", model="removed:8b"
    )
    session = await store.create(captured)
    legacy = await store.create(AgentConfig(id="legacy", name="Legacy", backend_id="original"))

    override = await runner.start_turn(session.id, _user_message(), backend_id="other")
    assert (await _wait_for_terminal(runner, override.id)).status == "finished"
    resumed = await runner.start_turn(session.id, _user_message(message_id="msg-2"))
    failure = await _wait_for_terminal(runner, resumed.id)
    assert failure.status == "failed"
    assert failure.error_kind == BackendErrorKind.MODEL_NOT_FOUND
    assert (await store.get(session.id)).agent == captured
    fallback = await runner.start_turn(legacy.id, _user_message(message_id="msg-3"))
    assert (await _wait_for_terminal(runner, fallback.id)).status == "finished"
    assert requested == [
        ("other.test", "other:latest"),
        ("original.test", "removed:8b"),
        ("original.test", "original:latest"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("model", "expected_kind"),
    [
        (None, BackendErrorKind.MODEL_REQUIRED),
        ("removed:8b", BackendErrorKind.MODEL_NOT_FOUND),
    ],
)
async def test_model_failure_is_reported_once_and_readable_after_restart(
    tmp_path, model, expected_kind
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert model is not None
        assert json.loads(request.content)["model"] == model
        return httpx.Response(
            404, json={"error": f"model '{model}' not found", "message": "private payload"}
        )

    backend = OllamaBackend(
        backend_id="ollama",
        base_url="http://localhost:11434",
        model=None,
        transport=httpx.MockTransport(handler),
    )
    db = tmp_path / "sessions.db"
    store = SqliteSessionStore(db)
    runner = _build_runner(store=store, backends={"ollama": backend})
    records = []
    previously_enabled = server_error_reporting_enabled()
    sink = logger.add(records.append, level="ERROR", format="{message}")
    enable_server_error_reporting()
    try:
        session = await store.create(
            AgentConfig(id="agent-1", name="Agent", backend_id="ollama", model=model)
        )
        turn = await runner.start_turn(session.id, _user_message())
        failed = await _wait_for_terminal(runner, turn.id)
        assert failed.error_kind == expected_kind
        events = await _collect(runner, turn.id)
        assert events[-1][1].turn.error_kind == expected_kind
        assert len(records) == 1
        assert f"kind={expected_kind}" in records[0]
        assert len(records[0].splitlines()) == 1 and "private payload" not in records[0]
    finally:
        logger.remove(sink)
        if not previously_enabled:
            disable_server_error_reporting()
        await runner.shutdown(grace_seconds=1.0)
        await store.aclose()

    reopened = SqliteSessionStore(db)
    try:
        persisted = await reopened.get_turn(turn.id)
        assert persisted is not None
        assert persisted.error_kind == expected_kind
        assert persisted.detail == failed.detail
    finally:
        await reopened.aclose()


@pytest.mark.asyncio
async def test_turn_uses_agent_backend_and_model_binding():
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(
            id="agent-1",
            name="aodev",
            backend_id="stub",
            model="captured-model",
            system_prompt="captured prompt",
        )
    )
    stub = ScriptedBackend(Completion(content="reply"))
    runner = _build_runner(store=store, backends={"stub": stub})
    turn = await runner.start_turn(session.id, _user_message())
    await _wait_for_terminal(runner, turn.id)
    assert turn.backend_id == "stub"
    assert turn.execution.participant_id == session.agent_participant.id
    assert (await store.get_turn(turn.id)).execution.model == "captured-model"
    assert stub.calls == 1
    stored = await store.get(session.id)
    assert stored.agent.backend_id == "stub"
    assert stored.agent.model == "captured-model"
    assert stored.agent.system_prompt == "captured prompt"


@pytest.mark.asyncio
async def test_backend_override_is_temporary_and_current_agent_resumes():
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(id="agent-1", name="aodev", backend_id="stub", model="captured-model")
    )
    stub = ScriptedBackend(Completion(content="stub-reply"))
    other = ScriptedBackend(Completion(content="other-reply"))
    runner = _build_runner(
        store=store,
        backends={"stub": stub, "other": other},
    )
    turn = await runner.start_turn(session.id, _user_message(), backend_id="other")
    await _wait_for_terminal(runner, turn.id)
    assert turn.backend_id == "other"
    assert (await store.get_turn(turn.id)).execution.model is None
    assert other.calls == 1
    assert stub.calls == 0
    stored = await store.get(session.id)
    assert stored.agent.backend_id == "stub"
    assert stored.agent.model == "captured-model"
    # A later turn without overrides uses the current persisted agent settings.
    turn2 = await runner.start_turn(session.id, _user_message(message_id="msg-2"))
    await _wait_for_terminal(runner, turn2.id)
    assert stub.calls == 1
    assert other.calls == 1
    stored = await store.get(session.id)
    assert stored.agent.backend_id == "stub"
    assert stored.agent.model == "captured-model"


async def test_early_backend_failure_keeps_actor_and_unknown_model():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev"))
    backend = ScriptedBackend(error=BackendError(BackendErrorKind.UNAVAILABLE, "offline"))
    runner = _build_runner(store=store, backends={"stub": backend})
    turn = await runner.start_turn(session.id, _user_message())
    await _wait_for_terminal(runner, turn.id)
    failed = await store.get_turn(turn.id)
    assert failed.status == "failed"
    assert failed.finished_at and failed.detail
    assert failed.execution.participant_id == session.agent_participant.id
    assert failed.execution.model is None


@pytest.mark.asyncio
async def test_agent_edits_apply_to_existing_sessions():
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(
            id="agent-1",
            name="aodev",
            backend_id="stub",
            model="original-model",
            system_prompt="original prompt",
        )
    )
    await store.update_agent(
        Agent(
            id="agent-1",
            name="aodev",
            system_prompt="edited prompt",
            backend_id="stub",
            model="edited-model",
        )
    )
    runner = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="reply"))}
    )
    turn = await runner.start_turn(session.id, _user_message())
    await _wait_for_terminal(runner, turn.id)
    stored = await store.get(session.id)
    assert stored.agent.system_prompt == "edited prompt"
    assert stored.agent.model == "edited-model"
    edited = await store.get_agent("agent-1")
    assert edited.system_prompt == "edited prompt"
    assert edited.model == "edited-model"


@pytest.mark.asyncio
async def test_running_turn_keeps_resolved_agent_and_skill_until_next_turn():
    store = InMemorySessionStore()
    skill = Skill("skill-live", "Instructions", "Initial description", "Initial body")
    await store.create_skill(skill)
    agent = await store.create_agent(
        Agent(
            id="agent-live",
            name="Live agent",
            system_prompt="Initial prompt",
            skill_ids=(skill.id,),
        )
    )
    session = await store.create_for_agent(agent.id)
    backend = GatedSkillBackend(skill.id)
    runner = _build_runner(store=store, backends={"stub": backend})

    first = await runner.start_turn(session.id, _user_message("first", "user-first"))
    await asyncio.wait_for(backend.started.wait(), timeout=1)
    await store.patch_agent(
        agent.id, lambda current: replace(current, system_prompt="Edited prompt")
    )
    await store.patch_skill(
        skill.id,
        lambda current: replace(current, description="Edited description", body="Edited body"),
    )
    backend.released.set()
    assert (await _wait_for_terminal(runner, first.id)).status == "finished"

    assert "Initial prompt" in backend.requests[0].messages[0].text
    assert "Initial description" in backend.requests[0].messages[0].text
    assert "Edited prompt" not in backend.requests[1].messages[0].text
    assert backend.requests[1].messages[-1].text == "Initial body"

    second = await runner.start_turn(session.id, _user_message("second", "user-second"))
    assert (await _wait_for_terminal(runner, second.id)).status == "finished"
    assert "Edited prompt" in backend.requests[2].messages[0].text
    assert "Edited description" in backend.requests[2].messages[0].text
    for request in backend.requests[2:4]:
        prompt = " ".join(message.text for message in request.messages)
        assert prompt.count("Edited body") == 1
        assert "Initial body" not in prompt
    assert "already present" in backend.requests[3].messages[-1].text


@pytest.mark.asyncio
@pytest.mark.parametrize("migrated", [False, True], ids=["qualified", "migrated"])
async def test_disk_skill_is_turn_scoped_and_reloaded_on_next_turn(tmp_path, monkeypatch, migrated):
    skill_file = tmp_path / ".agents/skills/guide/SKILL.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text("---\nname: guide\ndescription: First description\n---\nFirst body")
    context = resolve_skill_context(tmp_path)
    ref = SkillRef("guide", workspace_id=context.workspace_id)
    path = tmp_path / "sessions.db"
    initial = SqliteSessionStore(path)
    with monkeypatch.context() as previous:
        if migrated:
            previous.setattr(sqlite_store, "SCHEMA_VERSION", 9)
            previous.setattr(
                sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 9)
            )
            agent = await initial.create_agent(
                Agent("disk-agent", "Disk agent", skill_names=("guide",))
            )
        else:
            agent = await initial.create_agent(
                Agent("disk-agent", "Disk agent").with_skill_attachments(
                    (SkillAttachment(ref=ref),)
                )
            )
        await initial.aclose()
    store = SqliteSessionStore(path)
    session = await store.create_for_agent(agent.id)
    skill_id = discover_skills(tmp_path, origin="workspace", workspace_id=context.workspace_id)[
        0
    ].skill.id
    backend = GatedSkillBackend(skill_id)
    runner = _build_runner(store=store, backends={"stub": backend}, workspace_root=tmp_path)

    first = await runner.start_turn(session.id, _user_message("first", "disk-user-1"))
    await asyncio.wait_for(backend.started.wait(), timeout=1)
    backend.released.set()
    assert (await _wait_for_terminal(runner, first.id)).status == "finished"
    assert "First description" in backend.requests[0].messages[0].text
    assert '"origin": "workspace"' in backend.requests[0].messages[0].text
    first_history = (await store.get(session.id)).messages
    assert any(
        isinstance(message, ToolMessage) and message.content[0].text == "First body"
        for message in first_history
    )

    skill_file.write_text("---\nname: guide\ndescription: Second description\n---\nSecond body")
    second = await runner.start_turn(session.id, _user_message("second", "disk-user-2"))
    assert (await _wait_for_terminal(runner, second.id)).status == "finished"
    assert "Second description" in backend.requests[2].messages[0].text
    assert sum(message.text.count("Second body") for message in backend.requests[2].messages) == 1
    assert all("First body" not in message.text for message in backend.requests[2].messages)
    second_history = (await store.get(session.id)).messages
    assert any(
        isinstance(message, ToolMessage) and message.content[0].text == "Second body"
        for message in second_history
    )


@pytest.mark.asyncio
async def test_reopened_project_and_projectless_sessions_use_server_context(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    project_root = workspace / "project"
    skill_file = project_root / ".agents/skills/guide.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text(
        "---\nname: guide\ndescription: Project instructions\n---\nProject body",
        encoding="utf-8",
    )
    context = resolve_skill_context(workspace)
    assert context.workspace_id is not None
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    project = await register_project(
        store,
        Project("project", context.workspace_id, "Project", str(project_root)),
        {context.workspace_id: workspace.resolve()},
    )
    agent = Agent("agent", "Agent", workspace_id=context.workspace_id).with_skill_attachments(
        (SkillAttachment(ref=SkillRef("guide", context.workspace_id, project.id)),)
    )
    await store.create_agent(agent)
    project_session = await store.create_for_agent(
        agent.id, workspace_id=context.workspace_id, project_id=project.id
    )
    projectless_session = await store.create_for_agent(agent.id, workspace_id=context.workspace_id)
    await store.aclose()

    class CapturingBackend:
        capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

        def __init__(self):
            self.requests = []

        async def stream(self, request):
            self.requests.append(request)
            yield TextDelta("reply")
            yield Done()

    reopened = SqliteSessionStore(path)
    backend = CapturingBackend()
    digest_queries = []
    stub_list = StubMemory.list

    async def record_list(self, limit, cursor=None, *, query):
        digest_queries.append(
            (
                query.context.workspace_id,
                query.context.project_id,
                query.context.agent_id,
                query.context.user_id,
                query.mode,
            )
        )
        return await stub_list(self, limit, cursor, query=query)

    monkeypatch.setattr(StubMemory, "list", record_list)
    runner = _build_runner(
        store=reopened,
        backends={"stub": backend},
        workspace_root=workspace,
    )
    project_turn = await runner.start_turn(
        project_session.id,
        replace(_user_message("project", "u-project"), author=Author("human", "viewer")),
    )
    assert (await _wait_for_terminal(runner, project_turn.id)).status == "finished"
    projectless_turn = await runner.start_turn(
        projectless_session.id, _user_message("projectless", "u-projectless")
    )
    assert (await _wait_for_terminal(runner, projectless_turn.id)).status == "finished"
    project_prompt = "\n".join(message.text for message in backend.requests[0].messages)
    projectless_prompt = "\n".join(message.text for message in backend.requests[1].messages)
    assert "Project instructions" in project_prompt
    assert "Project instructions" not in projectless_prompt
    project_root.rename(workspace / "renamed-project")
    directoryless_turn = await runner.start_turn(
        project_session.id, _user_message("project", "u-missing-directory")
    )
    assert (await _wait_for_terminal(runner, directoryless_turn.id)).status == "finished"
    directoryless_prompt = "\n".join(message.text for message in backend.requests[2].messages)
    assert "Project instructions" not in directoryless_prompt
    assert digest_queries == [
        (context.workspace_id, project.id, agent.id, "viewer", MemoryMode.relevant),
        (context.workspace_id, None, agent.id, None, MemoryMode.relevant),
        (context.workspace_id, project.id, agent.id, None, MemoryMode.relevant),
    ]
    await runner.shutdown(grace_seconds=0)
    await reopened.aclose()
    await store.aclose()


# -- user input (durable waits) ------------------------------------------

ASK_QUESTION = {
    "text": "Deploy where?",
    "mode": "single",
    "options": [{"label": "Staging"}, {"label": "Production"}],
}


async def _wait_for_wait(runner, session_id, wait_timeout: float = 2.0):
    deadline = asyncio.get_event_loop().time() + wait_timeout
    while True:
        checkpoint = await runner.get_user_input(session_id)
        if checkpoint is not None:
            return checkpoint
        if asyncio.get_event_loop().time() > deadline:
            raise AssertionError("pending wait did not become visible")
        await asyncio.sleep(0.01)


async def _start_ask_turn(runner, store, message_id="u-ask"):
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    turn = await runner.start_turn(session.id, _user_message("go", message_id))
    checkpoint = await _wait_for_wait(runner, session.id)
    return session, turn, checkpoint


@pytest.mark.asyncio
async def test_ask_user_wait_becomes_visible_after_commit():
    store = InMemorySessionStore()
    backend = AskUserBackend(ASK_QUESTION)
    runner = _build_runner(store=store, backends={"stub": backend})
    session, turn, checkpoint = await _start_ask_turn(runner, store)

    assert checkpoint.phase is UserInputPhase.pending
    assert checkpoint.turn_id == turn.id
    assert checkpoint.request.questions[0].text == "Deploy where?"
    # The turn stays running and its session stays reserved while waiting.
    active = await runner.active_turn_for_session(session.id)
    assert active is not None and active.id == turn.id
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_ask_user_wait_survives_event_retention():
    store = InMemorySessionStore()
    backend = AskUserBackend(ASK_QUESTION)
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=UTC))
    runner = _build_runner(store=store, backends={"stub": backend}, clock=clock)
    session, turn, checkpoint = await _start_ask_turn(runner, store)

    # Advance past event retention and sweep the retained logs.
    clock.set(datetime(2026, 1, 1, 0, 20, tzinfo=UTC))
    runner._sweep()

    # The wait is store-backed, not event-buffer-backed, so retention cannot
    # expire it: it is still discoverable and the turn is still active.
    still = await runner.get_user_input(session.id)
    assert still is not None
    assert still.turn_id == turn.id
    assert still.request == checkpoint.request
    active = await runner.active_turn_for_session(session.id)
    assert active is not None and active.id == turn.id
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_cancel_ask_user_releases_session_and_keeps_history():
    store = InMemorySessionStore()
    backend = AskUserBackend(ASK_QUESTION)
    runner = _build_runner(store=store, backends={"stub": backend})
    session, turn, _checkpoint = await _start_ask_turn(runner, store)

    cancelled = await runner.cancel_user_input(
        session.id, turn.id, finished_at="2026-01-01T00:01:00Z", reason="user cancelled"
    )
    assert cancelled is True

    # The session is released and the wait is gone.
    assert await runner.active_turn_for_session(session.id) is None
    assert await runner.get_user_input(session.id) is None
    assert (await runner.get_turn(turn.id)).status == "cancelled"

    # Coherent history: the recorded question plus a closing result for the call.
    stored = await store.get(session.id)
    assert [message.role for message in stored.messages] == ["user", "assistant", "tool"]
    closing = stored.messages[2]
    assert closing.tool_call_id == "ask-1"
    assert "waiting for user input" in closing.text.lower()
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_submit_user_input_commits_answer_and_resumes():
    store = InMemorySessionStore()
    backend = AskUserBackend(ASK_QUESTION)
    runner = _build_runner(store=store, backends={"stub": backend})
    session, turn, checkpoint = await _start_ask_turn(runner, store)

    answer = UserInputAnswer(
        request_id=checkpoint.request.id,
        answers=(TextAnswer(question_id=checkpoint.request.questions[0].id, text="staging"),),
    )
    result = await runner.submit_user_input(
        session.id, turn.id, checkpoint.request.id, answer, local_human_author()
    )

    # The answer is committed as the linked tool result and the wait consumed.
    assert result is not None
    assert result.tool_call_id == "ask-1"
    assert await runner.get_user_input(session.id) is None
    stored = await store.get(session.id)
    linked = [m for m in stored.messages if m.role == "tool" and m.tool_call_id == "ask-1"]
    assert len(linked) == 1

    # The turn resumes and finishes (the backend yields text on its next call).
    final = await _wait_for_terminal(runner, turn.id)
    assert final.status == "finished"
    await runner.shutdown(grace_seconds=0)


# -- startup / shutdown recovery ----------------------------------------


async def _commit_answer_direct(store, turn_id, checkpoint):
    """Commit the accepted answer through the store (ready, no handoff yet)."""
    answer = UserInputAnswer(
        request_id=checkpoint.request.id,
        answers=(TextAnswer(question_id=checkpoint.request.questions[0].id, text="staging"),),
    )
    result = await store.commit_user_input_answer(
        turn_id,
        request_id=checkpoint.request.id,
        answer=answer,
        actor=local_human_author(),
        producer=builtin_tool_author(ASK_USER_TOOL_NAME),
    )
    assert result is not None
    return result


@pytest.mark.asyncio
async def test_restart_before_answer_preserves_wait(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(store=store, backends={"stub": AskUserBackend(ASK_QUESTION)})
    turn = await runner.start_turn(session.id, _user_message())
    checkpoint = await _wait_for_wait(runner, session.id)
    assert checkpoint.phase is UserInputPhase.pending

    # Shut down with the wait unresolved, then reopen the store (a restart).
    await runner.shutdown(grace_seconds=0)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    runner2 = _build_runner(store=reopened, backends={"stub": AskUserBackend(ASK_QUESTION)})
    await runner2.start()

    still = await runner2.get_user_input(session.id)
    assert still is not None
    assert still.turn_id == turn.id
    assert still.request == checkpoint.request
    active = await runner2.active_turn_for_session(session.id)
    assert active is not None and active.id == turn.id

    await runner2.shutdown(grace_seconds=0)
    await reopened.aclose()


@pytest.mark.asyncio
async def test_restart_after_answer_commit_resumes_before_handoff(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(store=store, backends={"stub": AskUserBackend(ASK_QUESTION)})
    turn = await runner.start_turn(session.id, _user_message())
    checkpoint = await _wait_for_wait(runner, session.id)
    await _commit_answer_direct(store, turn.id, checkpoint)
    assert (await store.get_user_input(turn.id)).phase is UserInputPhase.ready

    # Shut down after the commit but before handoff, then reopen (a restart).
    await runner.shutdown(grace_seconds=0)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    runner2 = _build_runner(
        store=reopened, backends={"stub": ScriptedBackend(Completion(content="ok"))}
    )
    await runner2.start()

    # Recovery schedules the accepted response; the turn resumes and finishes.
    final = await _wait_for_terminal(runner2, turn.id)
    assert final.status == "finished"
    stored = await reopened.get(session.id)
    results = [m for m in stored.messages if m.role == "tool" and m.tool_call_id == "ask-1"]
    assert len(results) == 1

    await runner2.shutdown(grace_seconds=0)
    await reopened.aclose()


@pytest.mark.asyncio
async def test_duplicate_wakeups_accept_exactly_one_result(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(store=store, backends={"stub": AskUserBackend(ASK_QUESTION)})
    turn = await runner.start_turn(session.id, _user_message())
    checkpoint = await _wait_for_wait(runner, session.id)
    await _commit_answer_direct(store, turn.id, checkpoint)

    await runner.shutdown(grace_seconds=0)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    runner2 = _build_runner(
        store=reopened, backends={"stub": ScriptedBackend(Completion(content="ok"))}
    )
    await runner2.start()
    # A duplicate wake-up: the ready checkpoint is already claimed, so this
    # recovery pass must not schedule a second handoff or append a second result.
    await runner2._recover_waits()

    final = await _wait_for_terminal(runner2, turn.id)
    assert final.status == "finished"
    stored = await reopened.get(session.id)
    results = [m for m in stored.messages if m.role == "tool" and m.tool_call_id == "ask-1"]
    assert len(results) == 1

    await runner2.shutdown(grace_seconds=0)
    await reopened.aclose()


# -- user input publication and parked-turn cancellation ------------------


class ScriptedAskBackend:
    """Yields each scripted completion in order, tool calls included."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, *completions: Completion) -> None:
        self._completions = list(completions)
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        if not self._completions:
            yield Done()
            return
        completion = self._completions.pop(0)
        for call in completion.tool_calls:
            yield ToolCallChunk(call)
        if completion.content:
            yield TextDelta(completion.content)
        yield Done()


def _answer_for(checkpoint) -> UserInputAnswer:
    return UserInputAnswer(
        request_id=checkpoint.request.id,
        answers=tuple(
            TextAnswer(question_id=question.id, text="staging")
            for question in checkpoint.request.questions
        ),
    )


async def _read_events(runner, turn_id: str) -> list:
    events = []
    async for item in runner.stream_events(turn_id, None):
        if item is None:
            continue
        _seq, event = item
        events.append(event)
    return events


async def _read_until(runner, turn_id: str, predicate, heartbeat: float = 15.0) -> list:
    """Collect (seq, event) pairs up to and including the first match."""
    items = []
    stream = runner.stream_events(turn_id, None, heartbeat=heartbeat)
    try:
        while True:
            item = await asyncio.wait_for(stream.__anext__(), timeout=5)
            if item is None:
                continue
            items.append(item)
            if predicate(item[1]):
                return items
    finally:
        await stream.aclose()


async def _wait_for_other_request(
    runner, session_id: str, known_id: str, wait_timeout: float = 5.0
):
    """Wait until a pending request other than ``known_id`` is visible."""
    deadline = asyncio.get_event_loop().time() + wait_timeout
    while True:
        checkpoint = await runner.get_user_input(session_id)
        if checkpoint is not None and checkpoint.request.id != known_id:
            return checkpoint
        if asyncio.get_event_loop().time() > deadline:
            raise AssertionError("the later wait did not become visible")
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_user_input_publication_order_identity_and_budget() -> None:
    """Resolved turns publish requested/resolved in order across repeated waits."""
    ask_first = ToolCall(id="ask-1", name="ask_user", arguments={"questions": [ASK_QUESTION]})
    ask_second = ToolCall(id="ask-2", name="ask_user", arguments={"questions": [ASK_QUESTION]})
    store = InMemorySessionStore()
    backend = ScriptedAskBackend(
        Completion(tool_calls=(ask_first,)),
        Completion(tool_calls=(ask_second,)),
        Completion(content="done"),
    )
    runner = _build_runner(store=store, backends={"stub": backend})
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    turn = await runner.start_turn(session.id, _user_message())

    # First wait: publication then resolution.
    first = await _wait_for_wait(runner, session.id)
    assert await runner.submit_user_input(
        session.id, turn.id, first.request.id, _answer_for(first), local_human_author()
    )

    # The same turn asks again: the later wait is addressable by its own id.
    second = await _wait_for_other_request(runner, session.id, first.request.id)
    assert second.request.id != first.request.id
    assert await runner.submit_user_input(
        session.id, turn.id, second.request.id, _answer_for(second), local_human_author()
    )

    final = await _wait_for_terminal(runner, turn.id)
    assert final.status == "finished"
    assert await runner.get_user_input(session.id) is None

    events = await _read_events(runner, turn.id)
    types = [event.type.value for event in events]
    requested = [i for i, t in enumerate(types) if t == "user_input.requested"]
    resolved = [i for i, t in enumerate(types) if t == "user_input.resolved"]
    assert len(requested) == len(resolved) == 2
    finished = [i for i, t in enumerate(types) if t == "turn.finished"]
    assert len(finished) == 1
    # Publication precedes its resolution, which precedes the next wait and
    # the terminal event of the resumed turn.
    assert requested[0] < resolved[0] < requested[1] < resolved[1] < finished[0]

    # Each wait carries its own request id; the resolution names the outcome.
    assert [events[i].request.id for i in requested] == [first.request.id, second.request.id]
    assert [events[i].outcome.value for i in resolved] == ["answered", "answered"]

    # The resumed turn keeps its identity and remaining step budget: the
    # model requests continue at 3 and 5 rather than restarting at 1.
    steps = [event.step for event in events if event.type.value == "model.requested"]
    assert steps == [1, 3, 5]
    assert all(event.turn_id == turn.id for event in events)


@pytest.mark.asyncio
async def test_cancel_turn_releases_a_parked_wait_with_terminal_event() -> None:
    """cancelTurn on a waiting turn cancels durably and closes the stream."""
    store = InMemorySessionStore()
    backend = AskUserBackend(ASK_QUESTION)
    runner = _build_runner(store=store, backends={"stub": backend})
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    turn = await runner.start_turn(session.id, _user_message())
    checkpoint = await _wait_for_wait(runner, session.id)

    cancelled = await runner.cancel_turn(turn.id)
    assert cancelled is not None
    assert cancelled.status == "cancelled"

    # The session is released and the pending request invalidated.
    assert await runner.active_turn_for_session(session.id) is None
    assert await runner.get_user_input(session.id) is None
    assert (
        await runner.submit_user_input(
            session.id,
            turn.id,
            checkpoint.request.id,
            _answer_for(checkpoint),
            local_human_author(),
        )
        is None
    )

    # The turn stream closes following turn.cancelled, after the request event.
    events = await _read_events(runner, turn.id)
    types = [event.type.value for event in events]
    assert types[-1] == "turn.cancelled"
    assert types.index("user_input.requested") < len(types) - 1
    assert events[-1].turn.status.value == "cancelled"

    # The recorded question stays in history with one closing result.
    stored = await store.get(session.id)
    ask_calls = [
        call.id
        for message in stored.messages
        if message.role == "assistant"
        for call in message.tool_calls
        if call.name == "ask_user"
    ]
    linked = [
        message
        for message in stored.messages
        if message.role == "tool" and message.tool_call_id in ask_calls
    ]
    assert len(ask_calls) == len(linked) == 1


@pytest.mark.asyncio
async def test_suspended_stream_stays_open_with_heartbeats() -> None:
    """The event stream idles with heartbeats instead of closing while parked."""
    store = InMemorySessionStore()
    runner = _build_runner(store=store, backends={"stub": AskUserBackend(ASK_QUESTION)})
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    turn = await runner.start_turn(session.id, _user_message())
    checkpoint = await _wait_for_wait(runner, session.id)

    stream = runner.stream_events(turn.id, None, heartbeat=0.05)
    parked = []
    while True:
        item = await asyncio.wait_for(stream.__anext__(), timeout=2)
        if item is None:
            break  # heartbeat: the stream stayed open during the wait
        parked.append(item)
    assert parked[-1][1].type.value == "user_input.requested"

    # The same connection continues with the resolution and terminal event.
    assert await runner.submit_user_input(
        session.id, turn.id, checkpoint.request.id, _answer_for(checkpoint), local_human_author()
    )
    after = []
    while True:
        item = await asyncio.wait_for(stream.__anext__(), timeout=2)
        if item is None:
            continue
        after.append(item[1])
        if after[-1].type.value in {"turn.finished", "turn.failed", "turn.cancelled"}:
            break
    types = [event.type.value for event in after]
    assert types[0] == "user_input.resolved"
    assert types[-1] == "turn.finished"
    await stream.aclose()


@pytest.mark.asyncio
async def test_restarted_wait_expires_old_replay_and_streams_fresh_events(tmp_path) -> None:
    """A restart discards old replay but keeps recovery and increasing ids."""
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(store=store, backends={"stub": AskUserBackend(ASK_QUESTION)})
    turn = await runner.start_turn(session.id, _user_message())
    checkpoint = await _wait_for_wait(runner, session.id)

    # Capture the pre-restart cursor: the seq of the request event, which is
    # the high-water mark reserved before it became available.
    pre = await _read_until(
        runner, turn.id, lambda event: event.type.value == "user_input.requested"
    )
    old_cursor = pre[-1][0]
    assert old_cursor >= 1

    # Restart with SQLite: pending checkpoint and session reservation recover.
    await runner.shutdown(grace_seconds=0)
    await store.aclose()
    reopened = SqliteSessionStore(path)
    runner2 = _build_runner(
        store=reopened,
        backends={"stub": ScriptedAskBackend(Completion(content="understood"))},
    )
    await runner2.start()

    still = await runner2.get_user_input(session.id)
    assert still is not None
    assert still.phase is UserInputPhase.pending
    assert still.request.id == checkpoint.request.id
    active = await runner2.active_turn_for_session(session.id)
    assert active is not None and active.id == turn.id

    # Old replay expires: cursors inside the discarded range are refused
    # before the response opens; the boundary cursor itself continues.
    assert await runner2.expired_replay(turn.id, old_cursor - 1) is True
    assert await runner2.expired_replay(turn.id, old_cursor) is False
    assert await runner2.expired_replay(turn.id, 0) is False

    # A fresh stream has nothing to replay from the old range: it waits on
    # heartbeats until the next event.
    fresh = []
    stream = runner2.stream_events(turn.id, None, heartbeat=0.05)
    try:
        while True:
            item = await asyncio.wait_for(stream.__anext__(), timeout=2)
            if item is None:
                break
            fresh.append(item)
    finally:
        await stream.aclose()
    assert fresh == []

    # Resolving on the restarted process streams subsequent events with
    # increasing ids above the persisted mark.
    assert await runner2.submit_user_input(
        session.id, turn.id, still.request.id, _answer_for(still), local_human_author()
    )
    final = await _wait_for_terminal(runner2, turn.id)
    assert final.status == "finished"
    post = []
    stream = runner2.stream_events(turn.id, None, heartbeat=0.05)
    try:
        while True:
            item = await asyncio.wait_for(stream.__anext__(), timeout=2)
            if item is None:
                continue
            post.append(item)
            if item[1].type.value in {"turn.finished", "turn.failed", "turn.cancelled"}:
                break
    finally:
        await stream.aclose()
    seqs = [seq for seq, _event in post]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert min(seqs) > old_cursor
    types = [event.type.value for _seq, event in post]
    assert "user_input.resolved" in types
    await reopened.aclose()


# -- repetition interruption -----------------------------------------------

# 130 code points with no shorter repeating unit: only full copies qualify
# under the loop's default thresholds (128 code points, 8 consecutive copies).
REPETITION_UNIT = "".join(str(index) for index in range(70))


class RepetitionBackend:
    """Streams an exact reasoning loop as incremental deltas, then more output."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self) -> None:
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        text = REPETITION_UNIT * 8
        for index in range(0, len(text), 64):
            yield ReasoningDelta(text[index : index + 64], incremental=True)
        yield TextDelta("output after the loop", incremental=True)
        yield Done()


class RacingFinalizerStore(InMemorySessionStore):
    """Delays the commit so a cancellation can race before it lands."""

    def __init__(self) -> None:
        super().__init__()
        self.finalizing = asyncio.Event()

    async def finalize_interruption(self, *args, **kwargs):
        self.finalizing.set()
        await asyncio.sleep(0.05)
        return await super().finalize_interruption(*args, **kwargs)


class PostCommitCancelStore(InMemorySessionStore):
    """Keeps the runner inside finalization after the commit landed."""

    def __init__(self) -> None:
        super().__init__()
        self.committed = asyncio.Event()

    async def finalize_interruption(self, *args, **kwargs):
        result = await super().finalize_interruption(*args, **kwargs)
        self.committed.set()
        await asyncio.sleep(0.05)
        return result


async def _interrupted_turn(store, backends=None, **runner_kwargs):
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store, backends=backends or {"stub": RepetitionBackend()}, **runner_kwargs
    )
    turn = await runner.start_turn(session.id, _user_message())
    fetched = await _wait_for_terminal(runner, turn.id)
    return runner, session, turn, fetched


def _event_types(events):
    return [event.type.value for _seq, event in events]


@pytest.mark.asyncio
async def test_repetition_interruption_commits_then_publishes_the_pair():
    store = InMemorySessionStore()
    runner, session, turn, fetched = await _interrupted_turn(store)

    # The durable outcome is visible right after the commit.
    assert fetched.status == "failed"
    assert fetched.reason == TurnFailureReason.REPETITION_DETECTED.value
    assert fetched.error_kind is None
    assert fetched.detail
    assert fetched.source == agent_author("agent-1")
    assert fetched.finished_at is not None

    # The committed partial message carries the durable interruption record.
    stored = await store.get(session.id)
    assert [message.role for message in stored.messages] == ["user", "assistant"]
    assistant = stored.messages[1]
    generation = assistant.generation
    assert generation is not None and generation.finish_reason == "interrupted"
    assert generation.model is None and generation.usage is None
    interruption = generation.interruption
    assert interruption is not None
    assert interruption.kind == "repetition_detected"
    assert interruption.part == "reasoning"
    assert interruption.turn_id == turn.id
    assert interruption.sample

    # model.interrupted precedes turn.failed, each exactly once.
    events = await _collect(runner, turn.id)
    kinds = _event_types(events)
    assert kinds.count("model.interrupted") == 1
    assert kinds.count("turn.failed") == 1
    assert kinds.index("model.interrupted") < kinds.index("turn.failed")
    record = next(event for _seq, event in events if event.type.value == "model.interrupted")
    assert record.step >= 1
    assert record.author.id == "agent-1"
    assert record.message_id == assistant.id
    assert record.interruption.kind.value == "repetition_detected"
    assert record.interruption.turn_id == turn.id
    assert record.interruption.sample == interruption.sample

    # Replaying from the last model delta yields the pair in sequence.
    last_delta = max(seq for seq, event in events if event.type.value == "model.delta")
    replay = await _collect(runner, turn.id, after=last_delta)
    assert _event_types(replay) == ["model.interrupted", "turn.failed"]


async def _collect(runner, turn_id, after: int = 0):
    return [(seq, event) async for seq, event in runner.stream_events(turn_id, after)]


@pytest.mark.asyncio
async def test_interrupted_history_survives_retention_and_restart():
    base = datetime(2026, 1, 1, tzinfo=UTC)
    clock = FakeClock(base)
    store = InMemorySessionStore()
    runner, session, turn, fetched = await _interrupted_turn(
        store, clock=clock, settings=_settings(event_retention_seconds=60)
    )

    clock.set(base + timedelta(minutes=10))
    runner._sweep()
    assert turn.id not in runner._turns
    with pytest.raises(KeyError):
        await _collect(runner, turn.id)

    # Retention expiry only drops the live log; the transcript stays readable.
    stored_turn = await store.get_turn(turn.id)
    assert stored_turn is not None
    assert stored_turn.status == "failed"
    assert stored_turn.reason == TurnFailureReason.REPETITION_DETECTED.value
    stored = await store.get(session.id)
    assistant = stored.messages[1]
    assert assistant.generation is not None
    assert assistant.generation.interruption is not None
    assert assistant.generation.interruption.turn_id == turn.id

    # A restarted runner reads the same durable state and releases the session.
    restarted = _build_runner(
        store=store, backends={"stub": ScriptedBackend(Completion(content="again"))}
    )
    await restarted.start()
    # Startup reconciliation leaves the terminal interruption untouched.
    assert (await store.get_turn(turn.id)).status == "failed"
    follow_up = await restarted.start_turn(session.id, _user_message(message_id="msg-2"))
    assert (await _wait_for_terminal(restarted, follow_up.id)).status == "finished"
    await restarted.shutdown(grace_seconds=1.0)


@pytest.mark.asyncio
async def test_event_limit_wins_before_the_interruption_commit():
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(
        store=store,
        backends={"stub": RepetitionBackend()},
        settings=_settings(max_events_per_turn=2),
    )
    turn = await runner.start_turn(session.id, _user_message())
    fetched = await _wait_for_terminal(runner, turn.id)

    assert fetched.reason == TurnFailureReason.EVENT_LIMIT_EXCEEDED.value
    events = await _collect(runner, turn.id)
    kinds = _event_types(events)
    assert "model.interrupted" not in kinds
    assert kinds[-1] == "turn.failed"
    stored = await store.get(session.id)
    assert [message.role for message in stored.messages] == ["user"]


@pytest.mark.asyncio
async def test_cancel_wins_before_the_interruption_commit():
    store = RacingFinalizerStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(store=store, backends={"stub": RepetitionBackend()})
    turn = await runner.start_turn(session.id, _user_message())
    await store.finalizing.wait()
    await runner.cancel_turn(turn.id)
    await asyncio.sleep(0.2)

    fetched = await runner.get_turn(turn.id)
    assert fetched is not None
    assert fetched.status == "cancelled"
    assert fetched.reason is None
    events = await _collect(runner, turn.id)
    kinds = _event_types(events)
    assert "model.interrupted" not in kinds
    assert kinds[-1] == "turn.cancelled"
    stored = await store.get(session.id)
    assert [message.role for message in stored.messages] == ["user"]


@pytest.mark.asyncio
async def test_late_cancel_after_commit_completes_the_published_pair():
    store = PostCommitCancelStore()
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    runner = _build_runner(store=store, backends={"stub": RepetitionBackend()})
    turn = await runner.start_turn(session.id, _user_message())
    await store.committed.wait()
    # The cancellation lands after the commit: the interruption still wins and
    # the published pair is completed exactly once, without a split.
    await runner.cancel_turn(turn.id)
    fetched = await _wait_for_terminal(runner, turn.id)

    assert fetched.status == "failed"
    assert fetched.reason == TurnFailureReason.REPETITION_DETECTED.value
    events = await _collect(runner, turn.id)
    kinds = _event_types(events)
    assert kinds.count("model.interrupted") == 1
    assert kinds.count("turn.failed") == 1
    assert kinds.count("turn.cancelled") == 0
    assert kinds.index("model.interrupted") < kinds.index("turn.failed")
    assert kinds[-1] == "turn.failed"
    stored = await store.get(session.id)
    assert [message.role for message in stored.messages] == ["user", "assistant"]
    assistant = stored.messages[1]
    assert assistant.generation is not None
    assert assistant.generation.interruption is not None
    assert assistant.generation.interruption.turn_id == turn.id


@pytest.mark.asyncio
async def test_system_information_tools_follow_the_durable_agent_setting():
    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("agent", "Agent", system_information_enabled=True))
    session = await store.create_for_agent(agent.id)
    backend = ScriptedBackend(Completion(content="first"), Completion(content="second"))
    factory = SystemInformationFactory(
        store=store,
        backends={"stub": backend},
        configs={},
        catalog_backend_ids=set(),
        capabilities=("agents", "agent-system-information"),
        workspace_roots={},
        built_in_roots=(),
        memory=None,
        config=None,
    )
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        tools=ToolRegistry(),
        system_information_factory=factory,
    )

    turn = await runner.start_turn(session.id, _user_message("inspect"))
    await _wait_for_terminal(runner, turn.id)
    names = {tool.name for tool in backend.requests[0].tools}
    assert set(SYSTEM_INFORMATION_TOOL_NAMES) <= names

    await store.update_agent(
        replace(await store.get_agent(agent.id), system_information_enabled=False)
    )
    later = await runner.start_turn(session.id, _user_message("again", "msg-2"))
    await _wait_for_terminal(runner, later.id)
    names = {tool.name for tool in backend.requests[1].tools}
    assert not set(SYSTEM_INFORMATION_TOOL_NAMES) & names


@pytest.mark.asyncio
async def test_system_information_suite_is_absent_without_tool_calling():
    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("agent", "Agent", system_information_enabled=True))
    session = await store.create_for_agent(agent.id)
    backend = ScriptedBackend(Completion(content="reply"))
    backend.capabilities = replace(backend.capabilities, tool_mode=ToolMode.none)
    factory = SystemInformationFactory(
        store=store,
        backends={"stub": backend},
        configs={},
        catalog_backend_ids=set(),
        capabilities=(),
        workspace_roots={},
        built_in_roots=(),
        memory=None,
        config=None,
    )
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        tools=ToolRegistry(),
        system_information_factory=factory,
    )
    turn = await runner.start_turn(session.id, _user_message())
    await _wait_for_terminal(runner, turn.id)
    assert not {tool.name for tool in backend.requests[0].tools} & set(
        SYSTEM_INFORMATION_TOOL_NAMES
    )


@pytest.mark.asyncio
async def test_server_offers_system_guides_when_system_information_callable():
    store = InMemorySessionStore()
    agent = await store.create_agent(Agent("agent", "Agent", system_information_enabled=True))
    session = await store.create_for_agent(agent.id)
    backend = ScriptedBackend(Completion(content="reply"))
    roots = (Path(managed_config.__file__).with_name("built_in_skills"),)
    factory = SystemInformationFactory(
        store=store,
        backends={"stub": backend},
        configs={},
        catalog_backend_ids=set(),
        capabilities=("agents", "agent-system-information"),
        workspace_roots={},
        built_in_roots=roots,
        memory=None,
        config=None,
    )
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        system_information_factory=factory,
        built_in_skill_roots=roots,
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        (request,) = backend.requests
        offered = {item["name"] for item in json.loads(request.messages[0].text.splitlines()[-1])}
        for name in SYSTEM_GUIDE_SKILL_NAMES:
            assert name in offered, f"{name} should be offered when the suite is callable"
    finally:
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    ["no-opt-in", "no-tools", "no-factory"],
)
async def test_server_omits_system_guides_when_ineligible(case, monkeypatch):
    store = InMemorySessionStore()
    enabled = case != "no-opt-in"
    agent = await store.create_agent(Agent("agent", "Agent", system_information_enabled=enabled))
    session = await store.create_for_agent(agent.id)
    backend = ScriptedBackend(Completion(content="reply"))
    if case == "no-tools":
        backend.capabilities = replace(backend.capabilities, tool_mode=ToolMode.none)
    factory = (
        None
        if case == "no-factory"
        else SystemInformationFactory(
            store=store,
            backends={"stub": backend},
            configs={},
            catalog_backend_ids=set(),
            capabilities=("agents", "agent-system-information"),
            workspace_roots={},
            built_in_roots=(),
            memory=None,
            config=None,
        )
    )
    roots = (Path(managed_config.__file__).with_name("built_in_skills"),)
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        system_information_factory=factory,
        built_in_skill_roots=roots,
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        (request,) = backend.requests
        offered: set[str] = set()
        for message in request.messages:
            for line in message.text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    items = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for item in items:
                    if isinstance(item, dict) and "name" in item:
                        offered.add(item["name"])
        for name in SYSTEM_GUIDE_SKILL_NAMES:
            assert name not in offered, f"{name} should not be offered ({case})"
    finally:
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_system_guides_namesake_wins_over_built_in():
    store = InMemorySessionStore()
    guide = await store.create_skill(
        Skill("custom", "understanding-aodev", "Custom description", "Custom body")
    )
    agent = await store.create_agent(
        Agent("agent", "Agent", skill_ids=(guide.id,), system_information_enabled=True)
    )
    session = await store.create_for_agent(agent.id)
    backend = GatedSkillBackend(guide.id)
    backend.released.set()
    roots = (Path(managed_config.__file__).with_name("built_in_skills"),)
    factory = SystemInformationFactory(
        store=store,
        backends={"stub": backend},
        configs={},
        catalog_backend_ids=set(),
        capabilities=("agents", "agent-system-information"),
        workspace_roots={},
        built_in_roots=roots,
        memory=None,
        config=None,
    )
    runner = _build_runner(
        store=store,
        backends={"stub": backend},
        system_information_factory=factory,
        built_in_skill_roots=roots,
    )
    try:
        turn = await runner.start_turn(session.id, _user_message())
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        first, second = backend.requests
        offered = json.loads(first.messages[0].text.splitlines()[-1])
        namesakes = [item for item in offered if item["name"] == "understanding-aodev"]
        assert len(namesakes) == 1
        assert namesakes[0]["skill_id"] == guide.id
        assert namesakes[0]["origin"] == "global"
        assert second.messages[-1].text == guide.body
    finally:
        await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_turn_events_history_and_replay_carry_member_attribution():
    store = InMemorySessionStore()
    backend = AskUserBackend(ASK_QUESTION)
    runner = _build_runner(store=store, backends={"stub": backend})
    session = await store.create(AgentConfig(id="agent-1", name="aodev", backend_id="stub"))
    turn = await runner.start_turn(
        session.id,
        UserMessage(id="u-ask", content=(TextPart("go"),), author=local_human_author()),
    )
    checkpoint = await _wait_for_wait(runner, session.id)
    assert session.user_participant is not None and session.agent_participant is not None
    user_id = session.user_participant.id
    agent_id = session.agent_participant.id

    assert await runner.submit_user_input(
        session.id,
        turn.id,
        checkpoint.request.id,
        _answer_for(checkpoint),
        local_human_author(),
    )
    final = await _wait_for_terminal(runner, turn.id)
    assert final.status == "finished"

    full = await _collect(runner, turn.id)
    events = [event for _, event in full]
    by_type: dict[str, list] = {}
    for event in events:
        by_type.setdefault(event.type.value, []).append(event)

    recall = by_type["memory.recalled"][0]
    assert recall.participant_id is None
    assert recall.author.kind == "memory"
    for event in events:
        if event.type.value.startswith("model."):
            assert event.participant_id == agent_id
            assert event.author.model_dump() == {"kind": "agent", "id": "agent-1"}
    called = by_type["tool.called"][0]
    assert called.participant_id == called.tool_call.participant_id == agent_id
    assert called.author.model_dump() == {"kind": "agent", "id": "agent-1"}
    assert called.tool_author.model_dump() == {
        "kind": "tool",
        "id": builtin_tool_author(ASK_USER_TOOL_NAME).id,
    }
    requested = by_type["user_input.requested"][0]
    assert requested.participant_id == agent_id
    resolved = by_type["user_input.resolved"][0]
    assert resolved.participant_id == user_id
    assert by_type["turn.finished"][0].participant_id is None

    stored = (await store.get(session.id)).messages
    assert [message.role for message in stored] == ["user", "assistant", "tool", "assistant"]
    assert [message.participant_id for message in stored] == [
        user_id,
        agent_id,
        agent_id,
        agent_id,
    ]
    assert stored[0].author == local_human_author()
    assert stored[1].tool_calls[0].participant_id == agent_id
    assert stored[2].author == builtin_tool_author(ASK_USER_TOOL_NAME)
    assert stored[2].tool_call_id == "ask-1"
    by_id = {message.id: message for message in stored}
    for event in events:
        if event.message is None:
            continue
        message = event.message.root
        history = by_id[message.id]
        assert event.author.model_dump() == {
            "kind": history.author.kind,
            "id": history.author.id,
        }
        assert event.participant_id == message.participant_id == history.participant_id

    cursor = full[1][0]
    replay = await _collect(runner, turn.id, after=cursor)
    assert [event.model_dump(mode="json") for _, event in replay] == [
        event.model_dump(mode="json") for seq, event in full if seq > cursor
    ]
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_cancelled_wait_closes_linked_results_with_agent_membership():
    store = InMemorySessionStore()
    runner = _build_runner(store=store, backends={"stub": AskUserBackend(ASK_QUESTION)})
    session, turn, checkpoint = await _start_ask_turn(runner, store)
    agent_id = session.agent_participant.id

    assert await runner.cancel_user_input(
        session.id, turn.id, finished_at="2026-01-01T00:01:00Z", reason="user cancelled"
    )
    stored = (await store.get(session.id)).messages
    closing = stored[-1]
    assert closing.role == "tool" and closing.tool_call_id == "ask-1"
    assert closing.author == client_executor_author()
    assert closing.participant_id == agent_id

    events = [event for _, event in await _collect(runner, turn.id)]
    requested = next(event for event in events if event.type.value == "user_input.requested")
    assert requested.participant_id == agent_id
    assert not any(event.type.value == "user_input.resolved" for event in events)
    cancelled = events[-1]
    assert cancelled.type.value == "turn.cancelled"
    assert cancelled.participant_id is None
    resolution = await store.get_user_input_resolution(session.id, checkpoint.request.id)
    assert resolution is not None and resolution.outcome.value == "cancelled"
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_effective_tool_removal_revokes_reusable_approval_permanently():
    store = InMemorySessionStore()
    runner = _build_runner(store=store)
    session = await store.create(AgentConfig(id="agent-approval", name="Agent"))
    participant_id = session.agent_participant.id
    approval = ToolApproval(
        id="approval-1",
        session_id=session.id,
        participant_id=participant_id,
        tool_id=builtin_tool_author("echo").id,
        tool_name="echo",
        created_at="2026-01-01T00:00:00Z",
    )
    await store.create_tool_approval(approval)

    await runner.sync_effective_tools(session.id, participant_id, frozenset())
    assert await runner.list_tool_approvals(session.id) == ()

    await runner.sync_effective_tools(
        session.id, participant_id, frozenset({builtin_tool_author("echo").id})
    )
    assert await runner.list_tool_approvals(session.id) == ()
    await runner.shutdown(grace_seconds=0)


@pytest.mark.asyncio
async def test_revocation_does_not_retract_an_already_admitted_call():
    store = InMemorySessionStore()
    runner = _build_runner(store=store)
    session = await store.create(AgentConfig(id="agent-approval", name="Agent"))
    participant_id = session.agent_participant.id
    approval = ToolApproval(
        id="approval-1",
        session_id=session.id,
        participant_id=participant_id,
        tool_id=builtin_tool_author("echo").id,
        tool_name="echo",
        created_at="2026-01-01T00:00:00Z",
    )
    await store.create_tool_approval(approval)
    runner._turns["turn-approval"] = SimpleNamespace(terminal=False)

    admitted_id = await runner.authorize(
        ToolCall(id="call-1", name="echo"),
        builtin_tool_author("echo"),
        session_id=session.id,
        turn_id="turn-approval",
        participant_id=participant_id,
        eligible_for_reuse=True,
    )
    assert admitted_id == approval.id
    assert await runner.revoke_tool_approval(session.id, approval.id)
    assert admitted_id == approval.id
    assert await runner.list_tool_approvals(session.id) == ()
    runner._turns["turn-approval"].terminal = True
    await runner.shutdown(grace_seconds=0)
