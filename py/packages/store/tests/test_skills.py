import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.domain import Agent, Skill, SkillFile, SkillProvenance
from aodev_core.errors import SkillConflict, SkillNotFound
from aodev_core.protocols import SkillStore
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as sqlite_store


async def test_mixed_attachments_preserve_order_and_managed_links(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await skill_store.create_skill(Skill("first", "First", "Use", "body"))
    second = await skill_store.create_skill(Skill("second", "Second", "Use", "body"))
    attachments = (
        SkillAttachment(managed_id=first.id),
        SkillAttachment(ref=SkillRef.parse("/workspace/project/guide")),
        SkillAttachment(ref=SkillRef.parse("/!/Built%20in")),
        SkillAttachment(managed_id=second.id, legacy_managed=True),
    )
    agent = await skill_store.create_agent(
        Agent("mixed", "Mixed").with_skill_attachments(attachments)
    )
    with pytest.raises(SkillNotFound):
        await skill_store.patch_agent(
            agent.id,
            lambda current: replace(current, name="Changed").with_skill_attachments(
                (*attachments, SkillAttachment(managed_id="missing"))
            ),
        )
    assert await skill_store.get_agent(agent.id) == agent
    await skill_store.update_skill(replace(first, name="Renamed"))
    session = await skill_store.create_for_agent(agent.id)
    assert session.agent is not None
    assert session.agent.skill_attachments == attachments
    assert [skill.name for skill in session.agent.skills] == ["Renamed", "Second"]
    await skill_store.archive_agent(agent.id)
    with pytest.raises(SkillConflict):
        await skill_store.delete_skill(first.id)


async def test_imported_skill_data_migrates_and_survives_edits_and_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "imported-skills.db"
    migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as previous_schema:
        previous_schema.setattr(sqlite_store, "SCHEMA_VERSION", 10)
        previous_schema.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in migrations if m[0] <= 10)
        )
        store = SqliteSessionStore(path)
        old_skill = await store.create_skill(Skill("kept-id", "Imported", "Use", "old"))
        agent = await store.create_agent(Agent("attached", "Attached", skill_ids=(old_skill.id,)))
        await store.aclose()

    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await store.get_agent(agent.id)).skill_ids == (old_skill.id,)
    imported = replace(
        old_skill,
        body="# New body",
        files=(SkillFile("guide/data.json", '{"ok": true}'),),
        provenance=SkillProvenance("https://github.com/acme/skills", "a" * 40),
    )
    await store.replace_imported_skill(imported)
    await store.update_skill(replace(imported, body="# Edited manually", files=(), provenance=None))
    await store.aclose()

    reopened = SqliteSessionStore(path)
    saved = await reopened.get_skill(old_skill.id)
    assert saved.id == old_skill.id
    assert saved.body == "# Edited manually"
    assert saved.files == imported.files
    assert saved.provenance == imported.provenance
    await reopened.patch_agent(agent.id, lambda current: replace(current, skill_ids=()))
    await reopened.delete_skill(old_skill.id)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM skills").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM skill_files").fetchone() == (0,)
    with closing(sqlite3.connect(f"{path}.bak-10")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (10,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    await reopened.aclose()


async def test_v9_migrates_names_before_managed_ids_in_archived_agents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "mixed.db"
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 9)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 9)
        )
        old = SqliteSessionStore(path)
        first = await old.create_skill(Skill("first", "First", "Use", "body"))
        second = await old.create_skill(Skill("second", "Second", "Use", "body"))
        original = await old.create_agent(
            Agent(
                "archived",
                "Archived",
                archived=True,
                workspace_id="workspace",
                skill_ids=(second.id, first.id),
                skill_names=("missing", "guide"),
            )
        )
        await old.aclose()
    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    agent = await upgraded.get_agent(original.id)
    assert agent == original
    assert agent.ordered_skill_attachments == (
        SkillAttachment(ref=SkillRef.parse("/*/missing")),
        SkillAttachment(ref=SkillRef.parse("/*/guide")),
        SkillAttachment(managed_id=second.id, legacy_managed=True),
        SkillAttachment(managed_id=first.id, legacy_managed=True),
    )
    with pytest.raises(SkillConflict):
        await upgraded.delete_skill(second.id)
    with closing(sqlite3.connect(f"{path}.bak-9")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (9,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    await upgraded.aclose()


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
async def test_v6_skill_migration_and_session_config_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    path = tmp_path / "legacy.db"
    store = SqliteSessionStore(path)
    all_migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 6)
        legacy.setattr(sqlite_store, "MIGRATIONS", tuple(m for m in all_migrations if m[0] <= 6))
        agent = await store.create_agent(Agent("legacy", "Legacy"))

    with monkeypatch.context() as skill_migration:
        skill_migration.setattr(sqlite_store, "SCHEMA_VERSION", 7)
        skill_migration.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in all_migrations if m[0] <= 7)
        )
        assert await store.schema_version() == 7
        session_id = "legacy-session"
        async with store._connect() as conn:
            await conn.execute(
                """
                INSERT INTO sessions
                    (id, agent_id, agent, title, created_at, updated_at, agent_ref)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    agent.id,
                    json.dumps(
                        {
                            "id": agent.id,
                            "name": agent.name,
                            "system_prompt": agent.system_prompt,
                            "max_steps": agent.max_steps,
                            "backend_id": agent.backend_id,
                            "model": agent.model,
                        }
                    ),
                    "",
                    "2026-01-01T00:00:00+00:00",
                    "2026-01-01T00:00:00+00:00",
                    agent.id,
                ),
            )
            await conn.commit()

    if fail:
        monkeypatch.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(
                (version, sql + " INVALID SQL;" if version == 8 else sql)
                for version, sql in all_migrations
            ),
        )
        with pytest.raises(sqlite3.OperationalError):
            await store.schema_version()
    else:
        assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
        assert await store.get_agent(agent.id) == agent
        assert (await store.get(session_id)).agent == agent.snapshot()

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (
            7 if fail else sqlite_store.SCHEMA_VERSION,
        )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        tables = db.execute("SELECT name FROM sqlite_master WHERE name = 'skills'").fetchall()
        assert tables
    with closing(sqlite3.connect(path.with_suffix(".db.bak-6"))) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (6,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    if fail:
        with closing(sqlite3.connect(path.with_suffix(".db.bak-7"))) as backup:
            assert backup.execute("PRAGMA user_version").fetchone() == (7,)


async def test_skill_edits_and_detachment_change_existing_sessions(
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
    assert (await skill_store.get(original.id)).agent.skills == (updated,)

    if isinstance(skill_store, SqliteSessionStore):
        await skill_store.aclose()
        skill_store = SqliteSessionStore(skill_store.db_path)
    assert await skill_store.get_skill(skill.id) == updated
    assert (await skill_store.list_agents()).items == (agent,)
    await skill_store.update_agent(replace(agent, skill_ids=()))
    await skill_store.delete_skill(skill.id)
    assert (await skill_store.create_for_agent(agent.id)).agent.skills == ()
    assert (await skill_store.get(original.id)).agent.skills == ()


async def test_managed_names_patch_and_pagination(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    import asyncio

    from aodev_core.errors import SkillNameConflict
    from aodev_core.protocols import ManagedSkillStore

    assert isinstance(skill_store, ManagedSkillStore)
    whitespace = (
        "\t\n\v\f\r\x1c\x1d\x1e\x1f \x85\xa0\u1680"
        + "".join(chr(code) for code in range(0x2000, 0x200B))
        + "\u2028\u2029\u202f\u205f\u3000"
    )
    first = Skill("a", whitespace + "Name" + whitespace, "Use", "body")
    results = await asyncio.gather(
        skill_store.create_managed_skill(first),
        skill_store.create_managed_skill(replace(first, id="b")),
        return_exceptions=True,
    )
    assert all(
        not isinstance(result, BaseException) or isinstance(result, SkillNameConflict)
        for result in results
    ), [repr(result) for result in results]
    assert sum(isinstance(result, Skill) for result in results) == 1
    assert sum(isinstance(result, SkillNameConflict) for result in results) == 1
    saved = next(result for result in results if isinstance(result, Skill))
    assert saved.name == "Name"
    await asyncio.gather(
        skill_store.patch_skill(saved.id, lambda skill: replace(skill, body="new")),
        skill_store.patch_skill(
            saved.id, lambda skill: replace(skill, description="new description")
        ),
    )
    updated = await skill_store.get_skill(saved.id)
    assert (updated.body, updated.description) == ("new", "new description")
    await skill_store.create_managed_skill(Skill("c", "name", "Use", ""))
    await skill_store.create_managed_skill(Skill("d", "Na  me", "Use", ""))
    for identity in ("c", "d"):
        with pytest.raises(SkillNameConflict):
            await skill_store.patch_skill(identity, lambda skill: replace(skill, name="\tName\n"))
    page = await skill_store.list_skills_page(limit=1)
    assert page.items == (updated,) and page.cursor == saved.id
    await skill_store.patch_skill(saved.id, lambda skill: replace(skill, name="Renamed"))
    tail = await skill_store.list_skills_page(limit=2, cursor=page.cursor)
    assert [skill.id for skill in tail.items] == ["c", "d"]
    assert tail.cursor is None
    for limit in (0, 201):
        with pytest.raises(ValueError):
            await skill_store.list_skills_page(limit=limit)
    with pytest.raises(ValueError):
        await skill_store.patch_skill(saved.id, lambda skill: replace(skill, id="different"))
    assert (await skill_store.get_skill(saved.id)).id == saved.id


async def test_managed_import_create_and_compare_replace_are_atomic(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    import asyncio

    from aodev_core.errors import SkillNameConflict

    source = Skill("stable", "Before", "Old use", "old", project_label="project")
    original = await skill_store.create_managed_skill(source)
    agent = await skill_store.create_agent(Agent("attached", "Attached", skill_ids=(source.id,)))
    imported = replace(
        source,
        name="After",
        description="New use",
        body="new body",
        files=(SkillFile("guide.md", "guide"),),
        provenance=SkillProvenance("https://github.com/example/skills", "b" * 40),
    )
    saved = await skill_store.install_managed_skill(imported, expected=original)
    assert saved.id == original.id
    assert saved.project_label == "project"
    assert (await skill_store.get_agent(agent.id)).skill_ids == (original.id,)

    stale = saved
    edited = await skill_store.patch_skill(
        saved.id, lambda current: replace(current, body="manual")
    )
    with pytest.raises(SkillConflict, match="changed since installation preview"):
        await skill_store.install_managed_skill(replace(stale, body="stale import"), expected=stale)
    assert await skill_store.get_skill(saved.id) == edited

    await skill_store.create_skill(replace(edited, id="historical", name="After"))
    with pytest.raises(SkillNameConflict):
        await skill_store.install_managed_skill(
            replace(edited, body="must not write"), expected=edited
        )
    assert await skill_store.get_skill(saved.id) == edited

    results = await asyncio.gather(
        skill_store.install_managed_skill(Skill("new-a", "Concurrent", "Use", "A")),
        skill_store.install_managed_skill(Skill("new-b", "Concurrent", "Use", "B")),
        return_exceptions=True,
    )
    assert sum(isinstance(item, Skill) for item in results) == 1
    assert sum(isinstance(item, SkillNameConflict) for item in results) == 1


async def test_managed_import_failed_sqlite_write_rolls_back(tmp_path: Path) -> None:
    store = SqliteSessionStore(tmp_path / "failed-import.db")
    current = await store.create_managed_skill(Skill("stable", "Name", "Use", "before"))
    async with store._connect() as conn:
        await conn.execute(
            "CREATE TRIGGER reject_skill_bundle BEFORE UPDATE ON skills "
            "BEGIN SELECT RAISE(ABORT, 'write rejected'); END"
        )
    replacement = replace(
        current,
        body="after",
        files=(SkillFile("guide.txt", "data"),),
        provenance=SkillProvenance("https://github.com/example/skills", "c" * 40),
    )
    with pytest.raises(sqlite3.IntegrityError, match="write rejected"):
        await store.install_managed_skill(replacement, expected=current)
    assert await store.get_skill(current.id) == current
    await store.aclose()


async def test_legacy_duplicate_names_remain_editable(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await skill_store.create_skill(Skill("a", "\tName\n", "Use", "old"))
    await skill_store.create_skill(replace(first, id="b", name="Name"))
    updated = await skill_store.patch_skill(first.id, lambda skill: replace(skill, body="new"))
    assert updated.name == "Name"
    assert updated.body == "new"
    assert len(await skill_store.list_skills()) == 2


async def test_managed_concurrent_renames_are_atomic(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    import asyncio

    from aodev_core.errors import SkillNameConflict

    for identity in ("a", "b"):
        await skill_store.create_managed_skill(Skill(identity, identity, "Use", "original"))
    results = await asyncio.gather(
        *(
            skill_store.patch_skill(
                identity, lambda skill: replace(skill, name="Shared", body="new")
            )
            for identity in ("a", "b")
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(result, SkillNameConflict) for result in results) == 1
    skills = await skill_store.list_skills()
    loser = next(skill for skill in skills if skill.name != "Shared")
    assert loser.body == "original"


async def test_attachment_delete_and_capture_races(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    import asyncio

    skill = await skill_store.create_skill(Skill("skill", "Name", "Use", "captured"))
    agent = await skill_store.create_agent(Agent("agent", "Agent"))
    results = await asyncio.gather(
        skill_store.patch_agent(
            agent.id, lambda current: replace(current, name="New", skill_ids=(skill.id,))
        ),
        skill_store.delete_skill(skill.id),
        return_exceptions=True,
    )
    current = await skill_store.get_agent(agent.id)
    if current.skill_ids:
        assert isinstance(results[1], SkillConflict)
        assert await skill_store.get_skill(skill.id) == skill
        session, _ = await asyncio.gather(
            skill_store.create_for_agent(agent.id),
            skill_store.patch_agent(agent.id, lambda current: replace(current, skill_ids=())),
        )
        assert session.agent.skills in ((), (skill,))
        await skill_store.delete_skill(skill.id)
        assert (await skill_store.get(session.id)).agent.skills == ()
    else:
        assert isinstance(results[0], SkillNotFound)
        assert current == agent
        with pytest.raises(SkillNotFound):
            await skill_store.get_skill(skill.id)


async def test_archived_reference_survives_reopen(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    skill = await skill_store.create_skill(Skill("skill", "Name", "Use", "body"))
    agent = await skill_store.create_agent(Agent("agent", "Agent", skill_ids=(skill.id,)))
    session = await skill_store.create_for_agent(agent.id)
    await skill_store.archive_agent(agent.id)
    with pytest.raises(SkillConflict):
        await skill_store.delete_skill(skill.id)
    with pytest.raises(SkillNotFound):
        await skill_store.update_agent(replace(agent, name="Changed", skill_ids=("missing",)))
    assert (await skill_store.get_agent(agent.id)).name == agent.name
    if isinstance(skill_store, SqliteSessionStore):
        path = skill_store.db_path
        await skill_store.aclose()
        reopened = SqliteSessionStore(path)
        assert await reopened.schema_version() == sqlite_store.SCHEMA_VERSION
        assert await reopened.get(session.id) == session
        assert await reopened.get_skill(skill.id) == skill
        assert not path.with_suffix(".db.bak-7").exists()


@pytest.mark.asyncio
async def test_managed_link_replacement_preserves_named_attachments(
    skill_store: InMemorySessionStore | SqliteSessionStore,
) -> None:
    first = await skill_store.create_skill(Skill("first", "Before", "Use", "body"))
    second = await skill_store.create_skill(Skill("second", "Second", "Use", "body"))
    agent = await skill_store.create_agent(
        Agent("agent-names", "Agent", skill_ids=(first.id,), skill_names=("local-guide",))
    )
    updated = await skill_store.patch_agent(
        agent.id, lambda current: replace(current, skill_ids=(second.id,))
    )
    assert updated.skill_ids == (second.id,)
    assert updated.skill_names == ("local-guide",)
    await skill_store.patch_skill(first.id, lambda current: replace(current, name="Renamed"))
    assert (await skill_store.get_agent(agent.id)).skill_names == ("local-guide",)


@pytest.mark.asyncio
async def test_v8_to_v9_migration_preserves_managed_links_sessions_and_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "skills-v8.db"
    all_migrations = sqlite_store.MIGRATIONS
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 8)
        legacy.setattr(sqlite_store, "MIGRATIONS", tuple(m for m in all_migrations if m[0] <= 8))
        old = SqliteSessionStore(path)
        skill = await old.create_skill(Skill("managed", "Managed", "Use", "body"))
        agent = await old.create_agent(Agent("agent", "Agent", skill_ids=(skill.id,)))
        session_id = "legacy-session"
        async with old._connect() as conn:
            await conn.execute(
                "INSERT INTO sessions (id, agent_id, title, created_at, updated_at, agent_ref) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    agent.id,
                    "Legacy",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                    agent.id,
                ),
            )
            await conn.execute(
                "INSERT INTO messages (session_id, seq, role, content_json, tool_calls, "
                "created_at, id, author_json) "
                "VALUES (?, 1, 'user', ?, '[]', ?, ?, ?)",
                (
                    session_id,
                    '[{"type":"text","text":"kept"}]',
                    "2026-01-01T00:00:00Z",
                    "history",
                    '{"kind":"human","id":"local-human"}',
                ),
            )
            await conn.commit()
        await old.aclose()

    upgraded = SqliteSessionStore(path)
    assert await upgraded.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await upgraded.get_agent(agent.id)).skill_ids == (skill.id,)
    assert (await upgraded.get(session_id)).messages[0].id == "history"
    with closing(sqlite3.connect(f"{path}.bak-8")) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA user_version").fetchone() == (8,)
    await upgraded.aclose()
