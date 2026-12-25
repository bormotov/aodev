"""Mention metadata migration preserves legacy groups and leaves old messages unmarked."""

import sqlite3

import pytest
from aodev_core.agent_roles import AgentRole
from aodev_core.domain import (
    Agent,
    AssistantMessage,
    SessionAgentMemberConfig,
    TextPart,
    UserMessage,
)
from aodev_store import SqliteSessionStore
from aodev_store import sqlite as sqlite_store

pytestmark = pytest.mark.asyncio


async def test_v43_upgrade_preserves_incompatible_roster_and_does_not_backfill_attention(
    tmp_path, monkeypatch
):
    path = tmp_path / "sessions.db"
    previous_version = sqlite_store.GROUP_MENTIONS_SCHEMA_VERSION - 1
    with monkeypatch.context() as legacy:
        legacy.setattr(sqlite_store, "SCHEMA_VERSION", previous_version)
        legacy.setattr(
            sqlite_store,
            "MIGRATIONS",
            tuple(item for item in sqlite_store.MIGRATIONS if item[0] <= previous_version),
        )
        store = SqliteSessionStore(path)
        agent = await store.create_agent(Agent("legacy-group-agent", "Agent"))
        role = await store.create_role(AgentRole("role-review", "Reviewer"))
        session = await store.create_group_for_agents(
            (
                SessionAgentMemberConfig(agent.id, "LeadReviewer", (role.id,)),
                SessionAgentMemberConfig(agent.id, "Jo"),
            )
        )
        compatible = await store.create_group_for_agents(
            (
                SessionAgentMemberConfig(agent.id, "Sam"),
                SessionAgentMemberConfig(agent.id, "Jo"),
            )
        )
        await store.append(
            session.id,
            [
                UserMessage("old-user", (TextPart("@Jo"),)),
                AssistantMessage("old-reply", (TextPart("@user please decide"),)),
            ],
        )
        await store.aclose()
    with sqlite3.connect(path) as database:
        database.execute(
            "UPDATE session_participants SET display_name = 'Lead Reviewer' "
            "WHERE session_id = ? AND display_name = 'LeadReviewer'",
            (session.id,),
        )

    upgraded = SqliteSessionStore(path)
    restored = await upgraded.get(session.id)
    assert [item.display_name for item in restored.agent_participants] == ["Lead Reviewer", "Jo"]
    assert restored.mentions_enabled is False
    assert restored.agent_participants[0].role_labels == ("Reviewer",)
    assert restored.agent_participants[1].role_labels == ()
    assert restored.messages[0].addressed_participant_ids is None
    assert restored.messages[0].mentions_applied is None
    assert restored.messages[1].needs_user_attention is None
    assert (await upgraded.get(compatible.id)).mentions_enabled is True
    await upgraded.aclose()

    with sqlite3.connect(path.with_suffix(".db.bak-42")) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (42,)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    reopened = SqliteSessionStore(path)
    assert (await reopened.get(session.id)).messages == restored.messages
    await reopened.aclose()
