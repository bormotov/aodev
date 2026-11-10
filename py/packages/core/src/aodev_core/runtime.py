"""Default implementations of the injected runtime dependencies."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4


class SystemClock:
    """A clock that reports timezone-aware UTC time."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class Uuid4IdGenerator:
    """Generates random 32-character hex identifiers."""

    def new_id(self) -> str:
        return uuid4().hex
