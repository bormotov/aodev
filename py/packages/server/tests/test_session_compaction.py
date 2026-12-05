"""Explicit compaction through the harness entry point."""

import asyncio

from aodev_core.command_history import CommandEvent
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Author,
    Completion,
    MemoryContext,
    MemoryQuery,
    Project,
    SaveCoverage,
    TextPart,
    Turn,
    UserMessage,
)
from aodev_core.memory import MemoryService
from aodev_server import skill_discovery
from aodev_store import SqliteMemoryStore, SqliteSessionStore
from test_runner import ScriptedBackend, _build_runner, _wait_for_terminal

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
        assert record.source.session_id == session.id
        assert record.source.agent_id == "agent"
        assert record.source.project_id == "project"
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
        compact = await commands.submit(session.id, ACTOR, "/compact")
        assert isinstance(compact, CommandEvent)
        assert compact.result.code == "conflict"
        assert (await store.get(session.id)).compaction is None
        release.set()
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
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
