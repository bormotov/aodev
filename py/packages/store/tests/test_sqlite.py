"""SQLite-specific tests for ``SqliteSessionStore``."""

from __future__ import annotations

import asyncio
import os
import sqlite3

import pytest
from aodev_core.domain import AgentConfig, Author, TextPart, UserMessage
from aodev_core.errors import SessionConflict, SessionNotFound, StorageError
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
    assert version == 4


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
