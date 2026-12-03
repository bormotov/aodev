"""Host-managed configuration for agent change plans."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aodev_core.domain import Agent

from aodev_server.errors import ConfigError


@dataclass(frozen=True, slots=True)
class ChangePlanSettings:
    workspace_parent: Path | None = None
    global_proposer_ids: frozenset[str] = frozenset()

    def allows_global_creation(self, agent: Agent) -> bool:
        return (
            agent.change_plans_enabled
            and not agent.archived
            and agent.workspace_id is None
            and agent.id in self.global_proposer_ids
        )


def load_change_plan_settings(config: Mapping[str, Any]) -> ChangePlanSettings:
    section = config.get("change_plans", {})
    if not isinstance(section, Mapping):
        raise ConfigError("change_plans must be a table")
    parent = section.get("workspace_parent", "")
    if not isinstance(parent, str) or (
        parent and (not parent.isprintable() or not Path(parent).is_absolute())
    ):
        raise ConfigError("change_plans.workspace_parent must be an absolute directory path")
    ids = section.get("global_proposer_ids", [])
    if not isinstance(ids, list) or any(
        not isinstance(agent_id, str)
        or not agent_id
        or agent_id != agent_id.strip()
        or not agent_id.isprintable()
        for agent_id in ids
    ):
        raise ConfigError("change_plans.global_proposer_ids must be an array of opaque Agent IDs")
    if len(set(ids)) != len(ids):
        raise ConfigError("change_plans.global_proposer_ids must contain unique Agent IDs")
    return ChangePlanSettings(Path(parent) if parent else None, frozenset(ids))
