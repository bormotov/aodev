"""Fixed lineage, admission races, and rollback for SQLite branches."""

import asyncio
import shutil
import sqlite3

import pytest
from aodev_core.authors import builtin_tool_author, local_human_author
from aodev_core.command_history import CommandEvent, CommandInvocation, CommandResult
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    SessionAgentMemberConfig,
    Skill,
    TextPart,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from aodev_core.errors import SessionBranchError, SessionNotFound
from aodev_core.participant_context import LoadedSkills, LogSnapshot, view
from aodev_store import sqlite as sqlite_store
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


async def text_branch(store, source_id, operation, *, boundary=None):
    return await store.admit_branch(
        source_id,
        local_human_author(),
        {
            "kind": "text",
            "operation_id": operation,
            "expected_boundary": boundary or await store.branch_boundary(source_id),
            "text": operation,
        },
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )


async def test_nested_branches_inherit_loads_from_the_primary_membership_only(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    agent = AgentConfig("agent", "Agent")
    await store.create(agent)
    root = await store.create_group_for_agents(
        (SessionAgentMemberConfig(agent.id, "Primary"), SessionAgentMemberConfig(agent.id, "Peer"))
    )
    primary, peer = root.agent_participants
    skills = tuple(
        Skill(key, key, "", f"instructions for {key}")
        for key in ("primary", "peer", "child", "late-root", "late-child")
    )

    async def load(session_id, member, skill):
        call = ToolCall(
            f"{skill.id}-call", "load_skill", {"skill_id": skill.id}, participant_id=member.id
        )
        return await store.append(
            session_id,
            [
                AssistantMessage(
                    f"{skill.id}-assistant", (), tool_calls=(call,), participant_id=member.id
                ),
                ToolMessage(
                    f"{skill.id}-result",
                    call.id,
                    (TextPart(skill.body),),
                    author=builtin_tool_author("load_skill"),
                    participant_id=member.id,
                    loaded_skill_id=skill.id,
                ),
            ],
        )

    await load(root.id, primary, skills[0])
    await load(root.id, peer, skills[1])
    child_turn = await text_branch(store, root.id, "child")
    await store.finish_turn(child_turn.id, status="finished")
    child = await store.get(child_turn.session_id)
    await load(root.id, primary, skills[3])
    await load(child.id, child.agent_participant, skills[2])
    nested_turn = await text_branch(store, child.id, "nested")
    await load(child.id, child.agent_participant, skills[4])
    await store.aclose()

    reopened = SqliteSessionStore(store.db_path)
    nested = await reopened.get(nested_turn.session_id)
    loaded = LoadedSkills.from_history(nested.messages, nested.agent_participant, skills)
    assert list(loaded.historical) == ["primary", "child"]
    page = await reopened.list_messages(nested.id, 50)
    assert tuple(page.items) == nested.messages
    peer_result = next(message for message in nested.messages if message.id == "peer-result")
    assert peer_result.text == skills[1].body and peer_result.loaded_skill_id == skills[1].id
    rendered = view(
        LogSnapshot(nested.messages, historical_count=len(nested.messages)),
        nested.agent_participant,
        loaded_skills=loaded,
    )
    assert not any(item.message.id.startswith(("peer-", "late-")) for item in rendered)


async def test_upgrade_from_27_and_restore_verified_backup(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    migrations = tuple(entry for entry in sqlite_store.MIGRATIONS if entry[0] <= 27)
    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 27)
        old.setattr(sqlite_store, "MIGRATIONS", migrations)
        store = SqliteSessionStore(path)
        source = await store.create(AgentConfig("agent", "Agent"))
        await store.append(source.id, [UserMessage("before", (TextPart("before"),))])

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await store.get(source.id)).lineage is None
    child = await text_branch(store, source.id, "after")
    assert (await store.get(child.session_id)).role_ids == ()
    backup = path.with_suffix(".db.bak-27")
    restored = tmp_path / "restored.db"
    shutil.copyfile(backup, restored)
    with sqlite3.connect(restored) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    with monkeypatch.context() as old:
        old.setattr(sqlite_store, "SCHEMA_VERSION", 27)
        old.setattr(sqlite_store, "MIGRATIONS", migrations)
        old_store = SqliteSessionStore(restored)
        assert await old_store.schema_version() == 27
        assert (await old_store.get(source.id)).messages[0].id == "before"
        with pytest.raises(SessionNotFound):
            await old_store.get(child.session_id)


