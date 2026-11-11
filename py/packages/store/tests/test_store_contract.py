"""Protocol contract tests for session stores.

Parametrised over the in-memory and SQLite implementations. Every store must
pass these tests; they assert only what the ``SessionStore`` protocol promises.
"""

from __future__ import annotations

import os

import pytest
from aodev_core.domain import AgentConfig, Message, SessionSummary
from aodev_core.errors import AmbiguousSessionId, SessionConflict, SessionNotFound
from aodev_core.protocols import SessionStore
from aodev_store import InMemorySessionStore, SqliteSessionStore

AGENT = AgentConfig(id="agent-1", name="aodev", system_prompt="Be nice.")
OTHER_AGENT = AgentConfig(id="agent-2", name="other")


@pytest.fixture(params=[InMemorySessionStore, SqliteSessionStore], ids=["in-memory", "sqlite"])
async def session_store(request: pytest.FixtureRequest, tmp_path) -> SessionStore:
    if request.param is SqliteSessionStore:
        db_path = os.path.join(str(tmp_path), "sessions.db")
        store: SessionStore = request.param(db_path)  # type: ignore[arg-type]
    else:
        store = request.param()  # type: ignore[call-arg]
    yield store
    await store.aclose()


async def _create(store: SessionStore, agent: AgentConfig = AGENT, title: str = "t"):
    return await store.create(agent, title=title)


async def test_session_store_satisfies_the_protocol(session_store: SessionStore) -> None:
    assert isinstance(session_store, SessionStore)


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
        Message(id="message-1", role="user", content="one"),
        Message(id="message-2", role="assistant", content="two"),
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
            [Message(id="m", role="user", content="x")],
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
            [Message(id="m", role="user", content="x")],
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
        Message(id="m-1", role="user", content="one"),
        Message(id="m-2", role="assistant", content="two"),
    ]
    await session_store.append(session.id, messages, expected_count=0)
    stored = await session_store.get(session.id)
    assert [(m.role, m.content) for m in stored.messages] == [(m.role, m.content) for m in messages]
