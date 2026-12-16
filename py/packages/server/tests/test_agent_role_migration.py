import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from aodev_core.agent_roles import AgentSettingValues
from aodev_server.agent_defaults import AgentDefaultsCatalog, AgentDefaultsUnavailable
from aodev_server.agent_role_settings import migrate_role_settings
from aodev_store import SqliteSessionStore
from aodev_store.sqlite import BACKEND_ERROR_HISTORY_SCHEMA_VERSION, MIGRATIONS


def legacy_database(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        for version, sql in MIGRATIONS:
            if version > BACKEND_ERROR_HISTORY_SCHEMA_VERSION:
                break
            db.executescript(sql)
        db.execute(f"PRAGMA user_version={BACKEND_ERROR_HISTORY_SCHEMA_VERSION}")
        for agent_id, workspace, archived in (("active", None, 0), ("archived", "space", 1)):
            config = {
                "id": agent_id,
                "name": agent_id,
                "backend_id": "stub",
                "max_steps": 100,
                "system_prompt": "",
                "memory_tools": ["memory_read", "memory_search"],
                "integration_ids": ["unknown"],
            }
            db.execute(
                "INSERT INTO agents(id, config, workspace_id, archived) VALUES (?, ?, ?, ?)",
                (agent_id, json.dumps(config), workspace, archived),
            )
        db.execute(
            "INSERT INTO agent_skill_attachments(agent_id, kind, reference, position) "
            "VALUES ('archived', 'disk', '/space/missing', 0)"
        )


async def test_upgrade_keeps_legacy_on_failed_discovery_and_preserves_later_pins(
    tmp_path: Path,
) -> None:
    path = tmp_path / "sessions.db"
    legacy_database(path)
    store = SqliteSessionStore(path)
    catalog = AgentDefaultsCatalog(store, {}, integration_ids=("linear",))

    with pytest.raises(AgentDefaultsUnavailable):
        await migrate_role_settings(store, catalog)
    assert (await store.get_agent("active")).role_settings is None
    assert (await store.get_agent("archived")).role_settings is None

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    catalog = replace(catalog, workspace_roots={"space": workspace})
    await migrate_role_settings(store, catalog)
    active = await store.get_agent("active")
    archived = await store.get_agent("archived")
    for agent in (active, archived):
        assert agent.role_settings.role_id is None
        assert agent.role_settings.overrides.tools == {
            "memory_add": False,
            "memory_update": False,
            "memory_delete": False,
        }
        assert agent.role_settings.overrides.integrations == {"linear": False, "unknown": True}
        assert agent.role_settings.order.tools == ("memory_read", "memory_search")
    assert archived.archived and archived.workspace_id == "space"
    assert archived.role_settings.overrides.skills == {"/space/missing": True}
    assert active.role_settings.overrides.memory_save_on_events is None
    assert active.role_settings.overrides.system_information is False
    await store.patch_agent(
        "active",
        lambda current: replace(
            current,
            role_settings=replace(
                current.role_settings,
                overrides=current.role_settings.overrides.patch({"tools": {"memory_read": True}}),
            ),
        ),
    )
    reopened = SqliteSessionStore(path)
    await migrate_role_settings(reopened, replace(catalog, skills=reopened, workspace_roots={}))
    overrides: AgentSettingValues = (await reopened.get_agent("active")).role_settings.overrides
    assert overrides.tools["memory_read"] is True
    backup = path.with_name(f"{path.name}.bak-{BACKEND_ERROR_HISTORY_SCHEMA_VERSION}")
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 30
        assert db.execute("SELECT id FROM agents ORDER BY id").fetchall() == [
            ("active",),
            ("archived",),
        ]
        assert "role_settings" not in {row[1] for row in db.execute("PRAGMA table_info(agents)")}
