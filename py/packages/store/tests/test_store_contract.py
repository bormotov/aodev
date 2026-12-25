"""Protocol contract tests for session stores.

Parametrised over the in-memory and SQLite implementations. Every store must
pass these tests; they assert only what the ``SessionStore`` and ``TurnStore``
protocols promise.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import replace

import pytest
from aodev_core.agent_roles import AgentRole, AgentSettingValues
from aodev_core.authors import builtin_tool_author, client_executor_author, local_human_author
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    DeferredSystemInput,
    GenerationInfo,
    Interruption,
    ParticipantState,
    ReasoningPart,
    SessionAgentMemberConfig,
    SessionSummary,
    SystemMessage,
    TextPart,
    ToolCall,
    ToolMessage,
    Turn,
    TurnExecution,
    Usage,
    UserMessage,
)
from aodev_core.errors import (
    AgentArchived,
    AgentConflict,
    AgentNameConflict,
    AgentNotFound,
    AmbiguousSessionId,
    ParticipantReferenceError,
    RoleArchived,
    RoleNotFound,
    SessionConflict,
    SessionNotFound,
)
from aodev_core.protocols import AgentStore, SessionStore, TurnStore
from aodev_core.user_input import (
    UserInputOutcome,
    UserInputPhase,
    build_user_input_request,
    parse_user_input_submission,
    render_user_input_answer,
    render_user_input_declined,
)
from aodev_store import InMemorySessionStore, SqliteSessionStore

AGENT = AgentConfig(id="agent-1", name="aodev", system_prompt="Be nice.")
OTHER_AGENT = AgentConfig(id="agent-2", name="other")


@pytest.fixture(params=[InMemorySessionStore, SqliteSessionStore], ids=["in-memory", "sqlite"])
async def session_store(
    request: pytest.FixtureRequest, tmp_path
) -> InMemorySessionStore | SqliteSessionStore:
    if request.param is SqliteSessionStore:
        db_path = os.path.join(str(tmp_path), "sessions.db")
        store = request.param(db_path)
    else:
        store = request.param()
    yield store
    await store.aclose()


@pytest.fixture(params=[InMemorySessionStore, SqliteSessionStore], ids=["in-memory", "sqlite"])
async def turn_store(request: pytest.FixtureRequest, tmp_path):
    if request.param is SqliteSessionStore:
        db_path = os.path.join(str(tmp_path), "turns.db")
        store = request.param(db_path)
    else:
        store = request.param()
    yield store
    await store.aclose()


async def _create(store: SessionStore, agent: AgentConfig = AGENT, title: str = "t"):
    return await store.create(agent, title=title)


async def test_session_store_satisfies_the_protocol(session_store: SessionStore) -> None:
    assert isinstance(session_store, SessionStore)


async def test_agent_listing_uses_stable_id_order_and_includes_archived(
    session_store: AgentStore,
) -> None:
    empty = await session_store.list_agents()
    assert not empty.items and empty.cursor is None
    for agent_id in ("c", "a", "b"):
        await session_store.create_agent(Agent(id=agent_id, name=agent_id))
    await session_store.archive_agent("b")

    first = await session_store.list_agents(limit=1)
    assert [agent.id for agent in first.items] == ["a"]
    assert first.cursor is not None
    await session_store.update_agent(replace(first.items[0], name="Renamed"))
    await session_store.archive_agent("a")

    second = await session_store.list_agents(limit=2, cursor=first.cursor)
    assert [(agent.id, agent.archived) for agent in second.items] == [("b", True), ("c", False)]
    assert second.cursor is None
    assert [agent.id for agent in (await session_store.list_agents(limit=200)).items] == [
        "a",
        "b",
        "c",
    ]


@pytest.mark.parametrize("limit", [0, 201])
async def test_agent_listing_rejects_invalid_limits(session_store: AgentStore, limit: int) -> None:
    with pytest.raises(ValueError, match="between 1 and 200"):
        await session_store.list_agents(limit=limit)


async def test_agent_pages_and_selection_use_workspace_eligibility(
    session_store: AgentStore,
) -> None:
    for agent_id, workspace in (("a", None), ("b", "other"), ("c", "local"), ("d", None)):
        await session_store.create_agent(Agent(id=agent_id, name=agent_id, workspace_id=workspace))
    await session_store.archive_agent("c")

    first = await session_store.list_agents(limit=2, workspace_id="local")
    assert [(agent.id, agent.archived) for agent in first.items] == [("a", False), ("c", True)]
    assert first.cursor is not None
    second = await session_store.list_agents(limit=2, cursor=first.cursor, workspace_id="local")
    assert [agent.id for agent in second.items] == ["d"]
    assert second.cursor is None
    assert [agent.id for agent in (await session_store.list_agents()).items] == ["a", "d"]

    assert (await session_store.create_for_agent("a", workspace_id="local")).agent_id == "a"
    assert (await session_store.create_for_agent("b", workspace_id="other")).agent_id == "b"
    with pytest.raises(AgentNotFound):
        await session_store.create_for_agent("b")
    with pytest.raises(AgentNotFound):
        await session_store.create_for_agent("c", workspace_id="other")
    with pytest.raises(AgentArchived):
        await session_store.create_for_agent("c", workspace_id="local")


async def test_inline_sessions_keep_using_global_agents_after_scope_edits(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await session_store.create(AGENT)
    await session_store.patch_agent(AGENT.id, lambda a: replace(a, workspace_id="local"))

    second = await session_store.create(replace(AGENT, system_prompt="Second"))
    assert second.agent is not None and second.agent.workspace_id is None
    assert second.agent_id != first.agent_id
    await session_store.patch_agent(second.agent.id, lambda a: replace(a, workspace_id="local"))

    third = await session_store.create(replace(AGENT, system_prompt="Third"))
    assert third.agent is not None and third.agent.workspace_id is None
    assert third.agent_id not in (first.agent_id, second.agent_id)
    assert (await session_store.create(AGENT)).agent_id == third.agent_id
    assert (await session_store.get(first.id)).agent == replace(AGENT, workspace_id="local")
    assert (await session_store.get(second.id)).agent == replace(second.agent, workspace_id="local")


async def test_managed_agent_names_conflict_only_with_other_active_agents(
    session_store: AgentStore,
) -> None:
    first = await session_store.create_agent(Agent(id="first", name="\u2003Research\t"))
    second = await session_store.create_agent(Agent(id="second", name="research"))
    assert first.name == "Research"

    with pytest.raises(AgentNameConflict):
        await session_store.create_agent(Agent(id="third", name=" Research "))
    with pytest.raises(AgentNameConflict):
        await session_store.patch_agent(second.id, lambda agent: replace(agent, name=" Research "))
    assert await session_store.get_agent(second.id) == second
    with pytest.raises(AgentNotFound):
        await session_store.get_agent("third")

    await session_store.archive_agent(first.id)
    with pytest.raises(AgentArchived):
        await session_store.patch_agent(first.id, lambda agent: replace(agent, name="Renamed"))
    replacement = await session_store.create_agent(Agent(id="third", name=first.name))
    assert replacement.name == first.name and replacement.id != first.id


async def test_competing_managed_creates_cannot_claim_the_same_name(
    session_store: AgentStore,
) -> None:
    # Open the SQLite schema before racing independent write transactions.
    await session_store.list_agents()
    results = await asyncio.gather(
        session_store.create_agent(Agent(id="first", name="Same")),
        session_store.create_agent(Agent(id="second", name=" Same ")),
        return_exceptions=True,
    )
    created = [result for result in results if isinstance(result, Agent)]
    assert len(created) == 1
    assert sum(isinstance(result, AgentNameConflict) for result in results) == 1
    assert list((await session_store.list_agents()).items) == created


async def test_concurrent_agent_patches_preserve_disjoint_changes(
    session_store: AgentStore,
) -> None:
    agent = await session_store.create_agent(Agent(id="agent", name="Original", model="model"))
    await asyncio.gather(
        session_store.patch_agent(agent.id, lambda current: replace(current, model=None)),
        session_store.patch_agent(agent.id, lambda current: replace(current, max_steps=2)),
    )
    merged = replace(agent, model=None, max_steps=2)
    assert await session_store.get_agent(agent.id) == merged

    def fail_validation(current: Agent) -> Agent:
        raise ValueError(f"invalid configuration for {current.id}")

    with pytest.raises(ValueError, match="invalid configuration"):
        await session_store.patch_agent(agent.id, fail_validation)
    assert await session_store.get_agent(agent.id) == merged


async def test_agent_patch_preserves_legacy_duplicates_and_inline_successors(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await session_store.create(AgentConfig(id="inline-first", name="Legacy"))
    second = await session_store.create(AgentConfig(id="inline-second", name="Legacy"))
    assert first.agent is not None and second.agent is not None
    assert first.agent_id != second.agent_id
    updated = await session_store.patch_agent(
        first.agent.id, lambda agent: replace(agent, system_prompt="Updated")
    )
    assert updated.name == "Legacy" and updated.id == first.agent_id
    assert (await session_store.get(first.id)).agent == replace(
        first.agent, system_prompt="Updated"
    )

    await session_store.archive_agent(first.agent.id)
    successor = await session_store.create(first.agent)
    assert successor.agent_id not in {first.agent_id, second.agent_id}
    assert (await session_store.create(first.agent)).agent_id == successor.agent_id


async def test_agent_edits_apply_to_later_sessions(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    assert isinstance(session_store, AgentStore)
    original = Agent(id="research", name="Research", backend_id="original", system_prompt="First")
    assert await session_store.create_agent(original) == original
    with pytest.raises(AgentConflict):
        await session_store.create_agent(original)
    initial = await session_store.create_for_agent(
        original.id, "Initial", backend_models={"original": "default-model"}
    )
    edited = replace(
        original,
        name="Edited",
        backend_id="new",
        model="explicit-model",
        system_prompt="Second",
        max_steps=3,
        project_label="reserved",
    )
    assert await session_store.update_agent(edited) == edited
    assert await session_store.get_agent(edited.id) == edited
    later = await session_store.create_for_agent(
        edited.id, backend_models={"new": "another-default"}
    )

    assert initial.title == "Initial"
    assert initial.agent_id == later.agent_id == original.id
    assert initial.agent == original.snapshot()
    assert (await session_store.get(initial.id)).agent == edited.snapshot()
    assert later.agent == edited.snapshot()
    assert (await session_store.get(later.id)).agent == later.agent
    page = await session_store.list(limit=10, agent_id=original.id)
    assert {summary.id for summary in page.items} == {initial.id, later.id}
    assert {summary.agent_id for summary in page.items} == {original.id}


async def test_agent_archive_and_guarded_delete(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    agent = await session_store.create_agent(Agent(id="agent", name="Example"))
    session = await session_store.create_for_agent(agent.id)
    assert session.agent == agent.snapshot()
    with pytest.raises(AgentConflict):
        await session_store.delete_agent(agent.id)

    archived = await session_store.archive_agent(agent.id)
    assert archived == replace(agent, archived=True)
    assert await session_store.archive_agent(agent.id) == archived
    assert (await session_store.update_agent(replace(agent, name="New name"))).archived
    assert (await session_store.get_agent(agent.id)).archived
    with pytest.raises(AgentArchived):
        await session_store.create_for_agent(agent.id)
    with pytest.raises(AgentConflict):
        await session_store.delete_agent(agent.id)
    assert (await session_store.get(session.id)).agent == replace(agent.snapshot(), name="New name")
    assert len((await session_store.list(limit=10)).items) == 1

    await session_store.delete(session.id)
    await session_store.delete_agent(agent.id)
    with pytest.raises(AgentNotFound):
        await session_store.get_agent(agent.id)
    with pytest.raises(AgentNotFound):
        await session_store.create_for_agent(agent.id)


async def test_inline_creation_updates_the_referenced_agent_configuration(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    other = replace(AGENT, backend_id="other", system_prompt="Different", max_steps=2)
    first = await session_store.create(AGENT)
    second = await session_store.create(other)
    assert first.agent_id == second.agent_id == AGENT.id
    assert first.agent == AGENT
    assert second.agent == other
    assert (await session_store.get_agent(AGENT.id)).snapshot() == other
    assert (await session_store.get(first.id)).agent == other

    await session_store.archive_agent(AGENT.id)
    successor = await session_store.create(other)
    followup = await session_store.create(AGENT)
    assert successor.agent_id is not None and successor.agent_id != AGENT.id
    assert followup.agent_id == successor.agent_id
    assert successor.agent == replace(other, id=successor.agent_id)
    assert followup.agent == replace(AGENT, id=successor.agent_id)
    assert (await session_store.get_agent(successor.agent_id)).snapshot() == followup.agent
    assert (await session_store.get(second.id)).agent == other
    assert {s.id for s in (await session_store.list(limit=10, agent_id=AGENT.id)).items} == {
        first.id,
        second.id,
    }

    await session_store.archive_agent(successor.agent_id)
    replacement = await session_store.create(AGENT)
    assert replacement.agent_id not in (None, AGENT.id, successor.agent_id)


async def test_existing_session_resolves_live_agent_and_skills(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    from aodev_core.domain import Skill

    skill = Skill("live-skill", "Initial", "Use initially", "Initial body")
    await session_store.create_skill(skill)
    agent = await session_store.create_agent(
        Agent("live-agent", "Live", system_prompt="Initial prompt", skill_ids=(skill.id,))
    )
    session = await session_store.create_for_agent(agent.id)
    message = UserMessage(id="live-message", content=(TextPart("history"),))
    await session_store.append(session.id, [message], expected_count=0)

    await session_store.patch_agent(
        agent.id, lambda current: replace(current, system_prompt="Updated prompt")
    )
    await session_store.patch_skill(skill.id, lambda current: replace(current, body="Updated body"))

    resolved = await session_store.get(session.id)
    assert resolved.agent_id == agent.id
    assert resolved.agent is not None
    assert resolved.agent.system_prompt == "Updated prompt"
    assert resolved.agent.skills[0].body == "Updated body"
    assert [(item.id, item.text) for item in resolved.messages] == [("live-message", "history")]
    assert resolved.messages[0].author == message.author


async def test_reusing_a_deleted_agent_id_does_not_restore_its_successor_role(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    await session_store.create(AGENT)
    await session_store.archive_agent(AGENT.id)
    successor = await session_store.create(AGENT)
    assert successor.agent_id is not None and successor.agent_id != AGENT.id
    await session_store.delete(successor.id)
    await session_store.delete_agent(successor.agent_id)
    await session_store.create_agent(Agent(id=successor.agent_id, name="An independent agent"))

    next_session = await session_store.create(AGENT)
    assert next_session.agent_id not in (None, AGENT.id, successor.agent_id)


async def test_create_then_get_returns_the_same_session(session_store: SessionStore) -> None:
    created = await _create(session_store, title="My Session")

    assert created.id
    assert created.title == "My Session"
    fetched = await session_store.get(created.id)
    assert fetched.id == created.id
    assert fetched.agent == AGENT
    assert fetched.title == "My Session"


async def test_append_preserves_order(session_store: SessionStore) -> None:
    session = await _create(session_store)
    messages = [
        UserMessage(id="message-1", content=(TextPart("one"),)),
        AssistantMessage(id="message-2", content=(TextPart("two"),)),
    ]

    await session_store.append(session.id, messages[:1], expected_count=0)
    await session_store.append(session.id, messages[1:], expected_count=1)

    stored = await session_store.get(session.id)
    assert [(m.role, m.content) for m in stored.messages] == [(m.role, m.content) for m in messages]


async def test_append_rejects_stale_expected_count(session_store: SessionStore) -> None:
    session = await _create(session_store)

    with pytest.raises(SessionConflict):
        await session_store.append(
            session.id,
            [UserMessage(id="m", content=(TextPart("x"),))],
            expected_count=99,
        )


async def test_unknown_session_raises_session_not_found(session_store: SessionStore) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.get("missing")


async def test_append_to_unknown_session_raises_session_not_found(
    session_store: SessionStore,
) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.append(
            "missing",
            [UserMessage(id="m", content=(TextPart("x"),))],
        )


async def test_list_is_newest_updated_first(session_store: SessionStore) -> None:
    first = await _create(session_store, title="first")
    second = await _create(session_store, title="second")

    page = await session_store.list(limit=10)
    ids = [item.id for item in page.items]
    assert ids == [second.id, first.id]


async def test_list_filters_by_agent(session_store: SessionStore) -> None:
    await _create(session_store, agent=AGENT, title="agent one")
    await _create(session_store, agent=OTHER_AGENT, title="agent two")

    page = await session_store.list(limit=10, agent_id=AGENT.id)
    assert all(item.agent_id == AGENT.id for item in page.items)
    assert {item.title for item in page.items} == {"agent one"}


async def test_list_uses_opaque_cursor(session_store: SessionStore) -> None:
    created = [await _create(session_store, title=f"s{i}") for i in range(5)]

    all_ids: set[str] = set()
    cursor: str | None = None
    while True:
        page = await session_store.list(limit=2, cursor=cursor)
        all_ids.update(item.id for item in page.items)
        if page.cursor is None:
            break
        cursor = page.cursor

    assert all_ids == {item.id for item in created}


async def test_list_summary_carries_session_fields(session_store: SessionStore) -> None:
    created = await _create(session_store, title="summary title")

    page = await session_store.list(limit=10)
    summary = next(item for item in page.items if item.id == created.id)
    assert isinstance(summary, SessionSummary)
    assert summary.id == created.id
    assert summary.agent_id == AGENT.id
    assert summary.title == "summary title"
    assert summary.created_at
    assert summary.updated_at
    assert summary.message_count == 0


async def test_set_title(session_store: SessionStore) -> None:
    created = await _create(session_store, title="old")

    await session_store.set_title(created.id, "new")
    assert (await session_store.get(created.id)).title == "new"


async def test_set_title_unknown_session_raises(session_store: SessionStore) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.set_title("missing", "new")


async def test_delete_removes_session(session_store: SessionStore) -> None:
    created = await _create(session_store)

    await session_store.delete(created.id)
    with pytest.raises(SessionNotFound):
        await session_store.get(created.id)


async def test_delete_unknown_session_raises(session_store: SessionStore) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.delete("missing")


async def test_resolve_id_unique_prefix(session_store: SessionStore) -> None:
    created = await _create(session_store)

    resolved = await session_store.resolve_id(created.id[:4])
    assert resolved == created.id


async def test_resolve_id_ambiguous_prefix(session_store: SessionStore) -> None:
    await _create(session_store, title="a")
    await _create(session_store, title="b")

    # The empty prefix matches every session, so with two sessions it is ambiguous.
    with pytest.raises(AmbiguousSessionId):
        await session_store.resolve_id("")


async def test_resolve_id_unknown_prefix_raises(session_store: SessionStore) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.resolve_id("nope")


async def test_close_is_idempotent(session_store: SessionStore) -> None:
    await session_store.aclose()
    await session_store.aclose()  # must not raise


async def test_atomic_append(session_store: SessionStore) -> None:
    session = await _create(session_store)
    messages = [
        UserMessage(id="m-1", content=(TextPart("one"),)),
        AssistantMessage(id="m-2", content=(TextPart("two"),)),
    ]
    await session_store.append(session.id, messages, expected_count=0)
    stored = await session_store.get(session.id)
    assert [(m.role, m.content) for m in stored.messages] == [(m.role, m.content) for m in messages]


async def test_list_messages_returns_messages_in_order(session_store: SessionStore) -> None:
    session = await _create(session_store)
    messages = [
        UserMessage(id="m-1", content=(TextPart("one"),)),
        AssistantMessage(id="m-2", content=(TextPart("two"),)),
        ToolMessage(id="m-3", content=(TextPart("three"),), tool_call_id="call-1"),
    ]
    await session_store.append(session.id, messages[:1], expected_count=0)
    await session_store.append(session.id, messages[1:], expected_count=1)

    page = await session_store.list_messages(session.id, limit=10)
    assert [m.id for m in page.items] == ["m-1", "m-2", "m-3"]
    assert page.cursor is None


async def test_list_messages_is_cursor_paginated(session_store: SessionStore) -> None:
    session = await _create(session_store)
    messages = [UserMessage(id=f"m-{i}", content=(TextPart(str(i)),)) for i in range(6)]
    await session_store.append(session.id, messages, expected_count=0)

    all_ids: list[str] = []
    cursor: str | None = None
    while True:
        page = await session_store.list_messages(session.id, limit=2, cursor=cursor)
        all_ids.extend(m.id for m in page.items)
        if page.cursor is None:
            break
        cursor = page.cursor

    assert all_ids == [m.id for m in messages]


async def test_list_messages_cursor_resumes_after_last_page_item(
    session_store: SessionStore,
) -> None:
    session = await _create(session_store)
    await session_store.append(
        session.id,
        [UserMessage(id=f"m-{i}", content=(TextPart(str(i)),)) for i in range(4)],
        expected_count=0,
    )
    first = await session_store.list_messages(session.id, limit=2)
    assert first.cursor is not None
    second = await session_store.list_messages(session.id, limit=2, cursor=first.cursor)
    assert [m.id for m in second.items] == ["m-2", "m-3"]
    assert second.cursor is None


async def test_list_messages_visible_filter_precedes_pagination(
    session_store: SessionStore,
) -> None:
    session = await _create(session_store)
    messages = [
        UserMessage(id="visible-1", content=(TextPart("one"),)),
        AssistantMessage(id="hidden-missing", content=()),
        AssistantMessage(
            id="hidden-empty-reasoning",
            content=(ReasoningPart(" \n\t "),),
            generation=GenerationInfo(backend_id="stub", finish_reason="stop"),
        ),
        AssistantMessage(
            id="hidden-stop",
            content=(),
            generation=GenerationInfo(backend_id="stub", finish_reason=" stop "),
        ),
        AssistantMessage(
            id="visible-tool",
            content=(),
            tool_calls=(ToolCall(id="call-empty", name="echo"),),
        ),
        AssistantMessage(
            id="visible-usage",
            content=(),
            generation=GenerationInfo(backend_id="stub", usage=Usage(prompt_tokens=1)),
        ),
        AssistantMessage(
            id="visible-reason",
            content=(),
            generation=GenerationInfo(backend_id="stub", finish_reason="length"),
        ),
        AssistantMessage(
            id="hidden-zero",
            content=(),
            generation=GenerationInfo(
                backend_id="stub", finish_reason="", usage=Usage(prompt_tokens=0)
            ),
        ),
    ]
    await session_store.append(session.id, messages, expected_count=0)

    page = await session_store.list_messages(session.id, 1, visible_only=True)
    assert [message.id for message in page.items] == ["visible-1"]
    assert page.cursor is not None
    page = await session_store.list_messages(session.id, 1, page.cursor, visible_only=True)
    assert [message.id for message in page.items] == ["visible-tool"]
    assert page.cursor is not None
    page = await session_store.list_messages(session.id, 10, page.cursor, visible_only=True)
    assert [message.id for message in page.items] == ["visible-usage", "visible-reason"]
    assert page.cursor is None

    # Filtering is opt-in: runtime and diagnostic reads retain every stored row.
    ordinary = await session_store.list_messages(session.id, 20)
    assert [message.id for message in ordinary.items] == [message.id for message in messages]


async def test_list_messages_unknown_session_raises(session_store: SessionStore) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.list_messages("missing", limit=10)


async def test_append_returns_stored_messages_with_ids_and_timestamps(
    session_store: SessionStore,
) -> None:
    session = await _create(session_store)
    messages = [UserMessage(id="m-1", content=(TextPart("one"),))]
    stored = await session_store.append(session.id, messages, expected_count=0)
    assert [m.id for m in stored] == ["m-1"]
    assert stored[0].created_at is not None


# -- authors -------------------------------------------------------------

HUMAN_AUTHOR = Author(kind="human", id="local-human")
AGENT_AUTHOR = Author(kind="agent", id="agent-1")
TOOL_AUTHOR = Author(kind="tool", id="builtin_echo_0123456789abcdef")


async def test_append_preserves_authors(session_store: SessionStore) -> None:
    session = await _create(session_store)
    messages = [
        UserMessage(id="m-1", content=(TextPart("one"),), author=HUMAN_AUTHOR),
        AssistantMessage(id="m-2", content=(TextPart("two"),), author=AGENT_AUTHOR),
        ToolMessage(
            id="m-3", content=(TextPart("three"),), tool_call_id="call-1", author=TOOL_AUTHOR
        ),
    ]

    await session_store.append(session.id, messages, expected_count=0)

    stored = await session_store.get(session.id)
    assert [m.author for m in stored.messages] == [HUMAN_AUTHOR, AGENT_AUTHOR, TOOL_AUTHOR]


async def test_append_returns_stored_messages_with_their_authors(
    session_store: SessionStore,
) -> None:
    session = await _create(session_store)
    messages = [UserMessage(id="m-1", content=(TextPart("one"),), author=HUMAN_AUTHOR)]

    stored = await session_store.append(session.id, messages, expected_count=0)

    assert stored[0].author == HUMAN_AUTHOR


async def test_list_messages_preserves_authors_across_pages(
    session_store: SessionStore,
) -> None:
    session = await _create(session_store)
    messages = [
        UserMessage(id=f"m-{index}", content=(TextPart(str(index)),), author=HUMAN_AUTHOR)
        for index in range(4)
    ]
    await session_store.append(session.id, messages, expected_count=0)

    authors: list[Author | None] = []
    cursor: str | None = None
    while True:
        page = await session_store.list_messages(session.id, limit=2, cursor=cursor)
        authors.extend(message.author for message in page.items)
        if page.cursor is None:
            break
        cursor = page.cursor

    assert authors == [HUMAN_AUTHOR] * 4


async def test_author_survives_alongside_typed_content_and_linkage(
    session_store: SessionStore,
) -> None:
    session = await _create(session_store)
    call = ToolCall(id="call-1", name="echo", arguments={"text": "hi"}, label="echo target")
    messages = [
        UserMessage(id="m-1", content=(TextPart("one"),), author=HUMAN_AUTHOR),
        AssistantMessage(
            id="m-2",
            content=(ReasoningPart("because"), TextPart("two")),
            tool_calls=(call,),
            generation=GenerationInfo(backend_id="stub", model="stub-model"),
            author=AGENT_AUTHOR,
        ),
        ToolMessage(
            id="m-3", content=(TextPart("three"),), tool_call_id="call-1", author=TOOL_AUTHOR
        ),
    ]

    await session_store.append(session.id, messages, expected_count=0)

    stored = await session_store.get(session.id)
    assistant = stored.messages[1]
    tool = stored.messages[2]
    assert assistant.author == AGENT_AUTHOR
    assert assistant.content == (ReasoningPart("because"), TextPart("two"))
    assert assistant.tool_calls == (call,)
    assert assistant.generation == GenerationInfo(backend_id="stub", model="stub-model")
    assert tool.author == TOOL_AUTHOR
    assert tool.tool_call_id == "call-1"


async def test_interrupted_assistant_message_round_trips(session_store: SessionStore) -> None:
    session = await _create(session_store)
    interruption = Interruption(
        kind="repetition_detected", part="reasoning", sample="| row | value |"
    )
    partial = (ReasoningPart("| row | value |" * 9), TextPart("stopped"))
    await session_store.append(
        session.id,
        [
            UserMessage(id="m-1", content=(TextPart("go"),), author=HUMAN_AUTHOR),
            AssistantMessage(
                id="m-2",
                content=partial,
                generation=GenerationInfo(
                    backend_id="stub",
                    finish_reason="interrupted",
                    interruption=interruption,
                ),
                author=AGENT_AUTHOR,
            ),
        ],
        expected_count=0,
    )

    stored = await session_store.get(session.id)
    assistant = stored.messages[1]
    assert assistant.content == partial
    generation = assistant.generation
    assert generation is not None
    assert generation.finish_reason == "interrupted"
    assert generation.interruption == interruption
    assert generation.model is None
    assert generation.usage is None

    # The same record is served through paginated reads.
    first = await session_store.list_messages(session.id, limit=1)
    assert first.items[0].id == "m-1"
    second = await session_store.list_messages(session.id, limit=10, cursor=first.cursor)
    assert second.items[0].id == "m-2"
    assert second.items[0].generation == generation


def _interrupted_partial(message_id: str = "m-2") -> AssistantMessage:
    return AssistantMessage(
        id=message_id,
        content=(TextPart("partial answer"),),
        generation=GenerationInfo(
            backend_id="stub",
            finish_reason="interrupted",
            interruption=Interruption(kind="repetition_detected", part="text", sample="abcd"),
        ),
        author=AGENT_AUTHOR,
    )


async def _prepared_store(session_store, *, turn_id: str = "turn-1"):
    session = await _create(session_store)
    await session_store.append(
        session.id,
        [UserMessage(id="m-1", content=(TextPart("go"),), author=HUMAN_AUTHOR)],
        expected_count=0,
    )
    await session_store.create_turn(
        Turn(
            id=turn_id,
            session_id=session.id,
            status="running",
            started_at="2026-11-11T15:30:00Z",
            backend_id="stub",
            execution=TurnExecution(
                session.agent_participant.id,
                model="chosen-model",
                role_ids=("role-1",),
                role_values=AgentSettingValues(tools={"memory_read": True}),
            ),
        )
    )
    return session


async def test_finalize_interruption_commits_both_writes_once(session_store) -> None:
    session = await _prepared_store(session_store)
    admitted = await session_store.get_turn("turn-1")
    assert admitted is not None and admitted.execution is not None

    committed = await session_store.finalize_interruption(
        "turn-1",
        session_id=session.id,
        message=_interrupted_partial(),
        expected_count=1,
        detail="stopped after 8 copies of a 128-character fragment",
        finished_at="2026-11-11T15:31:00Z",
        source=AGENT_AUTHOR,
    )
    assert committed is True

    stored = await session_store.get(session.id)
    assert [item.id for item in stored.messages] == ["m-1", "m-2"]
    assert [item.turn_id for item in stored.messages] == [None, "turn-1"]
    assert stored.messages[1].generation == GenerationInfo(
        backend_id="stub",
        finish_reason="interrupted",
        interruption=Interruption(
            kind="repetition_detected", part="text", sample="abcd", turn_id="turn-1"
        ),
    )
    turn = await session_store.get_turn("turn-1")
    assert turn is not None
    assert turn.status == "failed"
    assert turn.reason == "repetition_detected"
    assert turn.execution == admitted.execution
    assert turn.execution.role_values == AgentSettingValues(tools={"memory_read": True})
    assert turn.error_kind is None
    assert turn.detail == "stopped after 8 copies of a 128-character fragment"
    assert turn.finished_at == "2026-11-11T15:31:00Z"
    assert turn.source == AGENT_AUTHOR

    # A retried finalization is observed once: no second message, no new outcome.
    retried = await session_store.finalize_interruption(
        "turn-1",
        session_id=session.id,
        message=_interrupted_partial(),
        expected_count=1,
        detail="stopped after 8 copies of a 128-character fragment",
        finished_at="2026-11-11T15:32:00Z",
        source=AGENT_AUTHOR,
    )
    assert retried is False
    stored = await session_store.get(session.id)
    assert [item.id for item in stored.messages] == ["m-1", "m-2"]
    turn = await session_store.get_turn("turn-1")
    assert turn.finished_at == "2026-11-11T15:31:00Z"
    # A competing terminal transition cannot overwrite the outcome either.
    assert not await session_store.finish_turn("turn-1", status="cancelled")


async def test_participant_state_membership_isolation(session_store) -> None:
    left = await _create(session_store)
    right = await _create(session_store)
    assert left.agent_participant is not None and right.agent_participant is not None
    assert left.user_participant is not None
    assert await session_store.get_participant_state(left.id, left.agent_participant.id) == (
        ParticipantState()
    )
    assert await session_store.get_participant_state(left.id, left.user_participant.id) == (
        ParticipantState()
    )
    with pytest.raises(ParticipantReferenceError):
        await session_store.get_participant_state(left.id, right.agent_participant.id)
    with pytest.raises(SessionNotFound):
        await session_store.get_participant_state("missing", right.agent_participant.id)


async def test_group_creation_is_ordered_atomic_and_keeps_separate_roles(session_store) -> None:
    first_agent = await session_store.create_agent(Agent("group-agent", "Shared agent"))
    first_role = await session_store.create_role(AgentRole("group-role-a", "Role A"))
    second_role = await session_store.create_role(AgentRole("group-role-b", "Role B"))
    created = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(first_agent.id, " Writer ", (first_role.id,)),
            SessionAgentMemberConfig(first_agent.id, "Reviewer", (second_role.id,)),
        ),
        title="Compare",
    )
    assert [member.kind for member in created.participants] == ["user", "agent", "agent"]
    first, second = created.agent_participants
    assert [first.display_name, second.display_name] == ["Writer", "Reviewer"]
    assert first.id != second.id
    assert first.agent_id == second.agent_id == first_agent.id
    assert first.role_ids == (first_role.id,)
    assert second.role_ids == (second_role.id,)
    assert created.role_ids == (first_role.id,)
    reopened = await session_store.get(created.id)
    assert reopened.participants == created.participants

    before = await session_store.list(limit=200)
    archived = await session_store.create_role(AgentRole("group-role-archived", "Archived"))
    await session_store.archive_role(archived.id)
    with pytest.raises(RoleArchived):
        await session_store.create_group_for_agents(
            (
                SessionAgentMemberConfig(first_agent.id, "Valid", (first_role.id,)),
                SessionAgentMemberConfig(first_agent.id, "Invalid", (archived.id,)),
            )
        )
    after = await session_store.list(limit=200)
    assert {item.id for item in after.items} == {item.id for item in before.items}


async def test_group_creation_rejects_bounds_and_normalized_duplicate_names(session_store) -> None:
    agent = await session_store.create_agent(Agent("group-bounds-agent", "Agent"))
    with pytest.raises(ValueError, match="one to four"):
        await session_store.create_group_for_agents(())
    repeated = tuple(SessionAgentMemberConfig(agent.id, f"Agent {index}") for index in range(5))
    with pytest.raises(ValueError, match="one to four"):
        await session_store.create_group_for_agents(repeated)
    with pytest.raises(ValueError, match="display names must be distinct"):
        await session_store.create_group_for_agents(
            (
                SessionAgentMemberConfig(agent.id, " Writer "),
                SessionAgentMemberConfig(agent.id, "writer"),
            )
        )


async def test_group_history_preserves_tool_owners_for_repeated_agent(session_store) -> None:
    agent = await session_store.create_agent(Agent("shared-agent", "Shared"))
    session = await session_store.create_group_for_agents(
        tuple(SessionAgentMemberConfig(agent.id, name) for name in ("First", "Second"))
    )
    owners = [member.id for member in session.agent_participants]
    for index, owner in enumerate(owners):
        call = ToolCall(id="ask", name="ask_user", participant_id=owner)
        await session_store.append(
            session.id,
            [
                AssistantMessage(f"ask-{index}", (), tool_calls=(call,), participant_id=owner),
                ToolMessage(
                    id=f"reply-{index}",
                    content=(TextPart("answer"),),
                    tool_call_id=call.id,
                    participant_id=owner,
                ),
            ],
            expected_count=index * 2,
        )

    history = await session_store.get(session.id)
    page = await session_store.list_messages(session.id, limit=10)
    for messages in (history.messages, page.items):
        assert [m.participant_id for m in messages] == [owner for owner in owners for _ in range(2)]
        assert [m.tool_calls[0].participant_id for m in messages[::2]] == owners


async def test_group_admission_commits_input_selection_and_ordered_queue(session_store) -> None:
    agent = await session_store.create_agent(Agent("group-admission-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "Writer"),
            SessionAgentMemberConfig(agent.id, "Reviewer"),
            SessionAgentMemberConfig(agent.id, "Editor"),
        )
    )
    first, reviewer, editor = created.agent_participants
    selected = (reviewer.id, editor.id)
    message = UserMessage(
        "shared-input", (TextPart("Compare this"),), participant_id=created.user_participant.id
    )
    active = Turn(
        "group-active",
        created.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=reviewer.id,
    )
    waiting = Turn(
        "group-waiting",
        created.id,
        "pending",
        input_message_id=message.id,
        participant_id=editor.id,
    )

    await session_store.admit_group_turn(
        active, message, expected_count=0, recipient_ids=selected, queued_turns=(waiting,)
    )

    stored = await session_store.get(created.id)
    assert [item.id for item in stored.messages] == [message.id]
    assert stored.messages[0].turn_id == active.id
    assert stored.selected_participant_ids == selected
    assert stored.pending_turns == (waiting,)
    assert await session_store.get_turn(active.id) == active


async def test_group_mention_override_persists_addressing_without_updating_default(
    session_store,
) -> None:
    agent = await session_store.create_agent(Agent("group-mention-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "A"),
            SessionAgentMemberConfig(agent.id, "B"),
            SessionAgentMemberConfig(agent.id, "C"),
        )
    )
    first, second, third = created.agent_participants
    original_default = (first.id,)
    default_message = UserMessage(
        "default-input", (TextPart("Remember A"),), participant_id=created.user_participant.id
    )
    default_turn = Turn(
        "default-turn",
        created.id,
        "running",
        input_message_id=default_message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=first.id,
    )
    await session_store.admit_group_turn(
        default_turn,
        default_message,
        expected_count=0,
        recipient_ids=original_default,
        queued_turns=(),
    )
    await session_store.finish_turn(default_turn.id, status="finished")
    message = UserMessage(
        "mention-input",
        (TextPart("@B"),),
        participant_id=created.user_participant.id,
        addressed_participant_ids=(second.id,),
        mentions_applied=True,
    )
    active = Turn(
        "mention-active",
        created.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=second.id,
    )

    await session_store.admit_group_turn(
        active,
        message,
        expected_count=1,
        recipient_ids=(second.id,),
        queued_turns=(),
        update_default=False,
    )

    restored = await session_store.get(created.id)
    assert restored.selected_participant_ids == original_default
    assert restored.messages[1].addressed_participant_ids == (second.id,)
    assert restored.messages[1].mentions_applied is True
    if isinstance(session_store, SqliteSessionStore):
        path = session_store.db_path
        await session_store.aclose()
        reopened = SqliteSessionStore(path)
        after_restart = await reopened.get(created.id)
        assert after_restart.selected_participant_ids == original_default
        assert after_restart.messages[1].addressed_participant_ids == (second.id,)
        await reopened.aclose()


async def test_group_admission_race_has_one_winner_and_invalid_queue_is_atomic(
    session_store,
) -> None:
    agent = await session_store.create_agent(Agent("group-race-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (SessionAgentMemberConfig(agent.id, "A"), SessionAgentMemberConfig(agent.id, "B"))
    )
    first, second = created.agent_participants

    def candidate(turn_id: str, message_id: str, recipient: str):
        message = UserMessage(
            message_id, (TextPart(message_id),), participant_id=created.user_participant.id
        )
        turn = Turn(
            turn_id,
            created.id,
            "running",
            input_message_id=message_id,
            started_at="2026-12-24T00:00:00Z",
            participant_id=recipient,
        )
        return session_store.admit_group_turn(
            turn, message, expected_count=0, recipient_ids=(recipient,), queued_turns=()
        )

    results = await asyncio.gather(
        candidate("race-left", "question-left", first.id),
        candidate("race-right", "question-right", second.id),
        return_exceptions=True,
    )
    assert sum(result is None for result in results) == 1
    stored = await session_store.get(created.id)
    assert len(stored.messages) == 1
    assert len(stored.selected_participant_ids) == 1
    assert (
        sum(
            [
                await session_store.get_turn(turn_id) is not None
                for turn_id in ("race-left", "race-right")
            ]
        )
        == 1
    )

    other = await session_store.create_group_for_agents(
        (SessionAgentMemberConfig(agent.id, "One"), SessionAgentMemberConfig(agent.id, "Two"))
    )
    one, _two = other.agent_participants
    invalid_message = UserMessage(
        "invalid-input", (TextPart("Input"),), participant_id=other.user_participant.id
    )
    invalid = Turn(
        "invalid-active",
        other.id,
        "running",
        input_message_id=invalid_message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=one.id,
    )
    invalid_wait = Turn(
        "invalid-wait",
        other.id,
        "pending",
        input_message_id=invalid_message.id,
        participant_id="not-a-member",
    )
    with pytest.raises(ValueError, match="waiting turns"):
        await session_store.admit_group_turn(
            invalid,
            invalid_message,
            expected_count=0,
            recipient_ids=(one.id, other.agent_participants[1].id),
            queued_turns=(invalid_wait,),
        )
    untouched = await session_store.get(other.id)
    assert untouched.messages == ()
    assert untouched.selected_participant_ids == tuple(item.id for item in other.agent_participants)
    assert await session_store.get_turn(invalid.id) is None


async def test_system_input_inbox_is_ordered_idempotent_and_durable(session_store) -> None:
    agent = await session_store.create_agent(Agent("system-inbox-agent", "Agent"))
    session = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
        )
    )
    first = DeferredSystemInput(
        "delivery-1", session.id, "notice one", Author("system", "feed"), "t1"
    )
    second = DeferredSystemInput(
        "delivery-2", session.id, "notice two", Author("system", "feed"), "t2"
    )
    assert await session_store.enqueue_system_input(first)
    assert not await session_store.enqueue_system_input(first)
    assert await session_store.enqueue_system_input(second)
    assert await session_store.pending_system_inputs(session.id) == (first, second)
    assert await session_store.mark_system_input_delivered(session.id, first.delivery_id, "t3")
    assert not await session_store.mark_system_input_delivered(session.id, first.delivery_id, "t4")
    assert await session_store.pending_system_inputs(session.id) == (second,)
    if isinstance(session_store, SqliteSessionStore):
        path = session_store.db_path
        await session_store.aclose()
        reopened = SqliteSessionStore(path)
        assert await reopened.pending_system_inputs(session.id) == (second,)
        await reopened.aclose()


async def test_stop_group_message_keeps_partial_and_cancels_waiters(session_store) -> None:
    agent = await session_store.create_agent(Agent("group-stop-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
            SessionAgentMemberConfig(agent.id, "Third"),
        )
    )
    first, second, third = created.agent_participants
    message = UserMessage(
        "stop-input", (TextPart("Question"),), participant_id=created.user_participant.id
    )
    active = Turn(
        "stop-active",
        created.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=first.id,
    )
    waiting = (
        Turn(
            "stop-second",
            created.id,
            "pending",
            input_message_id=message.id,
            participant_id=second.id,
        ),
        Turn(
            "stop-third",
            created.id,
            "pending",
            input_message_id=message.id,
            participant_id=third.id,
        ),
    )
    await session_store.admit_group_turn(
        active,
        message,
        expected_count=0,
        recipient_ids=(first.id, second.id, third.id),
        queued_turns=waiting,
    )
    partial = AssistantMessage(
        "partial-answer", (TextPart("Partial text"),), participant_id=first.id, turn_id=active.id
    )
    finished_at = "2026-12-24T00:00:01Z"

    assert await session_store.stop_group_message(
        created.id, message.id, active.id, partial_message=partial, finished_at=finished_at
    )
    assert not await session_store.stop_group_message(
        created.id, message.id, active.id, partial_message=partial, finished_at=finished_at
    )
    stored = await session_store.get(created.id)
    assert [item.id for item in stored.messages] == [message.id, partial.id]
    assert (await session_store.get_turn(active.id)).status == "cancelled"
    assert [item.id for item in stored.cancelled_turns] == [item.id for item in waiting]
    assert all(
        item.started_at is None and item.execution is None for item in stored.cancelled_turns
    )


async def test_stop_group_message_rejects_invalid_partial_without_mutation(session_store) -> None:
    agent = await session_store.create_agent(Agent("group-stop-invalid-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (SessionAgentMemberConfig(agent.id, "First"), SessionAgentMemberConfig(agent.id, "Second"))
    )
    first, second = created.agent_participants
    message = UserMessage(
        "stop-invalid-input", (TextPart("Question"),), participant_id=created.user_participant.id
    )
    active = Turn(
        "stop-invalid-active",
        created.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=first.id,
    )
    waiting = Turn(
        "stop-invalid-wait",
        created.id,
        "pending",
        input_message_id=message.id,
        participant_id=second.id,
    )
    await session_store.admit_group_turn(
        active,
        message,
        expected_count=0,
        recipient_ids=(first.id, second.id),
        queued_turns=(waiting,),
    )
    invalid = AssistantMessage(
        "private-only", (ReasoningPart("private"),), participant_id=first.id, turn_id=active.id
    )
    with pytest.raises(ValueError, match="visible text"):
        await session_store.stop_group_message(
            created.id,
            message.id,
            active.id,
            partial_message=invalid,
            finished_at="2026-12-24T00:00:01Z",
        )
    stored = await session_store.get(created.id)
    assert [item.id for item in stored.messages] == [message.id]
    assert (await session_store.get_turn(active.id)).status == "running"
    assert stored.pending_turns == (waiting,)


async def test_group_handoff_claims_next_turn_in_order(session_store) -> None:
    agent = await session_store.create_agent(Agent("group-handoff-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
            SessionAgentMemberConfig(agent.id, "Third"),
        )
    )
    first, second, third = created.agent_participants
    message = UserMessage(
        "handoff-input", (TextPart("Question"),), participant_id=created.user_participant.id
    )
    active = Turn(
        "handoff-active",
        created.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=first.id,
    )
    waiting = (
        Turn(
            "handoff-second",
            created.id,
            "pending",
            input_message_id=message.id,
            participant_id=second.id,
        ),
        Turn(
            "handoff-third",
            created.id,
            "pending",
            input_message_id=message.id,
            participant_id=third.id,
        ),
    )
    await session_store.admit_group_turn(
        active,
        message,
        expected_count=0,
        recipient_ids=(first.id, second.id, third.id),
        queued_turns=waiting,
    )
    next_turn = await session_store.handoff_group_turn(
        active.id,
        status="failed",
        reason="backend_error",
        finished_at="2026-12-24T00:00:01Z",
        next_started_at="2026-12-24T00:00:02Z",
    )
    assert next_turn is not None
    assert next_turn.id == waiting[0].id
    assert next_turn.status == "running"
    assert next_turn.started_at == "2026-12-24T00:00:02Z"
    stored = await session_store.get(created.id)
    assert stored.pending_turns == (waiting[1],)
    assert (
        await session_store.handoff_group_turn(
            active.id,
            status="finished",
            finished_at="2026-12-24T00:00:03Z",
            next_started_at="2026-12-24T00:00:04Z",
        )
        is None
    )


async def test_reconcile_group_turns_closes_active_and_queued_work_idempotently(
    session_store,
) -> None:
    agent = await session_store.create_agent(Agent("group-recovery-agent", "Agent"))
    created = await session_store.create_group_for_agents(
        (
            SessionAgentMemberConfig(agent.id, "First"),
            SessionAgentMemberConfig(agent.id, "Second"),
            SessionAgentMemberConfig(agent.id, "Third"),
        )
    )
    first, second, third = created.agent_participants
    message = UserMessage(
        "recovery-input", (TextPart("Question"),), participant_id=created.user_participant.id
    )
    active = Turn(
        "recovery-active",
        created.id,
        "running",
        input_message_id=message.id,
        started_at="2026-12-24T00:00:00Z",
        participant_id=first.id,
    )
    queued = (
        Turn(
            "recovery-second",
            created.id,
            "pending",
            input_message_id=message.id,
            participant_id=second.id,
        ),
        Turn(
            "recovery-third",
            created.id,
            "pending",
            input_message_id=message.id,
            participant_id=third.id,
        ),
    )
    await session_store.admit_group_turn(
        active,
        message,
        expected_count=0,
        recipient_ids=(first.id, second.id, third.id),
        queued_turns=queued,
    )
    await session_store.append(
        created.id,
        [
            AssistantMessage(
                "saved-answer",
                (TextPart("Committed answer"),),
                participant_id=first.id,
                turn_id=active.id,
            )
        ],
    )
    next_turn = await session_store.handoff_group_turn(
        active.id,
        status="finished",
        finished_at="2026-12-24T00:00:01Z",
        next_started_at="2026-12-24T00:00:02Z",
    )
    assert next_turn is not None and next_turn.id == queued[0].id

    recovered = await session_store.reconcile_group_turns(
        reason="server_restarted",
        detail="server restarted",
        finished_at="2026-12-24T00:00:03Z",
        source=Author(kind="system", id="server"),
    )
    assert recovered == 1
    assert (
        await session_store.reconcile_group_turns(
            reason="server_restarted",
            detail="server restarted",
            finished_at="2026-12-24T00:00:04Z",
            source=Author(kind="system", id="server"),
        )
        == 0
    )
    stored = await session_store.get(created.id)
    assert stored.selected_participant_ids == tuple(item.id for item in created.agent_participants)
    assert [item.id for item in stored.messages] == [message.id, "saved-answer"]
    assert stored.pending_turns == ()
    assert {item.id for item in stored.cancelled_turns} == {queued[1].id}
    assert (await session_store.get_turn(queued[0].id)).reason == "server_restarted"


async def test_model_step_accounting_is_atomic_and_counts_each_step_once(session_store) -> None:
    session = await _create(session_store)
    actor_id = session.agent_participant.id
    message = AssistantMessage(
        "first",
        (),
        participant_id=actor_id,
        generation=GenerationInfo(backend_id="stub", usage=Usage(prompt_tokens=4)),
    )
    kwargs = {"expected_count": 0, "context_size_bytes": 13}
    with pytest.raises(SessionConflict):
        await session_store.append_model_step(
            session.id, "run", 1, message, expected_count=1, context_size_bytes=99
        )
    assert await session_store.get_participant_state(session.id, actor_id) == ParticipantState()
    await session_store.append_model_step(session.id, "run", 1, message, **kwargs)
    with pytest.raises(SessionConflict):
        await session_store.append_model_step(
            session.id, "run", 1, message, expected_count=1, context_size_bytes=99
        )
    state = await session_store.get_participant_state(session.id, actor_id)
    assert state.usage == Usage(prompt_tokens=4)
    assert state.context_size_bytes == 13

    await session_store.append_model_step(
        session.id,
        "run",
        3,
        replace(
            message,
            id="resumed",
            generation=GenerationInfo("stub", usage=Usage(completion_tokens=7)),
        ),
        expected_count=1,
        context_size_bytes=42,
    )
    state = await session_store.get_participant_state(session.id, actor_id)
    assert state.usage == Usage(prompt_tokens=4, completion_tokens=7)
    assert state.context_size_bytes == 42
    assert [message.id for message in (await session_store.get(session.id)).messages] == [
        "first",
        "resumed",
    ]
    assert not (
        await session_store.get_participant_state(session.id, session.user_participant.id)
    ).context_size_bytes


async def test_finalize_interruption_rejects_a_stale_position(session_store) -> None:
    session = await _prepared_store(session_store)

    with pytest.raises(SessionConflict):
        await session_store.finalize_interruption(
            "turn-1",
            session_id=session.id,
            message=_interrupted_partial(),
            expected_count=7,
            detail="stale",
            source=AGENT_AUTHOR,
        )

    stored = await session_store.get(session.id)
    assert [item.id for item in stored.messages] == ["m-1"]
    turn = await session_store.get_turn("turn-1")
    assert turn is not None and turn.status == "running"


async def test_finalize_interruption_yields_to_a_committed_terminal_turn(
    session_store,
) -> None:
    session = await _prepared_store(session_store)
    assert await session_store.finish_turn(
        "turn-1", status="cancelled", finished_at="2026-11-11T15:31:00Z"
    )

    committed = await session_store.finalize_interruption(
        "turn-1",
        session_id=session.id,
        message=_interrupted_partial(),
        expected_count=1,
        detail="repetition detected",
        source=AGENT_AUTHOR,
    )

    assert committed is False
    stored = await session_store.get(session.id)
    assert [item.id for item in stored.messages] == ["m-1"]
    turn = await session_store.get_turn("turn-1")
    assert turn is not None and turn.status == "cancelled"


async def test_finalize_interruption_requires_the_turns_own_session(session_store) -> None:
    await _prepared_store(session_store)

    committed = await session_store.finalize_interruption(
        "turn-1",
        session_id="some-other-session",
        message=_interrupted_partial(),
        expected_count=1,
        detail="repetition detected",
        source=AGENT_AUTHOR,
    )

    assert committed is False
    turn = await session_store.get_turn("turn-1")
    assert turn is not None and turn.status == "running"


async def test_finalize_interruption_rolls_back_a_rejected_message(session_store) -> None:
    session = await _prepared_store(session_store)

    with pytest.raises(ValueError):
        await session_store.finalize_interruption(
            "turn-1",
            session_id=session.id,
            message=SystemMessage(id="m-2", content=(TextPart("nope"),)),  # type: ignore[arg-type]
            expected_count=1,
            detail="repetition detected",
            source=AGENT_AUTHOR,
        )

    stored = await session_store.get(session.id)
    assert [item.id for item in stored.messages] == ["m-1"]
    turn = await session_store.get_turn("turn-1")
    assert turn is not None and turn.status == "running"


async def test_messages_without_an_author_stay_without_one(
    session_store: SessionStore,
) -> None:
    """Producers start supplying authors in later tasks; until then they are optional."""

    session = await _create(session_store)
    await session_store.append(
        session.id, [UserMessage(id="m-1", content=(TextPart("one"),))], expected_count=0
    )

    stored = await session_store.get(session.id)
    assert stored.messages[0].author is None


async def test_turn_create_and_get(turn_store: InMemorySessionStore | SqliteSessionStore) -> None:
    assert isinstance(turn_store, TurnStore)
    turn = Turn(
        id="turn-1",
        session_id=(await _create(turn_store)).id,
        status="running",
        input_message_id="msg-1",
        started_at="2026-11-11T15:30:00Z",
    )
    await turn_store.create_turn(turn)
    fetched = await turn_store.get_turn("turn-1")
    assert fetched == turn
    assert await turn_store.get_turn("missing") is None


async def test_turn_create_rejects_second_running_turn(
    turn_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = (await _create(turn_store)).id
    first = Turn(id="t-1", session_id=session, status="running", started_at="2026-11-11T15:30:00Z")
    second = Turn(id="t-2", session_id=session, status="running", started_at="2026-11-11T15:30:00Z")
    await turn_store.create_turn(first)
    with pytest.raises(SessionConflict):
        await turn_store.create_turn(second)


async def test_competing_turn_admissions_leave_only_the_winning_input(session_store) -> None:
    session = await _create(session_store)
    other = (
        SqliteSessionStore(session_store.db_path)
        if isinstance(session_store, SqliteSessionStore)
        else session_store
    )
    first = UserMessage("input-a", (TextPart("first"),))
    second = UserMessage("input-b", (TextPart("second"),))
    candidates = [
        Turn("turn-a", session.id, "running", input_message_id=first.id),
        Turn("turn-b", session.id, "running", input_message_id=second.id),
    ]
    try:
        results = await asyncio.gather(
            session_store.admit_turn(candidates[0], first, expected_count=0),
            other.admit_turn(candidates[1], second, expected_count=0),
            return_exceptions=True,
        )
        assert sum(result is None for result in results) == 1
        winner = candidates[results.index(None)]
        loser = candidates[1 - results.index(None)]
        assert any(isinstance(result, SessionConflict) for result in results)
        (message,) = (await session_store.get(session.id)).messages
        assert (message.id, message.turn_id) == (winner.input_message_id, winner.id)
        assert await session_store.get_turn(loser.id) is None

        assert await session_store.finish_turn(winner.id, status="finished")
        await other.create_turn(loser)
        assert not await session_store.finish_turn(winner.id, status="cancelled")
        assert await other.active_turn_for_session(session.id) == loser
    finally:
        if other is not session_store:
            await other.aclose()


async def test_turn_admission_rejects_unavailable_session_and_foreign_input(session_store):
    with pytest.raises(SessionNotFound):
        await session_store.create_turn(Turn("unknown", "missing", "running"))
    session = await _create(session_store)
    turn = Turn("turn", session.id, "running", input_message_id="input")
    with pytest.raises(ValueError, match="its own turn"):
        await session_store.admit_turn(
            turn, UserMessage("input", (), turn_id="another"), expected_count=0
        )
    assert await session_store.get_turn(turn.id) is None
    assert (await session_store.get(session.id)).messages == ()


@pytest.mark.parametrize("status", ["finished", "failed", "cancelled"])
async def test_turn_finish_marks_terminal(
    turn_store: InMemorySessionStore | SqliteSessionStore, status: str
) -> None:
    turn = Turn(
        id="turn-1",
        session_id=(await _create(turn_store)).id,
        status="running",
        started_at="2026-11-11T15:30:00Z",
    )
    await turn_store.create_turn(turn)
    source = Author(kind="agent", id=AGENT.id)
    assert await turn_store.finish_turn(
        "turn-1", status=status, finished_at="2026-11-11T15:31:00Z", source=source
    )
    fetched = await turn_store.get_turn("turn-1")
    assert fetched.status == status
    assert fetched.finished_at == "2026-11-11T15:31:00Z"
    assert fetched.source == (source if status == "failed" else None)
    assert not await turn_store.finish_turn(
        "turn-1", status="failed", source=Author(kind="agent", id=OTHER_AGENT.id)
    )
    assert await turn_store.get_turn("turn-1") == fetched


async def test_turn_finish_on_terminal_is_noop(
    turn_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    turn = Turn(
        id="turn-1",
        session_id=(await _create(turn_store)).id,
        status="finished",
        finished_at="2026-11-11T15:31:00Z",
    )
    await turn_store.create_turn(turn)
    assert not await turn_store.finish_turn("turn-1", status="failed")


async def test_backend_error_history_captures_last_visible_message(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = await _create(session_store)
    source = Author(kind="agent", id=AGENT.id)
    await session_store.admit_turn(
        Turn("failed-turn", session.id, "running", input_message_id="input"),
        UserMessage("input", (TextPart("input"),)),
        expected_count=0,
    )
    await session_store.append(
        session.id,
        [
            ToolMessage("result", "call", (TextPart("result"),)),
            AssistantMessage("hidden", (), generation=GenerationInfo("stub", finish_reason="stop")),
        ],
    )
    assert await session_store.finish_turn(
        "failed-turn",
        status="failed",
        reason="backend_error",
        error_kind="server_error",
        detail="failure",
        finished_at="2026-11-11T15:35:01Z",
        source=source,
    )
    await session_store.append(session.id, [UserMessage("later", (TextPart("retry"),))])
    page = await session_store.list_backend_errors(session.id, 1)
    (failure,) = page.items
    assert page.cursor is None
    assert failure.turn_id == "failed-turn"
    assert failure.after_message_id == "result"
    assert failure.finished_at == "2026-11-11T15:35:01Z"
    assert failure.error_kind == "server_error"
    assert failure.stored_detail == "failure"
    assert failure.source == source
    assert [m.id for m in (await session_store.get(session.id)).messages] == [
        "input",
        "result",
        "hidden",
        "later",
    ]
    visible = await session_store.list_messages(session.id, 10, visible_only=True)
    assert [m.id for m in visible.items] == ["input", "result", "later"]


async def test_backend_error_history_excludes_turn_when_cancellation_wins(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = await _create(session_store)
    await session_store.create_turn(Turn("racing-turn", session.id, "running"))
    cancelled = asyncio.Event()

    async def cancel() -> bool:
        result = await session_store.finish_turn("racing-turn", status="cancelled")
        cancelled.set()
        return result

    async def fail() -> bool:
        await cancelled.wait()
        return await session_store.finish_turn(
            "racing-turn", status="failed", reason="backend_error"
        )

    assert await asyncio.gather(cancel(), fail()) == [True, False]
    assert (await session_store.list_backend_errors(session.id, 1)).items == ()


async def test_backend_error_history_pages_by_completion_and_deletes_with_session(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = await _create(session_store)
    other = await _create(session_store)
    for turn_id, status, reason, finished_at in (
        ("first", "failed", "backend_error", "2026-11-11T15:35:05Z"),
        ("tool", "failed", "tool_error", "2026-11-11T15:35:04Z"),
        ("success", "finished", None, "2026-11-11T15:35:03Z"),
        ("second", "failed", "backend_error", "2026-11-11T15:35:02Z"),
    ):
        await session_store.create_turn(Turn(turn_id, session.id, "running"))
        assert await session_store.finish_turn(
            turn_id, status=status, reason=reason, finished_at=finished_at
        )

    first_page = await session_store.list_backend_errors(session.id, 1)
    assert [(entry.turn_id, entry.after_message_id) for entry in first_page.items] == [
        ("first", None)
    ]
    assert first_page.cursor is not None
    for invalid in ("not-a-cursor", first_page.cursor + "="):
        with pytest.raises(ValueError, match="invalid backend error history cursor"):
            await session_store.list_backend_errors(session.id, 1, invalid)
    with pytest.raises(ValueError, match="invalid backend error history cursor"):
        await session_store.list_backend_errors(other.id, 1, first_page.cursor)
    second_page = await session_store.list_backend_errors(session.id, 1, first_page.cursor)
    assert [entry.turn_id for entry in second_page.items] == ["second"]
    assert second_page.cursor is None

    await session_store.delete(session.id)
    assert await session_store.get_turn("first") is None
    assert await session_store.get_turn("second") is None
    with pytest.raises(SessionNotFound):
        await session_store.list_backend_errors(session.id, 1)


async def test_active_turn_for_session(
    turn_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = (await _create(turn_store)).id
    turn = Turn(
        id="turn-1", session_id=session, status="running", started_at="2026-11-11T15:30:00Z"
    )
    await turn_store.create_turn(turn)
    active = await turn_store.active_turn_for_session(session)
    assert active is not None
    assert active.id == "turn-1"
    assert await turn_store.active_turn_for_session("other") is None


async def test_mark_orphans_marks_running_only(
    turn_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = (await _create(turn_store)).id
    running = Turn(
        id="t-1", session_id=session, status="running", started_at="2026-11-11T15:30:00Z"
    )
    finished = Turn(
        id="t-2",
        session_id=session,
        status="finished",
        started_at="2026-11-11T15:30:00Z",
        finished_at="2026-11-11T15:31:00Z",
    )
    await turn_store.create_turn(running)
    await turn_store.create_turn(finished)
    marked = await turn_store.mark_orphans(
        reason="server_restarted",
        detail="previous process died",
        finished_at="2026-11-11T15:45:00Z",
        source=Author(kind="runtime", id="turn-runner"),
    )
    assert marked == 1
    assert (await turn_store.get_turn("t-1")).status == "failed"
    assert (await turn_store.get_turn("t-1")).reason == "server_restarted"
    assert (await turn_store.get_turn("t-1")).source == Author(kind="runtime", id="turn-runner")
    assert (await turn_store.get_turn("t-2")).status == "finished"


# -- UserInputStore ------------------------------------------------------

ASK_USER_QUESTIONS = {
    "questions": [
        {
            "text": "Deploy where?",
            "mode": "single",
            "options": [{"label": "Staging"}, {"label": "Production"}],
        }
    ]
}
ACTOR = local_human_author()
PRODUCER = builtin_tool_author("ask_user")


class _FixedIds:
    """A deterministic identifier generator."""

    def __init__(self) -> None:
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"id-{self._count}"


@pytest.fixture(params=[InMemorySessionStore, SqliteSessionStore], ids=["in-memory", "sqlite"])
async def user_input_store(request: pytest.FixtureRequest, tmp_path):
    if request.param is SqliteSessionStore:
        db_path = os.path.join(str(tmp_path), "user-input.db")
        store = request.param(db_path)
    else:
        store = request.param()
    yield store
    await store.aclose()


async def _seed_ask(store, *, turn_id: str = "turn-1"):
    """Create a session whose running turn has committed the ask_user call."""
    session = await store.create(AGENT, title=f"ask {turn_id}")
    await store.append(session.id, [UserMessage(id="u-1", content=(TextPart("go"),))])
    call = ToolCall(id="call-1", name="ask_user", arguments=ASK_USER_QUESTIONS)
    await store.append(
        session.id,
        [
            AssistantMessage(
                id="a-1",
                content=(),
                tool_calls=(call,),
                generation=GenerationInfo(backend_id="stub"),
            )
        ],
    )
    await store.create_turn(
        Turn(
            id=turn_id,
            session_id=session.id,
            status="running",
            backend_id="stub",
            input_message_id="u-1",
            started_at="2026-11-27T10:00:00Z",
        )
    )
    request = build_user_input_request(ASK_USER_QUESTIONS, request_id="req-1", ids=_FixedIds())
    return session, call, request


async def _publish(
    store, session, call, request, *, turn_id: str = "turn-1", call_id=None, history_position=2
):
    return await store.publish_user_input(
        turn_id,
        session_id=session.id,
        request=request,
        call_id=call.id if call_id is None else call_id,
        actor=ACTOR,
        history_position=history_position,
    )


def _answer(request, text: str = "staging"):
    return parse_user_input_submission(
        request,
        {
            "request_id": request.id,
            "answers": [{"question_id": request.questions[0].id, "text": text}],
        },
    )


def _closing(call_id: str) -> ToolMessage:
    return ToolMessage(
        id=f"close-{call_id}",
        content=(TextPart("[tool error] Cancelled while waiting for user input."),),
        tool_call_id=call_id,
        author=client_executor_author(),
    )


async def _tool_results(store, session) -> tuple[ToolMessage, ...]:
    stored = await store.get(session.id)
    return tuple(message for message in stored.messages if message.role == "tool")


async def test_user_input_store_satisfies_the_protocol(user_input_store) -> None:
    from aodev_core.protocols import UserInputStore

    assert isinstance(user_input_store, UserInputStore)


async def test_publish_exposes_the_wait_only_for_the_committed_call(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)

    for kwargs in (
        {"call_id": "other-call"},
        {"history_position": 3},
        {"history_position": 1},
    ):
        with pytest.raises(ValueError):
            await _publish(user_input_store, session, call, request, **kwargs)
    assert await user_input_store.get_user_input("turn-1") is None
    assert await user_input_store.list_user_input() == ()

    checkpoint = await _publish(user_input_store, session, call, request)
    assert checkpoint.phase is UserInputPhase.pending
    assert checkpoint.request == request
    assert checkpoint.call_id == call.id
    assert checkpoint.actor == ACTOR

    # A second publication for the same turn is rejected.
    with pytest.raises(ValueError):
        await _publish(user_input_store, session, call, request)
    assert [item.turn_id for item in await user_input_store.list_user_input()] == ["turn-1"]


async def test_publish_rejects_unknown_and_terminal_turns(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)

    with pytest.raises(ValueError):
        await _publish(user_input_store, session, call, request, turn_id="missing")

    await user_input_store.finish_turn(
        "turn-1", status="finished", finished_at="2026-11-27T10:05:00Z"
    )
    with pytest.raises(ValueError):
        await _publish(user_input_store, session, call, request)
    assert await user_input_store.get_user_input("turn-1") is None


async def test_answer_commit_records_exactly_one_linked_result(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)
    answer = _answer(request)

    result = await user_input_store.commit_user_input_answer(
        "turn-1", request_id=request.id, answer=answer, actor=ACTOR, producer=PRODUCER
    )

    assert result is not None
    assert result.tool_call_id == call.id
    assert result.author == PRODUCER
    results = await _tool_results(user_input_store, session)
    assert len(results) == 1
    assert results[0].tool_call_id == call.id
    assert results[0].text == render_user_input_answer(request, answer)

    ready = await user_input_store.get_user_input("turn-1")
    assert ready.phase is UserInputPhase.ready
    assert ready.answer == answer
    assert ready.outcome is UserInputOutcome.answered


async def test_stale_and_foreign_submissions_add_no_result(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)
    answer = _answer(request)

    async def submit(*, request_id=request.id, actor=ACTOR):
        return await user_input_store.commit_user_input_answer(
            "turn-1", request_id=request_id, answer=answer, actor=actor, producer=PRODUCER
        )

    assert await submit(request_id="other") is None
    assert await submit(actor=Author(kind="human", id="someone-else")) is None
    assert (
        await user_input_store.commit_user_input_answer(
            "missing", request_id=request.id, answer=answer, actor=ACTOR, producer=PRODUCER
        )
        is None
    )
    assert await submit() is not None

    # A retried submission cannot add another result or change the answer.
    assert await submit() is None
    assert len(await _tool_results(user_input_store, session)) == 1

    # A submission after resumption was claimed is stale as well.
    assert await user_input_store.claim_user_input("turn-1") is not None
    assert await submit() is None
    assert len(await _tool_results(user_input_store, session)) == 1


async def test_competing_answers_accept_exactly_one(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    results = await asyncio.gather(
        user_input_store.commit_user_input_answer(
            "turn-1",
            request_id=request.id,
            answer=_answer(request, "staging"),
            actor=ACTOR,
            producer=PRODUCER,
        ),
        user_input_store.commit_user_input_answer(
            "turn-1",
            request_id=request.id,
            answer=_answer(request, "production"),
            actor=ACTOR,
            producer=PRODUCER,
        ),
    )

    assert len([result for result in results if result is not None]) == 1
    stored = await _tool_results(user_input_store, session)
    assert len(stored) == 1
    ready = await user_input_store.get_user_input("turn-1")
    assert ready.phase is UserInputPhase.ready
    assert stored[0].text == render_user_input_answer(request, ready.answer)


async def test_competing_claims_consume_the_continuation_once(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)
    await user_input_store.commit_user_input_answer(
        "turn-1", request_id=request.id, answer=_answer(request), actor=ACTOR, producer=PRODUCER
    )

    claims = await asyncio.gather(
        user_input_store.claim_user_input("turn-1"),
        user_input_store.claim_user_input("turn-1"),
    )

    assert len([claim for claim in claims if claim is not None]) == 1
    assert await user_input_store.get_user_input("turn-1") is None


async def test_answer_cannot_commit_after_cancellation(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    assert await user_input_store.cancel_user_input(
        "turn-1", finished_at="2026-11-27T10:05:00Z", reason="user cancelled"
    )

    assert (
        await user_input_store.commit_user_input_answer(
            "turn-1", request_id=request.id, answer=_answer(request), actor=ACTOR, producer=PRODUCER
        )
        is None
    )
    turn = await user_input_store.get_turn("turn-1")
    assert turn.status == "cancelled"
    assert turn.reason == "user cancelled"
    assert await user_input_store.get_user_input("turn-1") is None
    assert await _tool_results(user_input_store, session) == ()


async def test_cancellation_preserves_the_accepted_answer_and_closes_the_batch(
    user_input_store,
) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)
    accepted = await user_input_store.commit_user_input_answer(
        "turn-1", request_id=request.id, answer=_answer(request), actor=ACTOR, producer=PRODUCER
    )
    assert accepted is not None

    assert await user_input_store.cancel_user_input(
        "turn-1",
        finished_at="2026-11-27T10:05:00Z",
        closing=(_closing("call-2"),),
    )

    results = await _tool_results(user_input_store, session)
    assert [result.id for result in results] == [accepted.id, "close-call-2"]
    assert results[0].tool_call_id == "call-1"
    assert results[1].tool_call_id == "call-2"
    assert results[1].author == client_executor_author()
    assert (await user_input_store.get_turn("turn-1")).status == "cancelled"
    assert await user_input_store.get_user_input("turn-1") is None

    # Cancellation is final: neither submission nor claim can revive the turn.
    assert (
        await user_input_store.commit_user_input_answer(
            "turn-1", request_id=request.id, answer=_answer(request), actor=ACTOR, producer=PRODUCER
        )
        is None
    )
    assert await user_input_store.claim_user_input("turn-1") is None


async def test_competing_answer_and_cancel_follow_commit_order(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    accepted, cancelled = await asyncio.gather(
        user_input_store.commit_user_input_answer(
            "turn-1", request_id=request.id, answer=_answer(request), actor=ACTOR, producer=PRODUCER
        ),
        user_input_store.cancel_user_input("turn-1", finished_at="2026-11-27T10:05:00Z"),
    )

    assert cancelled is True
    assert (await user_input_store.get_turn("turn-1")).status == "cancelled"
    results = await _tool_results(user_input_store, session)
    if accepted is not None:
        # The accepted answer was committed first and is preserved.
        assert [result.id for result in results] == [accepted.id]
    else:
        assert results == ()


async def test_mark_orphans_preserves_durable_continuations(user_input_store) -> None:
    waiting_session, waiting_call, waiting_request = await _seed_ask(
        user_input_store, turn_id="turn-1"
    )
    await _publish(user_input_store, waiting_session, waiting_call, waiting_request)
    answered_session, answered_call, answered_request = await _seed_ask(
        user_input_store, turn_id="turn-2"
    )
    await _publish(
        user_input_store, answered_session, answered_call, answered_request, turn_id="turn-2"
    )
    await user_input_store.commit_user_input_answer(
        "turn-2",
        request_id=answered_request.id,
        answer=_answer(answered_request),
        actor=ACTOR,
        producer=PRODUCER,
    )
    plain_session, _, _ = await _seed_ask(user_input_store, turn_id="turn-3")

    marked = await user_input_store.mark_orphans(
        reason="server_restarted",
        detail="previous process died",
        finished_at="2026-11-27T10:05:00Z",
        source=Author(kind="runtime", id="turn-runner"),
    )

    assert marked == 1
    # Both a waiting turn and one holding an accepted answer stay active.
    assert (await user_input_store.get_turn("turn-1")).status == "running"
    assert (await user_input_store.get_turn("turn-2")).status == "running"
    assert (await user_input_store.get_turn("turn-3")).status == "failed"
    assert (await user_input_store.get_turn("turn-3")).reason == "server_restarted"
    assert plain_session.id


@pytest.mark.parametrize("persistent", [False, True])
async def test_unresolved_request_reserves_the_session_after_reopen(tmp_path, persistent) -> None:
    if persistent:
        path = os.path.join(str(tmp_path), "user-input.db")
        store = SqliteSessionStore(path)
    else:
        path = None
        store = InMemorySessionStore()
    session, call, request = await _seed_ask(store)
    await _publish(store, session, call, request)
    if persistent:
        await store.aclose()
        store = SqliteSessionStore(path)

    with pytest.raises(SessionConflict):
        await store.create_turn(
            Turn(
                id="turn-2",
                session_id=session.id,
                status="running",
                started_at="2026-11-27T10:10:00Z",
            )
        )

    active = await store.active_turn_for_session(session.id)
    assert active is not None
    assert active.id == "turn-1"
    if persistent:
        await store.aclose()


async def test_store_supports_concurrent_appends(session_store: SessionStore) -> None:
    """Many tasks share one store; every append lands exactly once."""
    session = await _create(session_store)

    async def append_one(message_id: str, expected_count: int) -> None:
        await session_store.append(
            session.id,
            [UserMessage(id=message_id, content=(TextPart(message_id),))],
            expected_count=expected_count,
        )

    # All appends expect count 0 (the store was just created). Only one will
    # win; the rest raise SessionConflict, which is the documented behaviour.
    results = await asyncio.gather(
        *(append_one(f"m-{i}", 0) for i in range(20)), return_exceptions=True
    )
    successes = [r for r in results if not isinstance(r, BaseException)]
    failures = [r for r in results if isinstance(r, BaseException)]
    assert len(successes) == 1
    assert all(isinstance(f, SessionConflict) for f in failures)

    stored = await session_store.get(session.id)
    assert len(stored.messages) == 1


async def test_agent_memory_tool_selection_survives_inline_session_creation(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    initial = await session_store.create(AGENT)
    assert initial.agent is not None
    assert initial.agent.memory_tools == ()
    agent = await session_store.get_agent(AGENT.id)
    tools = ("memory_read", "memory_add")
    await session_store.update_agent(replace(agent, memory_tools=tools))
    await session_store.create(AGENT)
    resumed = await session_store.get(initial.id)
    assert resumed.agent is not None
    assert resumed.agent.memory_tools == tools


async def test_agent_memory_tool_selection_survives_reopening(tmp_path) -> None:
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AGENT)
    await store.aclose()

    store = SqliteSessionStore(path)
    try:
        agent = await store.get_agent(AGENT.id)
        assert agent.memory_tools == ()
        await store.update_agent(replace(agent, memory_tools=("memory_read",)))
    finally:
        await store.aclose()

    reopened = SqliteSessionStore(path)
    try:
        resumed = await reopened.get(session.id)
        assert resumed.agent is not None
        assert resumed.agent.memory_tools == ("memory_read",)
        assert resumed.agent.for_turn(max_steps=5).memory_tools == ("memory_read",)
    finally:
        await reopened.aclose()


@pytest.mark.parametrize("invalid", [("echo",), ("memory_read", "memory_read"), ["memory_read"]])
def test_agent_settings_reject_invalid_memory_tool_selections(invalid) -> None:
    for agent in (AGENT, Agent.from_snapshot(AGENT)):
        with pytest.raises(ValueError, match="memory tool"):
            replace(agent, memory_tools=invalid)


async def test_dismissal_records_a_declined_result_with_dismissed_outcome(
    user_input_store,
) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    declined = await user_input_store.dismiss_user_input(
        "turn-1", request_id=request.id, actor=ACTOR, producer=PRODUCER
    )

    assert declined is not None
    assert declined.tool_call_id == call.id
    assert declined.author == PRODUCER
    assert declined.text == render_user_input_declined()
    results = await _tool_results(user_input_store, session)
    assert [message.id for message in results] == [declined.id]

    ready = await user_input_store.get_user_input("turn-1")
    assert ready.phase is UserInputPhase.ready
    assert ready.outcome is UserInputOutcome.dismissed
    assert ready.answer is None

    claimed = await user_input_store.claim_user_input("turn-1")
    assert claimed.outcome is UserInputOutcome.dismissed
    assert await user_input_store.get_user_input("turn-1") is None


async def test_competing_answer_and_dismissal_commit_once(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    answer_result, dismissal_result = await asyncio.gather(
        user_input_store.commit_user_input_answer(
            "turn-1",
            request_id=request.id,
            answer=_answer(request),
            actor=ACTOR,
            producer=PRODUCER,
        ),
        user_input_store.dismiss_user_input(
            "turn-1", request_id=request.id, actor=ACTOR, producer=PRODUCER
        ),
    )

    winners = [result for result in (answer_result, dismissal_result) if result is not None]
    assert len(winners) == 1
    stored = await _tool_results(user_input_store, session)
    assert [message.id for message in stored] == [winners[0].id]

    ready = await user_input_store.get_user_input("turn-1")
    assert ready.phase is UserInputPhase.ready
    if answer_result is not None:
        assert ready.outcome is UserInputOutcome.answered
        assert ready.answer == _answer(request)
        assert stored[0].text == render_user_input_answer(request, ready.answer)
    else:
        assert ready.outcome is UserInputOutcome.dismissed
        assert ready.answer is None
        assert stored[0].text == render_user_input_declined()


async def test_competing_dismissals_commit_once(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    first, second = await asyncio.gather(
        user_input_store.dismiss_user_input(
            "turn-1", request_id=request.id, actor=ACTOR, producer=PRODUCER
        ),
        user_input_store.dismiss_user_input(
            "turn-1", request_id=request.id, actor=ACTOR, producer=PRODUCER
        ),
    )

    winners = [result for result in (first, second) if result is not None]
    assert len(winners) == 1
    stored = await _tool_results(user_input_store, session)
    assert [message.id for message in stored] == [winners[0].id]
    ready = await user_input_store.get_user_input("turn-1")
    assert ready.outcome is UserInputOutcome.dismissed


async def test_dismissal_races_with_cancellation(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)

    dismissed, cancelled = await asyncio.gather(
        user_input_store.dismiss_user_input(
            "turn-1", request_id=request.id, actor=ACTOR, producer=PRODUCER
        ),
        user_input_store.cancel_user_input("turn-1", finished_at="2026-11-27T10:05:00Z"),
    )

    assert cancelled is True
    turn = await user_input_store.get_turn("turn-1")
    assert turn.status == "cancelled"
    assert await user_input_store.get_user_input("turn-1") is None

    stored = await _tool_results(user_input_store, session)
    if dismissed is not None:
        # The dismissed result committed first and is preserved by the cancel.
        assert [message.id for message in stored] == [dismissed.id]
        assert stored[0].text == render_user_input_declined()
    else:
        # Cancellation won: no resolution result was recorded.
        assert stored == ()


async def test_stale_request_targets_a_later_wait_in_the_same_turn(user_input_store) -> None:
    session, first_call, first_request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, first_call, first_request)
    first = await user_input_store.commit_user_input_answer(
        "turn-1",
        request_id=first_request.id,
        answer=_answer(first_request),
        actor=ACTOR,
        producer=PRODUCER,
    )
    assert first is not None
    claimed = await user_input_store.claim_user_input("turn-1")
    assert claimed is not None and claimed.outcome is UserInputOutcome.answered
    assert await user_input_store.get_user_input("turn-1") is None

    # The same turn asks again: a second assistant batch with a new call.
    second_call = ToolCall(id="call-2", name="ask_user", arguments=ASK_USER_QUESTIONS)
    await user_input_store.append(
        session.id,
        [
            AssistantMessage(
                id="a-2",
                content=(),
                tool_calls=(second_call,),
                generation=GenerationInfo(backend_id="stub"),
            )
        ],
    )
    second_request = build_user_input_request(
        ASK_USER_QUESTIONS, request_id="req-2", ids=_FixedIds()
    )
    await user_input_store.publish_user_input(
        "turn-1",
        session_id=session.id,
        request=second_request,
        call_id=second_call.id,
        actor=ACTOR,
        history_position=4,
    )

    # Stale attempts for the resolved first wait cannot touch the later wait.
    stale_answer = await user_input_store.commit_user_input_answer(
        "turn-1",
        request_id=first_request.id,
        answer=_answer(first_request),
        actor=ACTOR,
        producer=PRODUCER,
    )
    stale_dismiss = await user_input_store.dismiss_user_input(
        "turn-1", request_id=first_request.id, actor=ACTOR, producer=PRODUCER
    )
    assert stale_answer is None
    assert stale_dismiss is None

    live = await user_input_store.get_user_input("turn-1")
    assert live.phase is UserInputPhase.pending
    assert live.request_id == second_request.id

    # The live wait still resolves normally.
    resolved = await user_input_store.commit_user_input_answer(
        "turn-1",
        request_id=second_request.id,
        answer=_answer(second_request),
        actor=ACTOR,
        producer=PRODUCER,
    )
    assert resolved is not None
    assert len(await _tool_results(user_input_store, session)) == 2
    first_results = [
        message
        for message in await _tool_results(user_input_store, session)
        if message.tool_call_id == first_call.id
    ]
    assert [message.id for message in first_results] == [first.id]


async def test_resolution_identity_distinguishes_resolutions_from_misses(
    user_input_store,
) -> None:
    # answered
    answered_session, answered_call, answered_request = await _seed_ask(
        user_input_store, turn_id="turn-a"
    )
    await _publish(
        user_input_store, answered_session, answered_call, answered_request, turn_id="turn-a"
    )
    assert (
        await user_input_store.commit_user_input_answer(
            "turn-a",
            request_id=answered_request.id,
            answer=_answer(answered_request),
            actor=ACTOR,
            producer=PRODUCER,
        )
        is not None
    )
    answered = await user_input_store.get_user_input_resolution(
        answered_session.id, answered_request.id
    )
    assert answered is not None
    assert answered.outcome is UserInputOutcome.answered
    assert answered.turn_id == "turn-a"
    assert answered.actor == ACTOR

    # dismissed
    dismissed_session, dismissed_call, dismissed_request = await _seed_ask(
        user_input_store, turn_id="turn-b"
    )
    await _publish(
        user_input_store, dismissed_session, dismissed_call, dismissed_request, turn_id="turn-b"
    )
    assert (
        await user_input_store.dismiss_user_input(
            "turn-b", request_id=dismissed_request.id, actor=ACTOR, producer=PRODUCER
        )
        is not None
    )
    dismissed = await user_input_store.get_user_input_resolution(
        dismissed_session.id, dismissed_request.id
    )
    assert dismissed is not None
    assert dismissed.outcome is UserInputOutcome.dismissed

    # cancelled
    cancelled_session, cancelled_call, cancelled_request = await _seed_ask(
        user_input_store, turn_id="turn-c"
    )
    await _publish(
        user_input_store, cancelled_session, cancelled_call, cancelled_request, turn_id="turn-c"
    )
    assert await user_input_store.cancel_user_input("turn-c", finished_at="2026-11-27T10:05:00Z")
    cancelled = await user_input_store.get_user_input_resolution(
        cancelled_session.id, cancelled_request.id
    )
    assert cancelled is not None
    assert cancelled.outcome is UserInputOutcome.cancelled

    # An unknown request stays a miss even after the checkpoint is consumed.
    assert (
        await user_input_store.get_user_input_resolution(answered_session.id, "req-unknown") is None
    )
    assert await user_input_store.claim_user_input("turn-a") is not None
    assert (
        await user_input_store.get_user_input_resolution(answered_session.id, answered_request.id)
        is not None
    )


async def test_resolution_records_follow_session_deletion(user_input_store) -> None:
    session, call, request = await _seed_ask(user_input_store)
    await _publish(user_input_store, session, call, request)
    assert (
        await user_input_store.dismiss_user_input(
            "turn-1", request_id=request.id, actor=ACTOR, producer=PRODUCER
        )
        is not None
    )
    await user_input_store.record_user_input_event_mark("turn-1", session.id, 4)
    assert await user_input_store.get_user_input_resolution(session.id, request.id) is not None

    await user_input_store.delete(session.id)

    assert await user_input_store.get_user_input_resolution(session.id, request.id) is None
    assert await user_input_store.get_user_input_event_mark("turn-1") is None


async def test_user_input_event_marks_round_trip(user_input_store) -> None:
    session, _call, _request = await _seed_ask(user_input_store)

    assert await user_input_store.get_user_input_event_mark("turn-1") is None
    await user_input_store.record_user_input_event_mark("turn-1", session.id, 7)
    assert await user_input_store.get_user_input_event_mark("turn-1") == 7

    # A later recoverable boundary raises the mark.
    await user_input_store.record_user_input_event_mark("turn-1", session.id, 12)
    assert await user_input_store.get_user_input_event_mark("turn-1") == 12

    with pytest.raises(ValueError):
        await user_input_store.record_user_input_event_mark("turn-1", session.id, -1)


async def test_session_creation_defaults_to_empty_role_references(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    created = await _create(session_store)
    assert created.role_ids == ()
    assert (await session_store.get(created.id)).role_ids == ()
    summary = next(item for item in (await session_store.list(10)).items if item.id == created.id)
    assert summary.role_ids == ()

    agent = await session_store.create_agent(Agent(id="agent-roles", name="Agent"))
    from_agent = await session_store.create_for_agent(agent.id)
    assert from_agent.role_ids == ()
    assert (await session_store.get(from_agent.id)).role_ids == ()


async def test_session_roles_are_ordered_distinct_references(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await session_store.create_role(AgentRole("role-a", "Role A"))
    second = await session_store.create_role(AgentRole("role-b", "Role B"))
    session = await session_store.create(AGENT, role_ids=["role-b", "role-a", "role-b"])
    assert session.role_ids == (second.id, first.id)
    assert (await session_store.get(session.id)).role_ids == (second.id, first.id)
    summary = next(item for item in (await session_store.list(10)).items if item.id == session.id)
    assert summary.role_ids == (second.id, first.id)

    other = await session_store.create(AGENT, role_ids=[first.id])
    assert other.role_ids == (first.id,)
    assert (await session_store.get(session.id)).role_ids == (second.id, first.id)

    edited = await session_store.patch_role(
        first.id,
        lambda role: replace(role, overrides=role.overrides.patch({"system_information": True})),
    )
    assert edited.overrides.system_information is True
    assert (await session_store.get(session.id)).role_ids == (second.id, first.id)


async def test_session_creation_rejects_unavailable_roles_atomically(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    missing = "missing-role"
    with pytest.raises(RoleNotFound):
        await session_store.create(AGENT, role_ids=[missing])
    assert (await session_store.list(10)).items == ()

    role = await session_store.create_role(AgentRole("role-archived", "Archived"))
    await session_store.archive_role(role.id)
    with pytest.raises(RoleArchived):
        await session_store.create(AGENT, role_ids=[role.id])
    with pytest.raises(RoleArchived):
        await session_store.create_for_agent(
            (await session_store.create_agent(Agent(id="agent", name="Agent"))).id,
            role_ids=[role.id],
        )
    assert (await session_store.list(10)).items == ()


async def test_session_role_references_survive_archival_and_deletion(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    role = await session_store.create_role(AgentRole("role-shared", "Shared"))
    first = await session_store.create(AGENT, role_ids=[role.id])
    second = await session_store.create(AGENT, role_ids=[role.id])

    # Session references alone never block role archival.
    assert (await session_store.archive_role(role.id)).archived
    assert (await session_store.get(first.id)).role_ids == (role.id,)
    assert (await session_store.get(second.id)).role_ids == (role.id,)
    assert (await session_store.restore_role(role.id)).archived is False

    await session_store.delete(first.id)
    with pytest.raises(SessionNotFound):
        await session_store.get(first.id)
    assert (await session_store.get(second.id)).role_ids == (role.id,)
    assert (await session_store.archive_role(role.id)).archived


async def test_concurrent_role_archive_with_session_creation(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    role = await session_store.create_role(AgentRole("role-race", "Race"))
    created, archived = await asyncio.gather(
        session_store.create(AGENT, role_ids=[role.id]),
        session_store.archive_role(role.id),
        return_exceptions=True,
    )
    sessions = (await session_store.list(10)).items
    if isinstance(created, RoleArchived):
        assert not sessions
        assert not isinstance(archived, BaseException)
    else:
        assert created.role_ids == (role.id,)
        assert (await session_store.get_role(role.id)).archived
        assert [item.id for item in sessions] == [created.id]


async def test_session_membership_is_one_stable_user_and_agent_pair(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    created = await _create(session_store)
    members = created.participants
    assert [participant.kind for participant in members] == ["user", "agent"]
    assert len({participant.id for participant in members}) == 2
    user, agent = created.user_participant, created.agent_participant
    assert user is not None and user.agent_id is None
    assert agent is not None and agent.agent_id == created.agent_id == AGENT.id

    stored = await session_store.get(created.id)
    assert stored.participants == members
    summary = next(item for item in (await session_store.list(10)).items if item.id == created.id)
    assert summary.role_ids == ()

    # Reconfiguring the agent leaves the memberships and their IDs unchanged.
    await session_store.patch_agent(AGENT.id, lambda current: replace(current, name="Later"))
    assert (await session_store.get(created.id)).participants == members

    from_agent = await session_store.create_for_agent(AGENT.id)
    assert {participant.kind for participant in from_agent.participants} == {"user", "agent"}
    assert from_agent.agent_participant.agent_id == AGENT.id
    assert {participant.id for participant in from_agent.participants}.isdisjoint(
        {participant.id for participant in members}
    )

    # Archival keeps the memberships and their references.
    await session_store.archive_agent(AGENT.id)
    assert (await session_store.get(created.id)).participants == members


async def test_session_roles_belong_to_the_agent_membership(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await session_store.create_role(AgentRole("role-a", "Role A"))
    second = await session_store.create_role(AgentRole("role-b", "Role B"))
    session = await session_store.create(AGENT, role_ids=[second.id, first.id])
    assert session.role_ids == (second.id, first.id)
    assert session.agent_participant.role_ids == (second.id, first.id)
    assert session.user_participant.role_ids == ()

    other = await _create(session_store)
    assert other.role_ids == ()
    assert other.agent_participant.role_ids == ()

    # Archiving keeps the reference; restoring keeps its order.
    assert (await session_store.archive_role(first.id)).archived
    assert (await session_store.get(session.id)).role_ids == (second.id, first.id)
    assert (await session_store.restore_role(first.id)).archived is False
    assert (await session_store.get(session.id)).role_ids == (second.id, first.id)


async def test_attributed_messages_round_trip_and_reject_foreign_members(
    session_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    session = await _create(session_store)
    foreign = await _create(session_store)
    agent_id = session.agent_participant.id
    user_id = session.user_participant.id
    messages = (
        UserMessage("m-1", (TextPart("hi"),), author=local_human_author(), participant_id=user_id),
        AssistantMessage(
            "m-2",
            (TextPart("checking"),),
            tool_calls=(ToolCall(id="c-1", name="echo", participant_id=agent_id),),
            author=Author(kind="agent", id=AGENT.id),
            participant_id=agent_id,
        ),
        ToolMessage(
            "m-3",
            "c-1",
            (TextPart("done"),),
            author=builtin_tool_author("echo"),
            participant_id=agent_id,
        ),
    )
    stored = await session_store.append(session.id, messages)
    assert [message.participant_id for message in stored] == [user_id, agent_id, agent_id]
    restored = (await session_store.get(session.id)).messages
    assert [message.participant_id for message in restored] == [user_id, agent_id, agent_id]
    assert restored[1].tool_calls[0].participant_id == agent_id
    page = await session_store.list_messages(session.id, 1)
    assert page.items[0].participant_id == user_id

    forged = UserMessage(
        "m-4",
        (TextPart("forged"),),
        author=local_human_author(),
        participant_id=foreign.user_participant.id,
    )
    with pytest.raises(ParticipantReferenceError):
        await session_store.append(session.id, [forged])
    assert len((await session_store.get(session.id)).messages) == 3
    assert (await session_store.get(foreign.id)).messages == ()
