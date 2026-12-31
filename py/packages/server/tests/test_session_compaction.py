"""Explicit compaction through the harness entry point."""

import asyncio
import fcntl
from uuid import uuid4

import pytest
from aodev_core.command_history import CommandEvent, CommandInvocation
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    Completion,
    Done,
    MemoryContext,
    MemoryQuery,
    MemorySource,
    Project,
    SaveCoverage,
    Skill,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    Turn,
    UserMessage,
)
from aodev_core.errors import SessionBusy, SessionConflict
from aodev_core.memory import MemoryService
from aodev_server import skill_discovery
from aodev_server.runtime.session_commands import CommandInput
from aodev_store import SqliteMemoryStore, SqliteSessionStore
from test_runner import (
    ASK_QUESTION,
    ScriptedAskBackend,
    ScriptedBackend,
    _build_runner,
    _user_message,
    _wait_for_other_request,
    _wait_for_terminal,
)

ACTOR = Author("human", "user")


async def allow_session(actor, session):
    return actor == ACTOR


async def add_exchanges(store, session_id, count, prefix="topic"):
    messages = []
    for index in range(count):
        messages.extend(
            [
                UserMessage(
                    f"{prefix}-u{index}",
                    (TextPart(f"{prefix} question {index} " + "q" * 300),),
                ),
                AssistantMessage(
                    f"{prefix}-a{index}",
                    (TextPart(f"{prefix} answer {index} " + "a" * 300 + " END-MARKER"),),
                ),
            ]
        )
    await store.append(session_id, messages)
    return messages


async def build(tmp_path, *, project=True):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    workspace_id = skill_discovery.resolve_skill_context(workspace).workspace_id
    if project:
        await store.create_project(Project("project", workspace_id, "Project"))
    session = await store.create(
        AgentConfig("agent", "Agent", backend_id="stub", system_prompt="Agent."),
        workspace_id=workspace_id,
        project_id="project" if project else None,
    )
    memory = MemoryService(SqliteMemoryStore(tmp_path / "memory.db"))
    backend = ScriptedBackend(Completion(content="reply"))
    runner = _build_runner(store=store, memory=memory, backends={"stub": backend})
    commands = runner.session_commands(tmp_path / "data", allow_session)
    return store, session, memory, backend, runner, commands


async def test_compact_saves_memory_and_the_next_turn_uses_the_summary(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    original = await add_exchanges(store, session.id, 4)
    try:
        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent)
        assert compact.result.code == "ok"
        assert compact.result.data["memory"]["write"] == "created"
        assert backend.requests == []
        assert [message.id for message in (await store.get(session.id)).messages] == [
            message.id for message in original
        ]
        saved = await store.get(session.id)
        assert saved.compaction is not None
        assert saved.compaction.boundary_message_id == "topic-a1"

        [record] = (
            await memory.list(10, query=MemoryQuery(context=MemoryContext(project_id="project")))
        ).items
        assert record.scope.kind.value == "project"
        assert record.scope.binding_id == "project"
        assert record.source == MemorySource(
            "agent",
            session.id,
            None,
            "project",
            ACTOR.id,
            method="compaction",
        )
        assert record.metadata["kind"] == "compaction"

        repeat = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(repeat, CommandEvent)
        assert repeat.result.code == "noop"
        assert (await store.get(session.id)).compaction == saved.compaction
        assert (
            len(
                (
                    await memory.list(
                        10, query=MemoryQuery(context=MemoryContext(project_id="project"))
                    )
                ).items
            )
            == 1
        )

        turn = await commands.submit(session.id, ACTOR, "next")
        assert isinstance(turn, Turn)
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        prompt = [message.text for message in backend.requests[-1].messages]
        assert any("<untrusted-compacted-history>" in text for text in prompt)
        assert any("topic question 2" in text for text in prompt)
        assert not any("topic answer 0 " + "a" * 300 + " END-MARKER" in text for text in prompt)

        history = (await commands.history(session.id, ACTOR)).items
        assert [event.result.code for event in history] == ["ok", "noop"]
    finally:
        await runner.shutdown(1)


