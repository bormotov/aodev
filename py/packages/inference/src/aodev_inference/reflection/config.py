"""Parsing and validation of Reflection backend parameters."""

from __future__ import annotations

import math
from typing import Any

DEFAULT_CONNECT_TIMEOUT = 5.0
DEFAULT_READ_TIMEOUT = 300.0

_REFLECTION_KEYS = frozenset({"model", "connect_timeout", "read_timeout", "api_key_env"})


class ReflectionParams:
    """Validated parameters for a Reflection backend."""

    def __init__(
        self,
        *,
        model: str | None = None,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = DEFAULT_READ_TIMEOUT,
    ) -> None:
        self.model = model
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout

    @classmethod
    def from_mapping(cls, mapping: dict[str, Any]) -> ReflectionParams:
        model = mapping.get("model")
        if model is not None and (not isinstance(model, str) or not model):
            raise ValueError("'model' must be a non-empty string or unset")

        connect_timeout = _positive_finite(
            mapping.get("connect_timeout", DEFAULT_CONNECT_TIMEOUT), "connect_timeout"
        )
        read_timeout = _positive_finite(
            mapping.get("read_timeout", DEFAULT_READ_TIMEOUT), "read_timeout"
        )
        return cls(
            model=model,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
        )


def reflection_allowed_keys() -> frozenset[str]:
    """Return the set of recognized ``[[backends]]`` params for the ``reflection`` kind."""

    return _REFLECTION_KEYS


def _positive_finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"'{name}' must be a number")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"'{name}' must be a positive finite number")
    return float(value)
