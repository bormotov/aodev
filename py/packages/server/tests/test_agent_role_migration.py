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
from aodev_store.sqlite import (
    AGENT_ROLE_SCHEMA_VERSION,
    BACKEND_ERROR_HISTORY_SCHEMA_VERSION,
    CONFIGURATION_OUTCOMES_SCHEMA_VERSION,
    MEMORY_PERMISSIONS_SCHEMA_VERSION,
    MIGRATIONS,
)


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


async def test_layered_proposal_grant_survives_upgrade_and_reset(tmp_path: Path) -> None:
    path = tmp_path / "sessions.db"
    with closing(sqlite3.connect(path)) as db, db:
        for version, sql in MIGRATIONS:
            if version > AGENT_ROLE_SCHEMA_VERSION:
                break
            db.executescript(sql)
        db.execute(f"PRAGMA user_version={AGENT_ROLE_SCHEMA_VERSION}")
        for agent_id, granted in (("legacy-grant", True), ("legacy-denial", False)):
            config = {
                "id": agent_id,
                "name": agent_id,
                "change_plans_enabled": granted,
                "capability_ceiling": ["submit_change_plan"],
            }
            db.execute(
                "INSERT INTO agents(id, config, role_settings, archived) VALUES (?, ?, ?, 0)",
                (
                    agent_id,
                    json.dumps(config),
                    '{"overrides":{"system_information":false},"order":{}}',
                ),
            )
    store = SqliteSessionStore(path)
    grant = await store.get_agent("legacy-grant")
    denial = await store.get_agent("legacy-denial")
    assert grant.role_settings.overrides.to_dict() == {
        "system_information": False,
        "change_plans": True,
    }
    assert denial.role_settings.overrides.change_plans is False
    assert grant.capability_ceiling == ("submit_change_plan",)

    await store.patch_agent(
        grant.id,
        lambda current: replace(
            current,
            role_settings=replace(
                current.role_settings,
                overrides=current.role_settings.overrides.patch({"change_plans": None}),
            ),
        ),
    )
    reopened = SqliteSessionStore(path)
    assert (await reopened.get_agent(grant.id)).role_settings.overrides.change_plans is None
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == MEMORY_PERMISSIONS_SCHEMA_VERSION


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
        assert agent.role_settings.order.tools == ()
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


async def test_memory_permissions_migrate_old_effective_values_atomically(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    pairs = ((False, False), (False, True), (True, False), (True, True))
    with closing(sqlite3.connect(path)) as db, db:
        for version, sql in MIGRATIONS:
            if version > CONFIGURATION_OUTCOMES_SCHEMA_VERSION:
                break
            db.executescript(sql)
        db.execute(f"PRAGMA user_version={CONFIGURATION_OUTCOMES_SCHEMA_VERSION}")
        for index, (read, search) in enumerate(pairs):
            role_id = f"role-{index}"
            overrides = {"tools": {"memory_read": read, "memory_search": search, "exec": False}}
            db.execute(
                "INSERT INTO agent_roles(id, name, overrides, archived) VALUES (?, ?, ?, ?)",
                (role_id, role_id, json.dumps(overrides), index == 0),
            )
            for kind, tools in (
                ("inherit", {"memory_update": False}),
                ("single-pin", {"memory_search": False, "memory_update": False}),
                ("pair-pin", {"memory_read": search, "memory_search": read}),
            ):
                agent_id = f"{role_id}-{kind}"
                config = {
                    "id": agent_id,
                    "memory_tools": ["memory_add", "memory_search", "memory_delete", "memory_read"],
                }
                settings = {
                    "overrides": {"tools": tools},
                    "order": {"tools": ["exec", "memory_search", "memory_delete", "memory_read"]},
                }
                db.execute(
                    "INSERT INTO agents(id, config, role_id, role_settings, archived) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (agent_id, json.dumps(config), role_id, json.dumps(settings), index == 0),
                )
        for name, selected in (
            ("legacy-order", ["memory_add", "memory_search", "memory_delete", "memory_read"]),
            ("legacy-empty", []),
        ):
            db.execute(
                "INSERT INTO agents(id, config, role_settings_pending, archived) "
                "VALUES (?, ?, 1, 0)",
                (name, json.dumps({"id": name, "memory_tools": selected})),
            )

    original = SqliteSessionStore._migrate_memory_permissions

    async def fail_after_updates(conn):
        await original(conn)
        raise RuntimeError("interrupted memory permissions migration")

    with monkeypatch.context() as patch:
        patch.setattr(
            SqliteSessionStore, "_migrate_memory_permissions", staticmethod(fail_after_updates)
        )
        with pytest.raises(RuntimeError, match="interrupted memory permissions migration"):
            await SqliteSessionStore(path).schema_version()
    backup = path.with_name(f"{path.name}.bak-{CONFIGURATION_OUTCOMES_SCHEMA_VERSION}")
    before = backup.read_bytes()
    with closing(sqlite3.connect(path)) as db:
        assert (
            db.execute("PRAGMA user_version").fetchone()[0] == CONFIGURATION_OUTCOMES_SCHEMA_VERSION
        )
        assert (
            '"memory_search"'
            in db.execute("SELECT overrides FROM agent_roles WHERE id='role-0'").fetchone()[0]
        )

    store = SqliteSessionStore(path)
    catalog = AgentDefaultsCatalog(store, {})
    await migrate_role_settings(store, catalog)
    for index, (read, search) in enumerate(pairs):
        role_id = f"role-{index}"
        role = await store.get_role(role_id)
        assert role.archived == (index == 0)
        assert role.overrides.tools == {"memory_read": read or search, "exec": False}
        inherited = await store.get_agent(f"{role_id}-inherit")
        assert inherited.archived == role.archived
        assert inherited.role_settings.role_id == role.id
        assert inherited.role_settings.overrides.tools == {"memory_update": False}
        assert inherited.role_settings.order.tools == ("exec", "memory_read", "memory_delete")
        assert inherited.memory_tools == ("memory_add", "memory_read", "memory_delete")
        single = await store.get_agent(f"{role_id}-single-pin")
        assert single.role_settings.overrides.tools == {"memory_read": read, "memory_update": False}
        paired = await store.get_agent(f"{role_id}-pair-pin")
        assert paired.role_settings.overrides.tools == {"memory_read": read or search}

    ordered = await store.get_agent("legacy-order")
    assert ordered.role_settings.order.tools == ("memory_add", "memory_read", "memory_delete")
    assert ordered.role_settings.overrides.tools == {"memory_update": False}
    empty = await store.get_agent("legacy-empty")
    assert empty.role_settings.overrides.tools == dict.fromkeys(
        ("memory_read", "memory_add", "memory_update", "memory_delete"), False
    )
    reopened = SqliteSessionStore(path)
    assert await reopened.schema_version() == MEMORY_PERMISSIONS_SCHEMA_VERSION
    assert await reopened.get_agent("legacy-order") == ordered
    assert await reopened.get_agent("legacy-empty") == empty
    assert backup.read_bytes() == before
