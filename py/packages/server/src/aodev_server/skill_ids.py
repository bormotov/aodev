"""Stable identifiers for discovered Skill resources."""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid5


def stable_skill_id(*identity: str | None) -> str:
    """Return a UUID-shaped ID for a stable Skill source or catalog identity."""
    value = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    return uuid5(NAMESPACE_URL, f"https://aodev.dev/skill-id/{value}").hex
