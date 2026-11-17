"""Parsing and validation of Apple Foundation Models backend parameters."""

from __future__ import annotations

from typing import Any

DEFAULT_MAX_SESSIONS = 16


class AppleFmParams:
    """Validated parameters for an Apple Foundation Models backend."""

    def __init__(
        self,
        *,
        model: str | None = None,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
    ) -> None:
        if model is not None and not isinstance(model, str):
            raise ValueError("'model' must be a string or unset")
        if not isinstance(max_sessions, int) or isinstance(max_sessions, bool):
            raise ValueError("'max_sessions' must be an integer")
        if max_sessions <= 0:
            raise ValueError("'max_sessions' must be greater than zero")
        self.model = model
        self.max_sessions = max_sessions

    @classmethod
    def from_mapping(cls, mapping: dict[str, Any]) -> AppleFmParams:
        model = mapping.get("model")
        max_sessions = mapping.get("max_sessions", DEFAULT_MAX_SESSIONS)
        return cls(model=model, max_sessions=max_sessions)


_APPLE_FM_KEYS = frozenset({"model", "max_sessions"})


def apple_fm_allowed_keys() -> frozenset[str]:
    """Return the set of recognized ``[[backends]]`` params for the ``apple-fm`` kind."""

    return _APPLE_FM_KEYS
