import asyncio
import sqlite3
from dataclasses import replace

import pytest
from aodev_core.domain import Agent, Skill
from aodev_core.errors import SkillConflict, SkillNotFound
from aodev_core.integrations import IntegrationSettings
from aodev_store import sqlite as sqlite_store
from aodev_store.sessions import InMemorySessionStore
from aodev_store.sqlite import SqliteSessionStore

pytestmark = pytest.mark.asyncio


async def test_integration_migration_and_reopen(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    agent = Agent("agent", "Agent")
    with monkeypatch.context() as old_version:
        old_version.setattr(sqlite_store, "SCHEMA_VERSION", 13)
        old_version.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 13)
        )
        old_store = SqliteSessionStore(path)
        await old_store.create_agent(agent)
        session = await old_store.create_for_agent(agent.id)
        await old_store.aclose()

    store = SqliteSessionStore(path)
    assert (await store.get(session.id)).agent.integration_ids == ()
    updated = replace(agent, integration_ids=("second", "first"))
    await store.update_agent(updated)
    settings = IntegrationSettings("https://integration.example", credential=b"ciphertext")
    await store.patch_integration("second", lambda _: settings)
    await store.aclose()

    reopened = SqliteSessionStore(path)
    assert await reopened.get_agent(agent.id) == updated
    assert (await reopened.get(session.id)).agent.integration_ids == updated.integration_ids
    assert await reopened.get_integrations(("second",)) == {"second": (settings, None)}
    await reopened.aclose()
    with sqlite3.connect(tmp_path / "sessions.db.bak-13") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (13,)
        assert backup.execute("SELECT id FROM agents").fetchall() == [(agent.id,)]


@pytest.mark.parametrize("persistent", [True, False])
async def test_integration_skill_reference_integrity(tmp_path, persistent):
    store = SqliteSessionStore(tmp_path / "sessions.db") if persistent else InMemorySessionStore()
    skill = await store.create_skill(Skill("skill", "Skill", "Description", "Content"))
    saved = IntegrationSettings("https://integration.example", skill.id, b"first")
    await store.patch_integration("one", lambda _: saved)
    with pytest.raises(SkillConflict):
        await store.delete_skill(skill.id)
    with pytest.raises(SkillNotFound):
        await store.patch_integration(
            "one", lambda _: replace(saved, skill_id="missing", credential=b"changed")
        )
    assert await store.get_integrations(("one",), include_skills=True) == {"one": (saved, skill)}
    await store.patch_integration("one", lambda _: replace(saved, skill_id=None))
    await store.delete_skill(skill.id)
    await store.aclose()


async def test_integration_attachment_races_with_skill_deletion(tmp_path):
    path = tmp_path / "sessions.db"
    attaching = SqliteSessionStore(path)
    deleting = SqliteSessionStore(path)
    skill = await attaching.create_skill(Skill("skill", "Skill", "Description", "Content"))
    settings = IntegrationSettings("https://integration.example", skill.id)
    attach, delete = await asyncio.gather(
        attaching.patch_integration("one", lambda _: settings),
        deleting.delete_skill(skill.id),
        return_exceptions=True,
    )
    if isinstance(attach, SkillNotFound):
        assert delete is None
        assert await attaching.get_integrations(("one",)) == {}
    else:
        assert attach == settings and isinstance(delete, SkillConflict)
        assert await attaching.get_integrations(("one",), include_skills=True) == {
            "one": (settings, skill)
        }
    await attaching.aclose()
    await deleting.aclose()
