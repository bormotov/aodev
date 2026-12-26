"""Private durable representation for MCP connection configuration."""

from dataclasses import dataclass, field
from typing import Any

DEFAULT_CALL_TIMEOUT_SECONDS = 330


class McpRecordNotFound(LookupError):
    pass


class McpRecordInUse(RuntimeError):
    pass


class McpRevisionConflict(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class McpRecord:
    id: str
    name: str
    transport: dict[str, Any]
    idle_timeout_seconds: int = 900
    skill_id: str | None = None
    credentials: bytes | None = field(default=None, repr=False)
    revision: int = 1
    status: str = "untested"
    diagnostic: str | None = None
    discovered_at: str | None = None
    snapshot_revision: int | None = None
    snapshot: tuple[dict[str, Any], ...] = ()
    call_timeout_seconds: int = DEFAULT_CALL_TIMEOUT_SECONDS