async def test_nested_history_paginates_and_deletion_rechecks_membership(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    original = UserMessage("original", (TextPart("original"),), turn_id="origin-turn")
    await store.append(root.id, [original])
    child = await text_branch(store, root.id, "child")
    await store.finish_turn(child.id, status="finished")
    count, confirmation = await store.preview_deletion(root.id, None)
    assert count == 2

    grandchild = await text_branch(store, child.session_id, "grandchild")
    with pytest.raises(SessionBranchError, match="session_busy"):
        await store.delete(root.id, confirmation=confirmation)
    await store.finish_turn(grandchild.id, status="finished")
    with pytest.raises(SessionBranchError, match="session_subtree_changed"):
        await store.delete(root.id, confirmation=confirmation)

    await store.append(root.id, [UserMessage("late-root", (TextPart("late-root"),))])
    await store.append(child.session_id, [UserMessage("late-child", (TextPart("late-child"),))])
    cursor = None
    messages = []
    while True:
        page = await store.list_messages(grandchild.session_id, 1, cursor)
        messages.extend(page.items)
        cursor = page.cursor
        if cursor is None:
            break
    assert [m.id for m in messages] == [
        "original",
        child.input_message_id,
        grandchild.input_message_id,
    ]
    assert [m.turn_id for m in messages] == ["origin-turn", child.id, grandchild.id]
    with pytest.raises(SessionBranchError, match="session_has_descendants"):
        await store.delete(root.id)
    _, refreshed = await store.preview_deletion(root.id, None)
    await store.delete(root.id, confirmation=refreshed)
    assert await store.count_sessions() == 0


async def test_concurrent_same_operation_admits_one_branch(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Агент 🌟"), title="Заметка 🌟")
    await store.append(root.id, [UserMessage("m1", (TextPart("Привет 🌟"),))])
    boundary = await store.branch_boundary(root.id)
    assert boundary == await store.branch_boundary(root.id)
    payload = {
        "kind": "text",
        "operation_id": "utf8-branch",
        "expected_boundary": boundary,
        "text": "Продолжение 🚀",
    }
    child = await store.admit_branch(
        root.id,
        local_human_author(),
        payload,
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )
    replay = await store.admit_branch(
        root.id,
        local_human_author(),
        payload,
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )
    assert replay.id == child.id
    with pytest.raises(SessionBranchError, match="session_branch_operation_conflict"):
        await store.admit_branch(
            root.id,
            local_human_author(),
            {**payload, "text": "Другое содержание 😀"},
            workspace_id=None,
            backend_ids=frozenset({"stub"}),
        )
    await store.append(root.id, [UserMessage("m2", (TextPart("Ещё одна запись 🌈"),))])
    assert await store.branch_boundary(root.id) != boundary
    with pytest.raises(SessionBranchError, match="session_branch_stale"):
        await store.admit_branch(
            root.id,
            local_human_author(),
            {**payload, "operation_id": "stale-utf8", "expected_boundary": boundary},
            workspace_id=None,
            backend_ids=frozenset({"stub"}),
        )


async def test_concurrent_same_operation_admits_one_branch_ascii(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    boundary = await store.branch_boundary(root.id)
    first, second = await asyncio.gather(
        text_branch(store, root.id, "same", boundary=boundary),
        text_branch(store, root.id, "same", boundary=boundary),
    )
    assert first.id == second.id
    assert await store.count_sessions() == 2
    await store.append(root.id, [UserMessage("new", (TextPart("new"),))])
    with pytest.raises(SessionBranchError, match="session_branch_stale"):
        await text_branch(store, root.id, "different", boundary=boundary)


async def test_branch_preserves_compaction_and_only_captured_command_results(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    await store.append(root.id, [UserMessage("first", (TextPart("first"),))])
    stamp = "2026-12-12T20:00:00+00:00"

    async def compact(token, summary, boundary, count, previous):
        assert await store.claim_compaction(
            root.id,
            token=token,
            boundary_message_id=boundary,
            expected_message_count=count,
            previous_boundary_id=previous,
            claimed_at=stamp,
            stale_before="0",
        )
        event = CommandEvent(token, root.id, "compact", stamp, CommandResult("ok", summary))
        assert await store.publish_compaction(
            root.id,
            token=token,
            summary=summary,
            boundary_message_id=boundary,
            event=event,
            published_at=stamp,
        )

    await compact("old", "First summary", "first", 1, None)
    pending = CommandInvocation(
        "pending-search", root.id, "search", "system", stamp, status="running"
    )
    await store.begin_command_invocation(pending, "owner")
    child = await text_branch(store, root.id, "child")
    await store.append(root.id, [UserMessage("second", (TextPart("second"),))])
    await compact("new", "Later summary", "second", 2, "first")
    result = CommandEvent(
        pending.id,
        root.id,
        pending.name,
        stamp,
        CommandResult("ok", "Later result", resource="memory"),
    )
    assert await store.complete_command_invocation(result, "owner", finished_at=stamp)

    branch = await store.get(child.session_id)
    assert branch.compaction.summary == "First summary"
    assert (await store.get(root.id)).compaction.summary == "Later summary"
    assert (
        await store.get_participant_state(branch.id, branch.agent_participant.id)
    ).compaction == branch.compaction
    assert (
        await store.get_participant_state(branch.id, branch.user_participant.id)
    ).compaction is None
    invocations = (await store.list_command_invocations(branch.id, 10)).items
    assert [invocation.id for invocation in invocations] == ["old", pending.id]
    assert invocations[1].status == "running"
    assert invocations[1].result is None
    assert [event.id for event in (await store.list_command_events(branch.id, 10)).items] == ["old"]
    events = await store.list_session_feed_events(branch.id, "viewer", after=0)
    assert [(event.type, event.invocation.id) for event in events] == [
        ("command.invoked", pending.id)
    ]


async def test_inherited_attribution_projects_into_the_reading_branch(tmp_path):
    from aodev_core.agent_roles import AgentRole
    from aodev_core.authors import builtin_tool_author
    from aodev_core.domain import AssistantMessage, ToolCall, ToolMessage

    store = SqliteSessionStore(tmp_path / "sessions.db")
    role = await store.create_role(AgentRole("role-1", "Reviewer"))
    root = await store.create(AgentConfig("agent", "Agent"), role_ids=[role.id])
    user_id = root.user_participant.id
    agent_id = root.agent_participant.id
    await store.append(
        root.id,
        [
            UserMessage(
                "human-input",
                (TextPart("please check"),),
                author=local_human_author(),
                participant_id=user_id,
            ),
            AssistantMessage(
                "call-message",
                (TextPart("checking"),),
                tool_calls=(ToolCall(id="call-1", name="echo", participant_id=agent_id),),
                participant_id=agent_id,
            ),
            ToolMessage(
                "call-result",
                "call-1",
                (TextPart("checked"),),
                author=builtin_tool_author("echo"),
                participant_id=agent_id,
            ),
            # System input stays unassigned in every branch.
            UserMessage("system-input", (TextPart("notice"),), author=None),
        ],
    )

    child = await text_branch(store, root.id, "child")
    branch = await store.get(child.session_id)
    # A branch starts with an empty role selection.
    assert branch.role_ids == ()
    assert branch.agent_participant.role_ids == ()
    local_user = branch.user_participant.id
    local_agent = branch.agent_participant.id
    assert {local_user, local_agent}.isdisjoint({user_id, agent_id})
    inherited = {
        message.id: message for message in branch.messages if not message.id.startswith("branch")
    }
    assert inherited["human-input"].participant_id == local_user
    assert inherited["call-message"].participant_id == local_agent
    assert inherited["call-message"].tool_calls[0].participant_id == local_agent
    assert inherited["call-result"].participant_id == local_agent
    assert inherited["system-input"].participant_id is None
    branch_input = next(
        message for message in branch.messages if message.id == child.input_message_id
    )
    assert branch_input.participant_id == local_user

    # Paginated replay agrees with the full read.
    paged = []
    cursor = None
    while True:
        page = await store.list_messages(branch.id, 1, cursor)
        paged.extend(page.items)
        cursor = page.cursor
        if cursor is None:
            break
    assert [(item.id, item.participant_id) for item in paged] == [
        (item.id, item.participant_id) for item in branch.messages
    ]

    # The source rows are untouched.
    source = {message.id: message for message in (await store.get(root.id)).messages}
    assert source["human-input"].participant_id == user_id
    assert source["call-message"].participant_id == agent_id
    assert source["call-result"].participant_id == agent_id


async def test_nested_prefixes_project_at_each_boundary_and_retries_are_stable(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    root = await store.create(AgentConfig("agent", "Agent"))
    await store.append(
        root.id,
        [
            UserMessage(
                "root-input",
                (TextPart("root"),),
                author=local_human_author(),
                participant_id=root.user_participant.id,
            )
        ],
    )
    child = await text_branch(store, root.id, "child")
    await store.finish_turn(child.id, status="finished")
    # The same source session belongs to the nested prefix.
    await store.append(
        child.session_id,
        [
            UserMessage(
                "child-input",
                (TextPart("child"),),
                author=local_human_author(),
                participant_id=(await store.get(child.session_id)).user_participant.id,
            )
        ],
    )
    boundary = await store.branch_boundary(child.session_id)
    grandchild = await text_branch(store, child.session_id, "grandchild", boundary=boundary)
    nested = await store.get(grandchild.session_id)
    by_id = {message.id: message for message in nested.messages}
    assert by_id["root-input"].participant_id == nested.user_participant.id
    assert by_id["child-input"].participant_id == nested.user_participant.id

    # A retried submission returns the committed branch and the same pair.
    retried = await text_branch(store, child.session_id, "grandchild", boundary=boundary)
    assert retried.id == grandchild.id
    assert retried.session_id == grandchild.session_id
    assert (await store.get(retried.session_id)).participants == nested.participants


async def test_branch_answer_uses_the_local_agent_and_inherited_call(tmp_path):
    from aodev_core.authors import builtin_tool_author
    from aodev_core.domain import AssistantMessage, GenerationInfo, ToolCall, Turn
    from aodev_core.user_input import build_user_input_request

    class Ids:
        def __init__(self) -> None:
            self.count = 0

        def new_id(self) -> str:
            self.count += 1
            return f"id-{self.count}"

    store = SqliteSessionStore(tmp_path / "sessions.db", ids=Ids())
    source = await store.create(AgentConfig("agent", "Agent"))
    user_id = source.user_participant.id
    agent_id = source.agent_participant.id
    await store.append(
        source.id,
        [
            UserMessage(
                "human",
                (TextPart("go"),),
                author=local_human_author(),
                participant_id=user_id,
            ),
            AssistantMessage(
                "call",
                (),
                tool_calls=(ToolCall("ask-1", "ask_user", participant_id=agent_id),),
                author=None,
                participant_id=agent_id,
                generation=GenerationInfo(backend_id="stub"),
            ),
        ],
    )
    await store.create_turn(
        Turn(
            "turn-1",
            source.id,
            "running",
            backend_id="stub",
            input_message_id="human",
            started_at="2026-01-01T00:00:00Z",
        )
    )
    request = build_user_input_request(
        {
            "questions": [
                {
                    "text": "Deploy where?",
                    "mode": "single",
                    "options": [{"label": "Staging"}, {"label": "Production"}],
                }
            ]
        },
        request_id="req-1",
        ids=Ids(),
    )
    await store.publish_user_input(
        "turn-1",
        session_id=source.id,
        request=request,
        call_id="ask-1",
        actor=local_human_author(),
        history_position=2,
    )
    turn = await store.admit_branch(
        source.id,
        local_human_author(),
        {
            "kind": "answer",
            "operation_id": "branch-answer",
            "expected_boundary": await store.branch_boundary(source.id),
            "turn_id": "turn-1",
            "request_id": request.id,
            "answer": {
                "answers": [
                    {"question_id": request.questions[0].id, "text": "Staging"},
                ]
            },
        },
        workspace_id=None,
        backend_ids=frozenset({"stub"}),
    )
    child = await store.get(turn.session_id)
    local_agent = child.agent_participant.id
    answer = next(
        message
        for message in child.messages
        if message.role == "tool" and message.tool_call_id == "ask-1"
    )
    assert answer.participant_id == local_agent
    assert answer.author == builtin_tool_author("ask_user")
    assert child.agent_participant.id != agent_id
    # The source checkpoint and history remain untouched.
    source_after = await store.get(source.id)
    assert all(message.role != "tool" for message in source_after.messages)
    assert source_after.messages[0].participant_id == user_id