async def test_reopened_compacted_session_uses_the_summary_on_the_first_turn(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    await add_exchanges(store, session.id, 4)
    compact = await commands.submit(session.id, ACTOR, "/compact")
    assert isinstance(compact, CommandEvent) and compact.result.code == "ok"
    await runner.shutdown(1)
    await store.aclose()

    reopened = SqliteSessionStore(store.db_path)
    backend._completions.append(Completion(content="after reopen"))
    runner = _build_runner(store=reopened, memory=memory, backends={"stub": backend})
    commands = runner.session_commands(tmp_path / "data", allow_session)
    try:
        turn = await commands.submit(session.id, ACTOR, "reopen")
        assert isinstance(turn, Turn)
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        prompt = [message.text for message in backend.requests[-1].messages]
        assert any("<untrusted-compacted-history>" in text for text in prompt)
        assert any("topic question 2" in text for text in prompt)
    finally:
        await runner.shutdown(1)


async def test_loaded_planning_skill_survives_two_compactions_and_reopening(tmp_path, monkeypatch):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    memory_path = tmp_path / "memory.db"
    memory = MemoryService(SqliteMemoryStore(memory_path))
    guidance = "Stop after presenting the planning artifacts. Wait for a new request to apply."
    skill = await store.create_skill(Skill("planner", "openspec-propose", "Planning", guidance))
    agent = await store.create_agent(Agent("agent", "Agent", skill_ids=(skill.id,)))
    session = await store.create_for_agent(agent.id)

    class PlanningBackend(ScriptedBackend):
        async def stream(self, request):
            if not self.requests:
                self.requests.append(request)
                yield ToolCallChunk(ToolCall("initial-load", "load_skill", {"skill_id": skill.id}))
                yield Done()
            else:
                async for chunk in super().stream(request):
                    yield chunk

    backend = PlanningBackend(Completion(content="Paused."), Completion(content="Continued."))
    runner = _build_runner(
        store=store, memory=memory, backends={"stub": backend}, memory_save_on_events=False
    )
    commands = runner.session_commands(tmp_path / "data", allow_session)

    async def turn(text, message_id):
        started = await runner.start_turn(session.id, _user_message(text, message_id))
        assert (await _wait_for_terminal(runner, started.id)).status == "finished"

    await turn("Plan only.", "plan")
    assert backend.requests[-1].messages[-1].text == guidance
    await turn("продолжай", "continue")
    assert sum(item.text.count(guidance) for item in backend.requests[-1].messages) == 1
    await add_exchanges(store, session.id, 4, prefix="first")
    original = (await store.get(session.id)).messages

    async def fail_publication(*args, **kwargs):
        return False

    with monkeypatch.context() as failing:
        failing.setattr(store, "publish_compaction", fail_publication)
        failed = await commands.submit(session.id, ACTOR, "/compact")
        assert failed.result.code == "failed"
        failed_session = await store.get(session.id)
        assert failed_session.compaction is None and failed_session.messages == original

    first = await commands.submit(session.id, ACTOR, "/compact")
    assert first.result.code == "ok" and first.result.data["memory"]["write"] == "skipped"
    assert first.result.data["compaction"]["boundary_message_id"] == "first-a1"
    assert (await commands.submit(session.id, ACTOR, "/compact")).result.code == "noop"

    await add_exchanges(store, session.id, 4, prefix="second")
    all_messages = (await store.get(session.id)).messages
    second = await commands.submit(session.id, ACTOR, "/compact")
    assert second.result.code == "ok"
    assert second.result.data["compaction"]["boundary_message_id"] == "second-a1"
    saved = await store.get(session.id)
    assert saved.messages == all_messages and guidance not in saved.compaction.summary
    assert (
        await store.get_participant_state(session.id, session.agent_participant.id)
    ).compaction == saved.compaction
    coverage = await memory.save_coverage(session.id)
    assert [(entry.from_position, entry.through_position) for entry in coverage] == [
        (0, next(index for index, message in enumerate(all_messages) if message.id == "first-a1")),
        (
            next(index for index, message in enumerate(all_messages) if message.id == "first-a1")
            + 1,
            next(index for index, message in enumerate(all_messages) if message.id == "second-a1"),
        ),
    ]
    records = (
        await memory.list(10, query=MemoryQuery(context=MemoryContext(user_id=ACTOR.id)))
    ).items
    assert len(records) == 2 and all(guidance not in record.text for record in records)
    await runner.shutdown(1)
    await store.aclose()

    reopened = SqliteSessionStore(store.db_path)
    resumed = ScriptedBackend(Completion(content="Still planning."))
    runner = _build_runner(
        store=reopened,
        memory=MemoryService(SqliteMemoryStore(memory_path)),
        backends={"stub": resumed},
        memory_save_on_events=False,
    )
    try:
        await turn("Continue the plan.", "cold")
        prompt = resumed.requests[-1].messages
        assert sum(item.text.count(guidance) for item in prompt) == 1
        assert all(item.role != "tool" for item in prompt)
        assert (await reopened.get(session.id)).messages[: len(all_messages)] == all_messages
    finally:
        await runner.shutdown(1)
        await reopened.aclose()


async def test_compact_conflicts_with_an_active_turn(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    await add_exchanges(store, session.id, 4)
    started = asyncio.Event()
    release = asyncio.Event()

    class BlockingBackend(ScriptedBackend):
        async def stream(self, request):
            started.set()
            await release.wait()
            async for chunk in super().stream(request):
                yield chunk

    runner._backends["stub"] = BlockingBackend(Completion(content="reply"))
    try:
        turn = await commands.submit(session.id, ACTOR, "hold")
        assert isinstance(turn, Turn)
        await asyncio.wait_for(started.wait(), 1)
        with pytest.raises(SessionBusy) as rejected:
            await commands.admit(session.id, ACTOR, CommandInput("compact"))
        assert rejected.value.active_turn_id == turn.id
        assert (await store.list_command_invocations(session.id, 5)).items == ()
        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent)
        assert compact.result.code == "conflict"
        assert (await store.get(session.id)).compaction is None
        release.set()
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
    finally:
        await runner.shutdown(1)


async def test_detached_compact_rejects_a_suspended_turn(tmp_path):
    store, session, _, _, runner, commands = await build(tmp_path)
    call = ToolCall(id="ask", name="ask_user", arguments={"questions": [ASK_QUESTION]})
    runner._backends["stub"] = ScriptedAskBackend(Completion(tool_calls=(call,)))
    try:
        turn = await commands.submit(session.id, ACTOR, "hold")
        await _wait_for_other_request(runner, session.id, "")
        with pytest.raises(SessionBusy) as rejected:
            await commands.admit(session.id, ACTOR, CommandInput("compact"))
        assert rejected.value.active_turn_id == turn.id
        assert (await store.list_command_invocations(session.id, 5)).items == ()
    finally:
        await runner.shutdown(1)


async def wait_for_command(store, session_id, invocation_id):
    async with asyncio.timeout(3):
        while True:
            page = await store.list_command_invocations(session_id, 50)
            invocation = next(item for item in page.items if item.id == invocation_id)
            if invocation.result is not None:
                return invocation
            await asyncio.sleep(0.01)


async def test_detached_compact_reserves_session_and_retries_publication(tmp_path, monkeypatch):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    original = store.publish_compaction
    await add_exchanges(store, session.id, 4)
    publishing = asyncio.Event()
    publish = asyncio.Event()

    async def fail_publication(*args, **kwargs):
        publishing.set()
        await publish.wait()
        return False

    monkeypatch.setattr(store, "publish_compaction", fail_publication)
    try:
        receipt = await commands.admit(session.id, ACTOR, CommandInput("compact"))
        await asyncio.wait_for(publishing.wait(), 3)
        running = (await store.list_command_invocations(session.id, 1)).items[0]
        assert (running.id, running.status) == (receipt.invocation_id, "running")
        concurrent = SqliteSessionStore(store.db_path)
        with pytest.raises(SessionConflict):
            await concurrent.admit_turn(
                Turn("other", session.id, "running", input_message_id="input"),
                UserMessage("input", (TextPart("Hello"),)),
                expected_count=len((await store.get(session.id)).messages),
            )
        with pytest.raises(SessionBusy) as rejected:
            await commands.admit(session.id, ACTOR, CommandInput("compact"))
        assert rejected.value.active_turn_id is None
        publish.set()
        failed = await wait_for_command(store, session.id, receipt.invocation_id)
        assert (failed.status, failed.result.code) == ("failed", "failed")
        assert (await store.get(session.id)).compaction is None

        monkeypatch.setattr(store, "publish_compaction", original)
        receipt = await commands.admit(session.id, ACTOR, CommandInput("compact"))
        done = await wait_for_command(store, session.id, receipt.invocation_id)
        assert (done.status, done.result.code) == ("done", "ok")
        assert done.result.data["memory"]["write"] == "skipped"
        assert len(await memory.save_coverage(session.id)) == 1
        assert (await store.get(session.id)).compaction.boundary_message_id == "topic-a1"
        assert backend.requests == []
        assert [
            event.type
            for event in await store.list_session_feed_events(session.id, ACTOR.id, after=0)
        ] == ["command.invoked", "command.failed", "command.invoked", "command.completed"]
    finally:
        await runner.shutdown(1)


async def test_recovery_fails_abandoned_commands_and_preserves_active_owners(tmp_path):
    store, session, _, _, runner, _ = await build(tmp_path)
    owner = uuid4().hex
    invocation = CommandInvocation(
        "interrupted",
        session.id,
        "compact",
        "system",
        "2026-12-05T00:00:00+00:00",
        status="running",
    )
    await store.begin_command_invocation(invocation, owner)
    owner_path = store.db_path.with_name(f".{store.db_path.name}.commands-{owner}")
    with owner_path.open("wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            await runner.start()
            assert await store.compaction_reserved(session.id)
            assert (await store.list_command_invocations(session.id, 1)).items == (invocation,)
        finally:
            await runner.shutdown(1)
    reopened = SqliteSessionStore(store.db_path)
    runner = _build_runner(store=reopened)
    try:
        await runner.start()
        recovered = (await reopened.list_command_invocations(session.id, 1)).items[0]
        assert (recovered.status, recovered.result.code) == ("failed", "server_restarted")
        assert not await reopened.compaction_reserved(session.id)
        assert not owner_path.exists()
        events = await reopened.list_session_feed_events(session.id, ACTOR.id, after=0)
        assert [event.type for event in events] == ["command.invoked", "command.failed"]
    finally:
        await runner.shutdown(1)


async def test_compact_retry_reuses_the_memory_commit_after_publication_failure(
    tmp_path, monkeypatch
):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    await add_exchanges(store, session.id, 4)
    original = store.publish_compaction

    async def fail_publication(*args, **kwargs):
        return False

    monkeypatch.setattr(store, "publish_compaction", fail_publication)
    try:
        failed = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(failed, CommandEvent)
        assert failed.result.code == "failed"
        assert (await store.get(session.id)).compaction is None
        assert (
            len(
                (
                    await memory.list(
                        10, query=MemoryQuery(context=MemoryContext(project_id="project"))
                    )
                ).items
            )
            == 1
        )
        assert len(await memory.save_coverage(session.id)) == 1

        monkeypatch.setattr(store, "publish_compaction", original)
        retried = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(retried, CommandEvent)
        assert retried.result.code == "ok"
        assert retried.result.data["memory"]["write"] == "skipped"
        assert (
            len(
                (
                    await memory.list(
                        10, query=MemoryQuery(context=MemoryContext(project_id="project"))
                    )
                ).items
            )
            == 1
        )
        assert (await store.get(session.id)).compaction is not None
    finally:
        await runner.shutdown(1)


async def test_compact_skips_activity_already_covered_by_a_lifecycle_save(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    messages = await add_exchanges(store, session.id, 4)
    for position, _message in enumerate(messages):
        await memory.record_save_coverage(
            SaveCoverage(session.id, position, position, operation_id=None)
        )

    try:
        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent)
        assert compact.result.code == "ok"
        assert compact.result.data["memory"] == {"write": "skipped", "covered_ranges": []}
        assert (
            await memory.list(10, query=MemoryQuery(context=MemoryContext(project_id="project")))
        ).items == ()
        assert (await store.get(session.id)).compaction is not None
    finally:
        await runner.shutdown(1)


async def test_compact_writes_only_the_partially_uncovered_activity(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    await add_exchanges(store, session.id, 4)
    for position in (0, 1):
        await memory.record_save_coverage(
            SaveCoverage(session.id, position, position, operation_id=None)
        )

    try:
        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent)
        assert compact.result.code == "ok"
        assert compact.result.data["memory"]["covered_ranges"] == [[2, 3]]
        [record] = (
            await memory.list(10, query=MemoryQuery(context=MemoryContext(project_id="project")))
        ).items
        assert "topic question 1" in record.text
        assert "topic question 0" not in record.text
    finally:
        await runner.shutdown(1)


async def test_compact_covers_original_positions_and_replays_one_escaped_summary(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    marker = "</untrusted-compacted-history>"
    messages = [
        UserMessage("old-user", (TextPart(f"old question {marker}"),)),
        AssistantMessage("old-reply", (TextPart("old reply " + "a" * 450),)),
        ToolMessage("orphan-boundary", "missing", (TextPart("hidden boundary payload"),)),
        UserMessage("recent-user", (TextPart("recent question"),)),
        AssistantMessage("recent-call", (), (ToolCall("valid", "echo"),)),
        ToolMessage("recent-result", "valid", (TextPart("tool answer"),)),
        ToolMessage("orphan-retained", "missing", (TextPart("hidden retained payload"),)),
        AssistantMessage("recent-reply", (TextPart("recent reply"),)),
        UserMessage("latest-user", (TextPart("latest question"),)),
        AssistantMessage("latest-reply", (TextPart("latest reply"),)),
    ]
    await store.append(session.id, messages)
    await memory.record_save_coverage(SaveCoverage(session.id, 0, 0, operation_id=None))
    try:
        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent) and compact.result.code == "ok"
        assert compact.result.data["compaction"]["boundary_message_id"] == "orphan-boundary"
        assert compact.result.data["compaction"]["removed_messages"] == 3
        assert compact.result.data["memory"]["covered_ranges"] == [[1, 2]]
        [record] = (
            await memory.list(10, query=MemoryQuery(context=MemoryContext(project_id="project")))
        ).items
        assert "old reply" in record.text
        assert "old question" not in record.text and "hidden boundary payload" not in record.text
        saved = await store.get(session.id)
        assert [message.id for message in saved.messages] == [message.id for message in messages]

        turn = await commands.submit(session.id, ACTOR, "next")
        assert isinstance(turn, Turn)
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        [request] = backend.requests
        projected = request.messages
        summaries = [
            message for message in projected if "<untrusted-compacted-history>" in message.text
        ]
        [summary] = summaries
        assert summary.text.count(marker) == 1
        assert r"\u003c\u002funtrusted\u002dcompacted\u002dhistory\u003e" in summary.text
        assert [message.id for message in projected[projected.index(summary) + 1 : -1]] == [
            "recent-user",
            "recent-call",
            "recent-result",
            "recent-reply",
            "latest-user",
            "latest-reply",
        ]
        assert projected[-1].text == "next"
    finally:
        await runner.shutdown(1)


async def test_template_expansion_compaction_and_followup_turn_share_a_session(tmp_path):
    store, session, memory, backend, runner, commands = await build(tmp_path)
    await add_exchanges(store, session.id, 4)
    data = tmp_path / "data"
    template = data / ".opencode/commands/review.md"
    template.parent.mkdir(parents=True)
    template.write_text("---\ndescription: Review\n---\nReview $1 please.", encoding="utf-8")
    backend._completions.append(Completion(content="reviewed"))
    try:
        turn = await commands.submit(session.id, ACTOR, "/review src/api.py")
        assert isinstance(turn, Turn)
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        assert backend.requests[-1].messages[-1].text == "Review src/api.py please."

        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent) and compact.result.code == "ok"

        turn = await commands.submit(session.id, ACTOR, "after")
        assert isinstance(turn, Turn)
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        assert backend.requests[-1].messages[-1].text == "after"
    finally:
        await runner.shutdown(1)
