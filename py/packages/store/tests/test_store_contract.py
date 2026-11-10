"""Protocol contract tests for session stores and memory.

Every implementation must pass these tests. Add a factory to the relevant
``*_IMPLEMENTATIONS`` list when a real adapter arrives; the tests assert only
what the ``SessionStore`` and ``Memory`` protocols promise.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from aodev_core.domain import MemoryRecord, Message
from aodev_core.errors import SessionNotFound
from aodev_core.protocols import Memory, SessionStore
from aodev_store import InMemorySessionStore, StubMemory

SESSION_STORE_IMPLEMENTATIONS = [
    pytest.param(InMemorySessionStore, id="in-memory"),
]

MEMORY_IMPLEMENTATIONS = [
    pytest.param(StubMemory, id="stub"),
]


@pytest.fixture(params=SESSION_STORE_IMPLEMENTATIONS)
def session_store(request: pytest.FixtureRequest) -> SessionStore:
    return request.param()


@pytest.fixture(params=MEMORY_IMPLEMENTATIONS)
def memory(request: pytest.FixtureRequest) -> Memory:
    return request.param()


async def test_session_store_satisfies_the_protocol(session_store: SessionStore) -> None:
    assert isinstance(session_store, SessionStore)


async def test_create_then_get_returns_the_same_session(
    session_store: SessionStore,
) -> None:
    created = await session_store.create("session-1")

    assert created.id == "session-1"
    assert (await session_store.get("session-1")).id == "session-1"


async def test_append_preserves_order(session_store: SessionStore) -> None:
    await session_store.create("session-1")
    messages = [
        Message(id="message-1", role="user", content="one"),
        Message(id="message-2", role="assistant", content="two"),
    ]

    for message in messages:
        await session_store.append("session-1", [message])

    stored = await session_store.get("session-1")
    assert stored.messages == tuple(messages)


async def test_unknown_session_raises_session_not_found(
    session_store: SessionStore,
) -> None:
    with pytest.raises(SessionNotFound):
        await session_store.get("missing")


async def test_memory_satisfies_the_protocol(memory: Memory) -> None:
    assert isinstance(memory, Memory)


async def test_recall_returns_memory_records(memory: Memory) -> None:
    records = await memory.recall("hello", 3)

    assert isinstance(records, Sequence)
    assert all(isinstance(record, MemoryRecord) for record in records)


async def test_remember_completes(memory: Memory) -> None:
    assert await memory.remember(MemoryRecord(id="memory-1", text="a fact")) is None
