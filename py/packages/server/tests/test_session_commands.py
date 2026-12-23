"""Harness-level chat command tests."""

import asyncio

import pytest
from aodev_core.command_history import CommandEvent, CommandResult
from aodev_core.domain import (
    AgentConfig,
    Author,
    Completion,
    MemoryInput,
    MemoryScope,
    MemoryScopeKind,
    Project,
    Turn,
)
from aodev_core.errors import SessionNotFound, StorageError
from aodev_core.memory import MemoryService
from aodev_server import skill_discovery
from aodev_server.command_templates import expand_command_template
from aodev_server.runtime.session_commands import CommandInfo, CommandInput, UnknownCommand
from aodev_store import InMemorySessionStore, SqliteMemoryStore, SqliteSessionStore
from test_runner import ScriptedBackend, _build_runner, _wait_for_terminal

ACTOR = Author("human", "user")


async def allow_session(actor, session):
    return actor == ACTOR


async def test_detached_help_returns_while_resolving_and_uses_the_visible_catalog(tmp_path):
    completed = asyncio.Event()

    class ObservableStore(InMemorySessionStore):
        async def complete_command_invocation(self, *args, **kwargs):
            result = await super().complete_command_invocation(*args, **kwargs)
            completed.set()
            return result

    store = ObservableStore()
    session = await store.create(AgentConfig("agent", "Agent"))
    runner = _build_runner(store=store)
    commands = runner.session_commands(tmp_path, allow_session)
    entered, release = asyncio.Event(), asyncio.Event()
    resolve = commands._resolve_templates

    async def blocked_resolution(session):
        entered.set()
        await release.wait()
        return await resolve(session)

    try:
        expected = await commands.catalog(session.id, ACTOR, available_only=True)
        commands._resolve_templates = blocked_resolution
        with pytest.raises(UnknownCommand):
            await commands.admit(session.id, ACTOR, CommandInput("search", "release"))
        receipt = await asyncio.wait_for(commands.admit(session.id, ACTOR, CommandInput("help")), 1)
        await asyncio.wait_for(entered.wait(), 1)
        running = (await store.list_command_invocations(session.id, 1)).items[0]
        assert (running.id, running.status, receipt.turn) == (
            receipt.invocation_id,
            "running",
            None,
        )
        release.set()
        await asyncio.wait_for(completed.wait(), 1)
        events = await store.list_session_feed_events(session.id, ACTOR.id, after=0)
        assert [event.type for event in events] == ["command.invoked", "command.completed"]
        assert events[-1].invocation.result.data == {
            "commands": [entry.catalog_entry() for entry in expected]
        }
        assert (await store.list_messages(session.id, 5)).items == ()
    finally:
        await runner.shutdown(1)


async def test_submit_dispatches_slash_commands_before_starting_a_turn(tmp_path):
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent", name="Agent"))
    backend = ScriptedBackend(*(Completion(content="reply") for _ in range(4)))
    runner = _build_runner(store=store, backends={"stub": backend})

    commands = runner.session_commands(tmp_path, allow_session)
    try:
        result = await commands.invoke(session.id, ACTOR, "help")
        submitted = await commands.submit(session.id, ACTOR, "/help")
        assert isinstance(result, CommandEvent) and isinstance(submitted, CommandEvent)
        assert submitted.result == result.result
        assert result.result.code == "ok"
        assert (await commands.history(session.id, ACTOR)).items == (result, submitted)
        with pytest.raises(UnknownCommand, match="missing.* /help"):
            await commands.submit(session.id, ACTOR, "/missing")
        with pytest.raises(SessionNotFound):
            await commands.history(session.id, Author("human", "other"))
        with pytest.raises(UnknownCommand, match="missing.* /help"):
            await commands.submit(session.id, ACTOR, "/missing")
        with pytest.raises(SessionNotFound):
            await commands.catalog(session.id, Author("human", "other"))
        assert (await store.get(session.id)).messages == ()
        assert backend.requests == []

        for submitted, expected in [
            ("hello", "hello"),
            ("//example args", "/example args"),
            ("/", "/"),
            (" /example", " /example"),
        ]:
            turn = await commands.submit(session.id, ACTOR, submitted)
            assert isinstance(turn, Turn)
            assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
            assert backend.requests[-1].messages[-1].text == expected
            assert (await store.get(session.id)).messages[-2].author == ACTOR
    finally:
        await runner.shutdown(1)


def write_template(root, directory, name, body):
    path = root / directory / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


