import sqlite3
from dataclasses import replace

import pytest
from aodev_core.domain import Agent
from aodev_store.sessions import InMemorySessionStore
from aodev_store.sqlite import SqliteSessionStore


@pytest.mark.asyncio
@pytest.mark.parametrize("persistent", [False, True])
async def test_system_information_setting_defaults_off_and_persists(tmp_path, persistent):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path) if persistent else InMemorySessionStore()
    default = await store.create_agent(Agent("default", "Default"))
    enabled = await store.create_agent(Agent("enabled", "Enabled", system_information_enabled=True))
    assert default.system_information_enabled is False
    assert enabled.system_information_enabled is True

    preserved = await store.update_agent(replace(enabled, name="Renamed"))
    assert preserved.system_information_enabled is True
    await store.update_agent(replace(enabled, system_information_enabled=False))
    assert (await store.get_agent("enabled")).system_information_enabled is False

    if persistent:
        await store.aclose()
        reopened = SqliteSessionStore(path)
        assert (await reopened.get_agent("default")).system_information_enabled is False
        assert (await reopened.get_agent("enabled")).system_information_enabled is False
        await reopened.aclose()


async def test_legacy_agent_record_without_setting_resolves_to_false(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    await store.create_agent(Agent("legacy", "Legacy"))
    await store.aclose()

    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE agents SET config = json_remove(config, '$.system_information_enabled') "
            "WHERE id = 'legacy'"
        )
        connection.commit()

    reopened = SqliteSessionStore(path)
    assert (await reopened.get_agent("legacy")).system_information_enabled is False
    await reopened.aclose()


def test_system_information_setting_rejects_non_boolean_values():
    with pytest.raises(ValueError):
        Agent("agent", "Agent", system_information_enabled=1)  # type: ignore[arg-type]
