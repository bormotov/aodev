"""SQLite-specific tests for ``SqliteSessionStore``."""

from __future__ import annotations

import asyncio
import os
import sqlite3
from dataclasses import replace

import pytest
from aodev_core.domain import Agent, AgentConfig, Author, Session, TextPart, UserMessage
from aodev_core.errors import (
    AgentArchived,
    AgentConflict,
    AgentNotFound,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_store import SqliteSessionStore

AGENT = AgentConfig(id="agent-1", name="aodev")


@pytest.fixture
def db_path(tmp_path) -> str:
    return os.path.join(str(tmp_path), "sessions.db")


async def test_data_survives_close_and_reopen(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id, [UserMessage(id="m1", content=(TextPart("hello"),))], expected_count=0
    )
    await store.aclose()

    reopened = SqliteSessionStore(db_path)
    got = await reopened.get(session.id)
    assert [m.text for m in got.messages] == ["hello"]
    assert got.title == "T"
    await reopened.aclose()


async def test_fresh_database_gets_current_version(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    await store.create(AGENT)
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    assert version == 16


async def test_newer_schema_is_refused(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    await store.create(AGENT)
    await store.aclose()

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    finally:
        conn.close()

    refused = SqliteSessionStore(db_path)
    with pytest.raises(StorageError):
        await refused.get("anything")


async def test_concurrent_appends_conflict_instead_of_interleaving(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT)

    first_done = asyncio.Event()
    second_result: list[BaseException | None] = []

    async def first_writer() -> None:
        await store.append(
            session.id,
            [UserMessage(id="m-1", content=(TextPart("first"),))],
            expected_count=0,
        )
        first_done.set()

    async def second_writer() -> None:
        await first_done.wait()
        try:
            await store.append(
                session.id,
                [UserMessage(id="m-2", content=(TextPart("second"),))],
                expected_count=0,
            )
        except BaseException as exc:
            second_result.append(exc)

    await asyncio.gather(first_writer(), second_writer())

    assert len(second_result) == 1
    assert isinstance(second_result[0], SessionConflict)

    stored = await store.get(session.id)
    # Exactly one of the two concurrent appends succeeded; messages are not interleaved.
    assert len(stored.messages) == 1


@pytest.mark.parametrize("mutation", ["delete", "archive"])
async def test_session_creation_is_atomic_with_agent_lifecycle(db_path: str, mutation: str) -> None:
    creator = SqliteSessionStore(db_path)
    editor = SqliteSessionStore(db_path)
    agent = await creator.create_agent(Agent(id="agent", name="Original", model="model"))

    change = (
        editor.delete_agent(agent.id) if mutation == "delete" else editor.archive_agent(agent.id)
    )
    session, outcome = await asyncio.gather(
        creator.create_for_agent(agent.id), change, return_exceptions=True
    )
    sessions = (await creator.list(limit=10)).items

    if isinstance(session, Session):
        assert len(sessions) == 1 and sessions[0].id == session.id
        assert (await editor.get(session.id)).agent == agent.snapshot()
        assert session.agent_id == agent.id
        persisted = await editor.get_agent(agent.id)
        if mutation == "delete":
            assert isinstance(outcome, AgentConflict)
            assert persisted == agent
        else:
            assert outcome == persisted == replace(agent, archived=True)
    else:
        assert sessions == ()
        if mutation == "delete":
            assert isinstance(session, AgentNotFound)
            assert outcome is None
            with pytest.raises(AgentNotFound):
                await editor.get_agent(agent.id)
        else:
            assert isinstance(session, AgentArchived)
            assert outcome == await editor.get_agent(agent.id) == replace(agent, archived=True)


async def test_session_creation_resolves_a_complete_agent_during_an_edit(db_path: str) -> None:
    creator = SqliteSessionStore(db_path)
    editor = SqliteSessionStore(db_path)
    original = await creator.create_agent(
        Agent(
            id="agent",
            name="First",
            backend_id="first",
            system_prompt="Original instructions",
            max_steps=3,
        )
    )
    updated = replace(
        original,
        name="Second",
        backend_id="second",
        system_prompt="New instructions",
        max_steps=8,
    )
    bindings = {"first": "model-one", "second": "model-two"}
    session, saved = await asyncio.gather(
        creator.create_for_agent(original.id, backend_models=bindings),
        editor.update_agent(updated),
    )

    assert session.agent_id == original.id
    assert session.agent in (
        original.snapshot(),
        updated.snapshot(),
    )
    assert (await editor.get(session.id)).agent == updated.snapshot()
    assert await creator.get_agent(original.id) == saved == updated


async def test_session_selection_is_atomic_with_an_agent_scope_edit(db_path: str) -> None:
    creator = SqliteSessionStore(db_path)
    editor = SqliteSessionStore(db_path)
    original = await creator.create_agent(Agent(id="agent", name="Original"))
    scoped = replace(original, workspace_id="owner")

    result, saved = await asyncio.gather(
        creator.create_for_agent(original.id, workspace_id="other"),
        editor.patch_agent(original.id, lambda _: scoped),
        return_exceptions=True,
    )

    assert saved == scoped
    sessions = (await creator.list(limit=10, agent_id=original.id)).items
    if isinstance(result, Session):
        assert result.agent == original.snapshot()
        assert [session.id for session in sessions] == [result.id]
        assert (await creator.get(result.id)).agent == scoped.snapshot()
    else:
        assert isinstance(result, AgentNotFound)
        assert sessions == ()
    with pytest.raises(AgentNotFound):
        await creator.create_for_agent(original.id, workspace_id="other")
    assert (await creator.list(limit=10, agent_id=original.id)).items == sessions


async def test_concurrent_inline_creates_share_one_successor(db_path: str) -> None:
    first = SqliteSessionStore(db_path)
    second = SqliteSessionStore(db_path)
    original = await first.create(AGENT)
    await first.archive_agent(AGENT.id)
    other_config = replace(AGENT, system_prompt="Different", backend_id="other")
    one, two = await asyncio.gather(first.create(AGENT), second.create(other_config))

    successor_id = one.agent_id
    assert successor_id not in (None, AGENT.id)
    assert two.agent_id == successor_id
    assert one.agent == replace(AGENT, id=successor_id)
    assert two.agent == replace(other_config, id=successor_id)
    reopened = SqliteSessionStore(db_path)
    assert not (await reopened.get_agent(successor_id)).archived
    assert (await reopened.get_agent(AGENT.id)).archived
    assert (await reopened.get(original.id)).agent_id == AGENT.id
    current = (await reopened.get(two.id)).agent
    assert (await reopened.get(one.id)).agent == current
    assert (await reopened.get(two.id)).agent == current
    assert (await reopened.create(AGENT)).agent_id == successor_id
    assert (await reopened.get(one.id)).agent == replace(AGENT, id=successor_id)
    assert (await reopened.get(two.id)).agent == replace(AGENT, id=successor_id)


async def test_file_mode_is_0600(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    await store.create(AGENT)
    await store.aclose()

    mode = os.stat(db_path).st_mode & 0o777
    assert mode == 0o600
    dir_mode = os.stat(os.path.dirname(db_path)).st_mode & 0o777
    assert dir_mode == 0o700


async def test_unknown_session_raises(db_path: str) -> None:
    store = SqliteSessionStore(db_path)
    with pytest.raises(SessionNotFound):
        await store.get("missing")


async def test_authors_survive_close_and_reopen(db_path: str) -> None:
    author = Author(kind="human", id="local-human")
    store = SqliteSessionStore(db_path)
    session = await store.create(AGENT, title="T")
    await store.append(
        session.id,
        [UserMessage(id="m1", content=(TextPart("hello"),), author=author)],
        expected_count=0,
    )
    await store.aclose()

    reopened = SqliteSessionStore(db_path)
    got = await reopened.get(session.id)
    assert got.messages[0].author == author
    await reopened.aclose()
