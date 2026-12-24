from dataclasses import replace

import pytest
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    MemoryContext,
    MemoryInput,
    MemoryMode,
    MemoryQuery,
    Skill,
    TextPart,
    ToolApproval,
    ToolCall,
    Turn,
    UserMessage,
)
from aodev_core.errors import SessionConflict, SessionNotFound, ToolApprovalDecisionConflict
from aodev_core.tool_approvals import ToolApprovalRequest, ToolApprovalRequestStatus
from aodev_store import InMemorySessionStore, StubMemory


@pytest.fixture
def agent() -> AgentConfig:
    return AgentConfig(id="agent-1", name="aodev", system_prompt="Be nice.")


async def test_create_get_round_trip(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    created = await store.create(agent, title="My Session")

    assert created.id
    assert created.agent == agent
    assert created.title == "My Session"
    assert (await store.get(created.id)) == created


@pytest.mark.parametrize("durable", [False, True])
async def test_tool_approvals_are_scoped_and_call_attribution_survives_revoke(
    agent: AgentConfig, tmp_path, durable: bool
) -> None:
    from aodev_store import SqliteSessionStore

    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path) if durable else InMemorySessionStore()
    session = await store.create(agent)
    participant = next(item for item in session.participants if item.kind == "agent")
    turn = Turn(id="turn-approval", session_id=session.id, status="running")
    await store.create_turn(turn)
    approval = ToolApproval(
        "approval-1",
        session.id,
        participant.id,
        "integration-a-echo",
        "echo",
        "2026-01-01T00:00:00Z",
    )
    await store.create_tool_approval(approval)
    await store.create_tool_approval(
        replace(approval, id="duplicate-id", tool_name="changed display label")
    )
    assert await store.find_tool_approval(session.id, participant.id, approval.tool_id) == approval
    assert await store.list_tool_approvals(session.id) == (approval,)
    active = replace(approval, id="approval-2", tool_id="integration-b-echo")
    await store.create_tool_approval(active)
    request = ToolApprovalRequest(
        id="request-1",
        session_id=session.id,
        turn_id=turn.id,
        participant_id=participant.id,
        tool_call_id="call-1",
        tool_id="integration-c-echo",
        tool_name="echo",
        eligible_for_reuse=True,
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    await store.create_tool_approval_request(request)
    if durable:
        await store.aclose()
        store = SqliteSessionStore(path)
    assert set(await store.list_tool_approvals(session.id)) == {approval, active}
    assert await store.list_pending_tool_approval_requests(session.id) == (request,)

    message = AssistantMessage(
        id="call-message",
        author=Author(kind="agent", id=agent.id),
        participant_id=participant.id,
        content=(),
        tool_calls=(
            ToolCall("call-1", "echo", participant_id=participant.id, approval_id=approval.id),
        ),
    )
    await store.append(session.id, [message])
    assert await store.revoke_tool_approval(session.id, approval.id)
    assert await store.find_tool_approval(session.id, participant.id, approval.tool_id) is None
    assert await store.find_tool_approval(session.id, participant.id, active.tool_id) == active
    request_approval = replace(approval, id="approval-requested", tool_id=request.tool_id)
    resolved, changed = await store.resolve_tool_approval_request(
        session.id, request.id, "allow_in_session", "2026-01-01T00:00:01Z", request_approval
    )
    assert changed and resolved.status is ToolApprovalRequestStatus.answered
    replay, changed = await store.resolve_tool_approval_request(
        session.id, request.id, "allow_in_session", "2026-01-01T00:00:02Z", request_approval
    )
    assert not changed and replay == resolved
    pending_after_restart = replace(
        request,
        id="request-after-restart",
        tool_call_id="call-after-restart",
        tool_id="integration-d-echo",
    )
    await store.create_tool_approval_request(pending_after_restart)
    await store.expire_interrupted_tool_approval_requests("2026-01-01T00:00:03Z")
    expired = await store.get_tool_approval_request(session.id, pending_after_restart.id)
    assert expired is not None and expired.status is ToolApprovalRequestStatus.expired
    with pytest.raises(ToolApprovalDecisionConflict):
        await store.resolve_tool_approval_request(
            session.id,
            pending_after_restart.id,
            "allow_once",
            "2026-01-01T00:00:04Z",
        )
    if durable:
        await store.mark_orphans(
            reason="server_restarted",
            detail="previous process exited",
            finished_at="2026-01-01T00:00:03Z",
            source=Author(kind="runtime", id="turn-runner"),
        )
    else:
        await store.mark_orphans(
            reason="server_restarted",
            detail="previous process exited",
            finished_at="2026-01-01T00:00:03Z",
            source=Author(kind="runtime", id="turn-runner"),
        )
    assert await store.list_pending_tool_approval_requests(session.id) == ()
    if durable:
        await store.aclose()
        store = SqliteSessionStore(path)
    assert (await store.get(session.id)).messages[0].tool_calls[0].approval_id == approval.id
    fork = await store.create(agent)
    assert await store.list_tool_approvals(fork.id) == ()
    assert await store.list_pending_tool_approval_requests(fork.id) == ()
    await store.delete(session.id)
    if durable:
        async with store._connect() as conn:
            rows = await (await conn.execute("SELECT id FROM tool_approvals")).fetchall()
            assert rows == []
            requests = await (
                await conn.execute("SELECT id FROM tool_approval_requests")
            ).fetchall()
            assert requests == []
    await store.aclose()


async def test_existing_session_resolves_current_agent_and_skill() -> None:
    store = InMemorySessionStore()
    skill = Skill(
        id="skill-1",
        name="Instructions",
        description="Initial instructions",
        body="Initial body",
    )
    await store.create_skill(skill)
    await store.create_agent(
        Agent(
            id="agent-live",
            name="Live agent",
            system_prompt="Initial prompt",
            skill_ids=(skill.id,),
        )
    )
    session = await store.create_for_agent("agent-live")

    await store.patch_agent(
        "agent-live", lambda current: replace(current, system_prompt="Updated prompt")
    )
    await store.patch_skill(skill.id, lambda current: replace(current, body="Updated body"))

    resolved = await store.get(session.id)
    assert resolved.agent_id == "agent-live"
    assert resolved.agent is not None
    assert resolved.agent.system_prompt == "Updated prompt"
    assert resolved.agent.skills[0].body == "Updated body"


async def test_appends_keep_messages_in_order(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    session = await store.create(agent)
    first = UserMessage(id="message-1", content=(TextPart("one"),))
    second = AssistantMessage(id="message-2", content=(TextPart("two"),))

    await store.append(session.id, [first], expected_count=0)
    await store.append(session.id, [second], expected_count=1)

    stored = await store.get(session.id)
    assert [m.id for m in stored.messages] == ["message-1", "message-2"]
    assert [m.role for m in stored.messages] == ["user", "assistant"]
    assert [m.text for m in stored.messages] == ["one", "two"]
    # Timestamps are stamped on append.
    assert all(m.created_at is not None for m in stored.messages)


async def test_append_rejects_stale_expected_count(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    session = await store.create(agent)

    with pytest.raises(SessionConflict):
        await store.append(
            session.id,
            [UserMessage(id="m", content=(TextPart("x"),))],
            expected_count=99,
        )


async def test_unknown_session_raises_session_not_found(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    await store.create(agent)

    with pytest.raises(SessionNotFound):
        await store.get("missing")


async def test_append_to_unknown_session_raises_session_not_found(agent: AgentConfig) -> None:
    store = InMemorySessionStore()
    await store.create(agent)

    with pytest.raises(SessionNotFound):
        await store.append(
            "missing",
            [UserMessage(id="m", content=(TextPart("x"),))],
        )


async def test_recall_echoes_query_and_limit() -> None:
    memory = StubMemory()

    records = await memory.search("hello", 3)

    assert len(records) == 1
    assert "hello" in records[0].text
    assert "3" in records[0].text
    assert records == await memory.search("hello", 3)
    assert records == await memory.search(
        "hello", 3, query=MemoryQuery(MemoryContext(project_id="project"), MemoryMode.all)
    )


async def test_remember_writes_nothing() -> None:
    memory = StubMemory()
    before = await memory.search("hello", 3)

    await memory.add(MemoryInput("a fact"))

    assert await memory.search("hello", 3) == before
