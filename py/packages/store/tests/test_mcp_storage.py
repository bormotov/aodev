import asyncio
import sqlite3
from dataclasses import replace

import pytest
from aodev_core.domain import Agent, Skill
from aodev_core.errors import SkillConflict, SkillNotFound
from aodev_core.integrations import IntegrationSettings
from aodev_store import sqlite as sqlite_store
from aodev_store.mcp import McpRecord, McpRecordInUse, McpRecordNotFound, McpRevisionConflict
from aodev_store.sqlite import SqliteSessionStore


async def test_upgrade_and_reopen(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    native = IntegrationSettings("https://integration.example", credential=b"native-ciphertext")
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", 34)
        legacy.setattr(
            sqlite_store, "MIGRATIONS", tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= 34)
        )
        store = SqliteSessionStore(path)
        await store.create_agent(Agent("agent", "Agent", integration_ids=("native",)))
        await store.patch_integration("native", lambda _: native)
        await store.aclose()
    store = SqliteSessionStore(path)
    assert await store.schema_version() == sqlite_store.SCHEMA_VERSION
    assert (await store.get_agent("agent")).integration_ids == ("native",)
    assert await store.get_integrations(("native",)) == {"native": (native, None)}
    assert await store.list_mcp_integrations() == ()
    skill = await store.create_skill(Skill("skill", "Skill", "Instructions", "Body"))
    record = McpRecord(
        "mcp",
        "MCP",
        {"type": "stdio", "command": "/fixture", "args": []},
        skill_id=skill.id,
        credentials=b"encrypted",
        snapshot_revision=1,
        snapshot=({"name": "echo", "input_schema": {}},),
    )
    await store.create_mcp_integration(record)
    with pytest.raises(SkillConflict):
        await store.delete_skill(skill.id)
    with pytest.raises(SkillNotFound):
        await store.patch_mcp_integration(
            record.id, lambda old: replace(old, skill_id="missing", credentials=b"changed")
        )
    with pytest.raises(McpRevisionConflict):
        await store.patch_mcp_integration(record.id, lambda old: old, expected_revision=2)
    await store.aclose()
    reopened = SqliteSessionStore(path)
    assert await reopened.get_mcp_integration(record.id) == record
    await reopened.delete_mcp_integration(record.id)
    assert await reopened.get_skill(skill.id) == skill
    await reopened.aclose()
    with sqlite3.connect(f"{path}.bak-34") as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (34,)
        assert backup.execute("SELECT id FROM agents").fetchall() == [("agent",)]


async def test_reference_races_with_removal(tmp_path):
    path = tmp_path / "sessions.db"
    selecting = SqliteSessionStore(path)
    removing = SqliteSessionStore(path)
    record = McpRecord("mcp", "MCP", {"type": "stdio", "command": "/fixture"})
    await selecting.create_mcp_integration(record)
    agent = Agent("agent", "Agent", integration_ids=(record.id,))
    selected, deleted = await asyncio.gather(
        selecting.create_agent(agent),
        removing.delete_mcp_integration(record.id),
        return_exceptions=True,
    )
    if isinstance(selected, McpRecordNotFound):
        assert deleted is None
    else:
        assert selected == agent
        assert isinstance(deleted, McpRecordInUse)
    await selecting.aclose()
    await removing.aclose()


async def test_call_timeout_upgrade_and_rollback(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    prior_version = sqlite_store.SCENARIO_RUNS_SCHEMA_VERSION
    old_values = (
        "mcp",
        "MCP",
        '{"type":"stdio","command":"/fixture","args":[]}',
        17,
        None,
        b"encrypted",
        4,
        "ready",
        None,
        None,
        4,
        '[{"name":"echo","input_schema":{}}]',
    )
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", prior_version)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(m for m in sqlite_store.MIGRATIONS if m[0] <= prior_version),
        )
        store = SqliteSessionStore(path)
        assert await store.schema_version() == prior_version
        await store.aclose()
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO mcp_integrations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", old_values
        )
    store = SqliteSessionStore(path)
    record = await store.get_mcp_integration("mcp")
    assert record.call_timeout_seconds == 330
    assert record.idle_timeout_seconds == 17
    assert record.credentials == b"encrypted"
    assert record.revision == record.snapshot_revision == 4
    assert record.snapshot == ({"name": "echo", "input_schema": {}},)
    assert record.status == "ready"
    updated = await store.patch_mcp_integration(
        "mcp",
        lambda old: replace(old, call_timeout_seconds=90, revision=old.revision + 1),
    )
    with pytest.raises(McpRevisionConflict):
        await store.patch_mcp_integration(
            "mcp",
            lambda old: replace(old, call_timeout_seconds=1),
            expected_revision=record.revision,
        )
    assert await store.get_mcp_integration("mcp") == updated
    await store.aclose()

    backup = path.with_name(f"{path.name}.bak-{prior_version}")
    with sqlite3.connect(backup) as old_db, sqlite3.connect(tmp_path / "restored.db") as restored:
        assert old_db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        old_db.backup(restored)
        assert restored.execute("PRAGMA user_version").fetchone() == (prior_version,)
        assert restored.execute("SELECT * FROM mcp_integrations").fetchone() == old_values

    reopened = SqliteSessionStore(path)
    assert await reopened.get_mcp_integration("mcp") == updated
    await reopened.aclose()
    with sqlite3.connect(path) as db:
        for invalid in (None, 0, 1.5, 86401):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("UPDATE mcp_integrations SET call_timeout_seconds = ?", (invalid,))
        assert db.execute("SELECT call_timeout_seconds FROM mcp_integrations").fetchone() == (90,)


async def test_fresh_call_timeout_round_trip(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    record = McpRecord("mcp", "MCP", {"type": "stdio", "command": "/fixture"})
    assert (await store.create_mcp_integration(record)).call_timeout_seconds == 330
    assert await store.get_mcp_integration(record.id) == record
    await store.aclose()
