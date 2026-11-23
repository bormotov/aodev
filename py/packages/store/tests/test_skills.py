import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.domain import Agent, Skill
from aodev_core.errors import SkillConflict, SkillNotFound
from aodev_core.protocols import SkillStore
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store


@pytest.fixture(params=["memory", "sqlite"])
def skill_store(
    request: pytest.FixtureRequest, tmp_path: Path
) -> InMemorySessionStore | SqliteSessionStore:
    if request.param == "sqlite":
        return SqliteSessionStore(tmp_path / "skills.db")
    return InMemorySessionStore()


async def test_shared_skills_and_attachment_integrity(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    assert isinstance(skill_store, SkillStore)
    first = await skill_store.create_skill(Skill("z", "shared", "When shared", "body"))
    second = await skill_store.create_skill(Skill("a", "shared", "When different", "body"))
    assert await skill_store.list_skills() == (second, first)
    with pytest.raises(SkillConflict):
        await skill_store.create_skill(first)

    one = await skill_store.create_agent(Agent("one", "One", skill_ids=(first.id, second.id)))
    two = await skill_store.create_agent(Agent("two", "Two", skill_ids=(first.id,)))
    assert (await skill_store.create_for_agent(one.id)).agent.skills == (first, second)
    assert (await skill_store.create_for_agent(two.id)).agent.skills == (first,)

    with pytest.raises(SkillNotFound):
        await skill_store.update_agent(replace(one, skill_ids=("missing",)))
    assert await skill_store.get_agent(one.id) == one

    with pytest.raises(SkillConflict):
        await skill_store.delete_skill(first.id)
    await skill_store.patch_agent(one.id, lambda agent: replace(agent, skill_ids=(second.id,)))
    await skill_store.update_agent(replace(two, skill_ids=()))
    await skill_store.delete_skill(first.id)
    with pytest.raises(SkillNotFound):
        await skill_store.get_skill(first.id)
    with pytest.raises(SkillNotFound):
        await skill_store.update_skill(first)


@pytest.mark.parametrize("fail", [False, True])
async def test_v6_skill_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    path = tmp_path / "legacy.db"
    store = SqliteSessionStore(path)
    all_migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 6)
        legacy.setattr(sqlite_store, "MIGRATIONS", all_migrations[:-1])
        agent = await store.create_agent(Agent("legacy", "Legacy"))
        session = await store.create(agent.snapshot())

    if fail:
        monkeypatch.setattr(
            sqlite_store,
            "MIGRATIONS",
            (*all_migrations[:-1], (7, all_migrations[-1][1] + " INVALID SQL;")),
        )
        with pytest.raises(sqlite3.OperationalError):
            await store.schema_version()
    else:
        assert await store.schema_version() == 7
        assert await store.get_agent(agent.id) == agent
        assert await store.get(session.id) == session

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (6 if fail else 7,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        tables = db.execute("SELECT name FROM sqlite_master WHERE name = 'skills'").fetchall()
        assert bool(tables) is not fail
    with closing(sqlite3.connect(path.with_suffix(".db.bak-6"))) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (6,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("SELECT id FROM sessions").fetchone() == (session.id,)


async def test_skill_edits_and_detachment_leave_existing_snapshots(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    skill = await skill_store.create_skill(
        Skill("opaque/1", "python", "When editing Python", "# Original\n\nUse café.", "reserved")
    )
    agent = await skill_store.create_agent(Agent("agent", "Agent", skill_ids=(skill.id,)))
    original = await skill_store.create_for_agent(agent.id)

    updated = replace(skill, name="new", description="New use", body="New", project_label=None)
    await skill_store.update_skill(updated)
    assert (await skill_store.create_for_agent(agent.id)).agent.skills == (updated,)

    if isinstance(skill_store, SqliteSessionStore):
        await skill_store.aclose()
        skill_store = SqliteSessionStore(skill_store.db_path)
    assert await skill_store.get_skill(skill.id) == updated
    assert (await skill_store.list_agents()).items == (agent,)
    await skill_store.update_agent(replace(agent, skill_ids=()))
    await skill_store.delete_skill(skill.id)
    assert (await skill_store.create_for_agent(agent.id)).agent.skills == ()
    assert (await skill_store.get(original.id)).agent.skills == (skill,)