async def test_command_catalog_uses_live_session_roots(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    project, sibling = workspace / "project", workspace / "sibling"
    data = tmp_path / "data"
    built_in = tmp_path / "built-in"
    other_built_in = tmp_path / "other-built-in"
    name = "team/review"
    write_template(other_built_in, "commands", name, "Other built-in")
    write_template(built_in, "commands", name, "---\ndescription: Built-in\n---\nReview")
    global_file = write_template(data, ".opencode/commands", name, "Global")
    legacy_file = write_template(workspace, ".opencode/command", name, "Legacy workspace")
    workspace_file = write_template(workspace, ".opencode/commands", name, "Workspace")
    project_file = write_template(project, ".opencode/commands", name, "Project")
    write_template(sibling, ".opencode/commands", "private", "Sibling")
    write_template(project, ".opencode/commands", "help", "Reserved")
    write_template(project, ".opencode/commands", "invalid", "---\ndescription: unclosed")
    exported = write_template(tmp_path, "external", "escape", "Outside")
    (project / ".opencode/commands/escape.md").symlink_to(exported)

    store = InMemorySessionStore()
    workspace_id = skill_discovery.resolve_skill_context(workspace).workspace_id
    await store.create_project(Project("project", workspace_id, "Project", str(project)))
    await store.create_project(Project("sibling", workspace_id, "Sibling", str(sibling)))
    session = await store.create(
        AgentConfig(id="agent", name="Agent"), project_id="project", workspace_id=workspace_id
    )
    other = await store.create_for_agent(
        session.agent_id, project_id="sibling", workspace_id=workspace_id
    )
    runner = _build_runner(
        store=store, workspace_root=workspace, built_in_skill_roots=(built_in, other_built_in)
    )
    commands = runner.session_commands(data, allow_session)

    async def templates(session_id):
        return tuple(
            item for item in await commands.catalog(session_id, ACTOR) if item.kind == "template"
        )

    assert await templates(session.id) == (
        CommandInfo(name, "template", "project", argument_hint="[arguments]"),
    )
    assert [item.origin for item in await templates(other.id)] == [
        "project",
        "workspace",
    ]
    project_file.unlink()
    assert (await templates(session.id))[0].origin == "workspace"
    workspace_file.unlink()
    assert (await templates(session.id))[0].origin == "workspace"
    legacy_file.unlink()
    assert (await templates(session.id))[0].origin == "global"
    global_file.unlink()
    assert await templates(session.id) == (
        CommandInfo(name, "template", "built-in", "Built-in", "[arguments]"),
    )
    monkeypatch.setattr(skill_discovery, "SKILL_DIRECTORIES_TRUSTED", False)
    assert await templates(session.id) == ()


@pytest.mark.parametrize(
    ("template", "arguments", "expected"),
    [
        ("Full: $ARGUMENTS", 'one   "two three" ', 'Full: one   "two three" '),
        (
            "Review $1 for $2.",
            'src/api.py "error handling" and logging',
            "Review src/api.py for error handling and logging.",
        ),
        ("$1 and $2", "one", "one and "),
        ("$2 then $1 plus $2", "a b c", "b c then a plus b c"),
        ("$11/$1", "a b", "/a"),
        ("Summarize", "  this ", "Summarize\n\n  this "),
        ("Summarize", " ", "Summarize"),
        ("$ARGUMENTS !`echo ignored` @README", "$1 /help", "$1 /help !`echo ignored` @README"),
    ],
)
def test_template_expansion_is_single_pass(template, arguments, expected):
    text, _ = expand_command_template(template, arguments, command_line="/review")
    assert text == expected


@pytest.mark.parametrize(
    ("template", "arguments", "expected_spans", "expected_defaults"),
    [
        ("🔎 café $1/$2/$1", '"café" 😀', [(7, 11), (12, 13), (14, 18)], []),
        ("$1/$2", "one", [(0, 3)], []),
        ("$1$2/$ARGUMENTS", "", [], [0, 0, 1]),
        ("Use", " ", [], [3]),
        ("Use", " café ", [(5, 11)], []),
    ],
)
def test_template_display_annotations(template, arguments, expected_spans, expected_defaults):
    line = f"/review  {arguments}"
    _, display = expand_command_template(template, arguments, command_line=line)
    assert display.command_line == line
    assert [(span.start, span.end) for span in display.argument_ranges] == expected_spans
    assert list(display.default_positions) == expected_defaults


async def test_template_runs_once_with_the_current_session_agent(tmp_path):
    store = InMemorySessionStore()
    session = await store.create(
        AgentConfig(id="agent", name="Agent", backend_id="selected", system_prompt="My agent.")
    )

    write_template(
        tmp_path,
        ".opencode/commands",
        "run",
        "---\nagent: different\nmodel: ignored\n---\n$ARGUMENTS",
    )
    backend = ScriptedBackend(Completion(content="reply"))
    runner = _build_runner(store=store, backends={"selected": backend})
    commands = runner.session_commands(tmp_path, allow_session)
    try:
        turn = await commands.submit(session.id, ACTOR, "/run /help")
        assert isinstance(turn, Turn)
        assert turn.backend_id == "selected"
        assert (await _wait_for_terminal(runner, turn.id)).status == "finished"
        assert len(backend.requests) == 1
        assert [message.text for message in backend.requests[0].messages] == ["My agent.", "/help"]
        assert [message.text for message in (await store.get(session.id)).messages] == [
            "/help",
            "reply",
        ]
        user = (await store.list_messages(session.id, 5)).items[0]
        assert user.command is not None
        assert (user.command.name, user.command.source) == ("run", "global")
        invocation = (await store.list_command_invocations(session.id, 5)).items[0]
        assert (invocation.id, invocation.turn_id, invocation.user_message_id) == (
            user.command.invocation_id,
            turn.id,
            user.id,
        )
    finally:
        await runner.shutdown(1)


async def test_help_and_search_use_existing_memory_and_recheck_replay_access(tmp_path):
    session_path = tmp_path / "sessions.db"
    store = SqliteSessionStore(session_path)
    workspace = tmp_path / "workspace"
    write_template(workspace, ".opencode/commands", "review", "Review this.")
    workspace_id = skill_discovery.resolve_skill_context(workspace).workspace_id
    await store.create_project(Project("project", workspace_id, "Project"))
    session = await store.create(
        AgentConfig("agent", "Agent", backend_id="missing"),
        workspace_id=workspace_id,
        project_id="project",
    )
    memory_store = SqliteMemoryStore(tmp_path / "memory.db")
    memory = MemoryService(memory_store)
    deleted = await memory_store.add(MemoryInput("release removed"))
    await memory_store.delete(deleted.id)
    unrelated = await memory_store.add(
        MemoryInput("release external", MemoryScope(MemoryScopeKind.project, "other"))
    )
    matching = await memory_store.add(
        MemoryInput(
            "release " + "ё" * 600,
            MemoryScope(MemoryScopeKind.project, "project"),
        )
    )
    for index in range(24):
        await memory_store.add(MemoryInput(f"release entry {index}"))

    memory_readers = {ACTOR}

    async def can_read(actor, session, resource):
        return resource == "memory" and actor in memory_readers

    runner = _build_runner(store=store, memory=memory, workspace_root=workspace)
    commands = runner.session_commands(tmp_path, allow_session, can_read_resource=can_read)
    help_event = await commands.submit(session.id, ACTOR, "/help")
    assert isinstance(help_event, CommandEvent)
    assert [entry["name"] for entry in help_event.result.data["commands"]] == [
        "compact",
        "help",
        "review",
        "search",
    ]
    assert [entry["origin"] for entry in help_event.result.data["commands"]] == [
        "system",
        "system",
        "workspace",
        "system",
    ]

    result = await commands.invoke(session.id, ACTOR, "search", "release")
    equivalent = await commands.submit(session.id, ACTOR, "/search release")
    assert isinstance(result, CommandEvent) and isinstance(equivalent, CommandEvent)
    assert result.result == equivalent.result
    hits = result.result.data["hits"]
    assert len(hits) == 20
    assert hits[0]["id"] == matching.id
    assert hits[0]["scope"] == {"kind": "project", "binding_id": "project"}
    assert hits[0]["truncated"] and len(hits[0]["text"].encode()) <= 1024
    assert deleted.id not in {hit["id"] for hit in hits}
    assert all(hit["source"] == "memory" for hit in hits)
    outside = await commands.submit(session.id, ACTOR, "/search external")
    assert isinstance(outside, CommandEvent)
    assert [hit["id"] for hit in outside.result.data["hits"]] == [unrelated.id]
    empty = await commands.submit(session.id, ACTOR, "/search unmatched")
    assert isinstance(empty, CommandEvent)
    assert empty.result.code == "empty" and empty.result.data == {"hits": []}

    with pytest.raises(ValueError, match="Usage: /help"):
        await commands.submit(session.id, ACTOR, "/help argument")
    with pytest.raises(ValueError, match="Usage: /search"):
        await commands.submit(session.id, ACTOR, "/search   ")

    await store.aclose()
    reopened = SqliteSessionStore(session_path)
    commands = _build_runner(store=reopened, memory=memory).session_commands(
        tmp_path, allow_session, can_read_resource=can_read
    )
    history = (await commands.history(session.id, ACTOR)).items
    assert history == (help_event, result, equivalent, outside, empty)
    memory_readers.clear()
    history = (await commands.history(session.id, ACTOR)).items
    assert history[0] == help_event
    assert [event.id for event in history[1:]] == [result.id, equivalent.id, outside.id, empty.id]
    assert all(event.result.code == "forbidden" and not event.result.data for event in history[1:])
    denied = await commands.submit(session.id, ACTOR, "/search release")
    assert isinstance(denied, CommandEvent)
    assert denied.result.code == "forbidden"
    assert (await reopened.list_messages(session.id, 20)).items == ()


async def test_search_provider_is_checked_after_authorization(tmp_path):
    class BrokenMemory(MemoryService):
        calls = 0

        async def search(self, *args, **kwargs):
            self.calls += 1
            raise StorageError("details that must stay out of history")

    store = InMemorySessionStore()
    session = await store.create(AgentConfig("agent", "Agent", backend_id="missing"))
    memory = BrokenMemory(SqliteMemoryStore(tmp_path / "memory.db"))

    async def can_read(actor, session, resource):
        return resource == "memory"

    runner = _build_runner(store=store, memory=memory)
    denied = await runner.session_commands(tmp_path, allow_session).submit(
        session.id, ACTOR, "/search match"
    )
    assert isinstance(denied, CommandEvent)
    assert denied.result.code == "forbidden" and memory.calls == 0

    broken = runner.session_commands(tmp_path, allow_session, can_read_resource=can_read)
    failed = await broken.submit(session.id, ACTOR, "/search match")
    assert isinstance(failed, CommandEvent)
    assert failed.result == CommandResult("failed", "Memory search failed.", resource="memory")
    assert memory.calls == 1

    unavailable = (
        await _build_runner(store=store)
        .session_commands(tmp_path, allow_session, can_read_resource=can_read)
        .submit(session.id, ACTOR, "/search match")
    )
    assert isinstance(unavailable, CommandEvent)
    assert unavailable.result.code == "unavailable"
    assert (await store.get(session.id)).messages == ()


async def test_branch_command_history_rechecks_resource_access(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    source = await store.create(AgentConfig("agent", "Agent"))
    result = CommandResult("ok", "Memory result", {"hits": ["private"]}, resource="memory")
    event = CommandEvent("search-before", source.id, "search", "2026-12-12T20:00:00Z", result)
    await store.append_command_event(event)
    branch = await store.admit_branch(
        source.id,
        ACTOR,
        {
            "kind": "text",
            "operation_id": "continue",
            "expected_boundary": await store.branch_boundary(source.id),
            "text": "continue",
        },
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )
    memory_readers = {ACTOR}

    async def can_read(actor, session, resource):
        return actor in memory_readers and resource == "memory"

    runner = _build_runner(store=store)
    commands = runner.session_commands(tmp_path, allow_session, can_read_resource=can_read)
    try:
        assert (await commands.history(branch.session_id, ACTOR)).items == (event,)
        memory_readers.clear()
        inherited = (await commands.history(branch.session_id, ACTOR)).items[0]
        assert inherited.id == event.id
        assert inherited.result == CommandResult("forbidden", "Command result is unavailable.")
        invocation = (await commands.invocations(branch.session_id, ACTOR)).items[0]
        assert invocation.id == event.id
        assert invocation.result == inherited.result
    finally:
        await runner.shutdown(1)


async def test_template_command_event_and_message_identify_the_local_user(tmp_path):
    store = InMemorySessionStore()
    session = await store.create(AgentConfig(id="agent", name="Agent"))
    user_id = session.user_participant.id
    assert user_id is not None
    write_template(tmp_path, ".opencode/commands", "review", "Review the work.")
    backend = ScriptedBackend(Completion(content="reply"))
    runner = _build_runner(store=store, backends={"stub": backend})
    commands = runner.session_commands(tmp_path, allow_session)
    try:
        accepted = await commands.admit(session.id, ACTOR, CommandInput("review"))
        assert accepted.turn is not None
        turn = await _wait_for_terminal(runner, accepted.turn.id)
        assert turn.status == "finished"

        messages = (await store.get(session.id)).messages
        user_message = messages[0]
        assert user_message.command is not None
        assert user_message.command.invocation_id == accepted.invocation_id
        assert user_message.participant_id == user_id
        invocation = (await store.list_command_invocations(session.id, 10)).items[0]
        assert invocation.participant_id == user_id
        from aodev_core.command_history import CommandSessionEvent

        events = await store.list_session_feed_events(session.id, ACTOR.id, after=0)
        invoked = next(event for event in events if isinstance(event, CommandSessionEvent))
        assert invoked.type == "command.invoked"
        assert invoked.invocation.participant_id == user_id
    finally:
        await runner.shutdown(1)
