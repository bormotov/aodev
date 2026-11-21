"""Parsing and validation of Ollama backend parameters."""

from __future__ import annotations

from typing import Any

DEFAULT_READ_TIMEOUT = 300.0
DEFAULT_CONNECT_TIMEOUT = 5.0


class OllamaParams:
    """Validated parameters for an Ollama backend."""

    def __init__(
        self,
        base_url: str,
        model: str | None = None,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = DEFAULT_READ_TIMEOUT,
        keep_alive: str | None = None,
        options: dict[str, Any] | None = None,
        think: bool | str | None = None,
    ) -> None:
        self.base_url = base_url
        self.model = model
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.keep_alive = keep_alive
        self.options = dict(options or {})
        self.think = think

    @classmethod
    def from_mapping(cls, mapping: dict[str, Any]) -> OllamaParams:
        base_url = mapping.get("base_url")
        if not isinstance(base_url, str) or not base_url:
            raise ValueError("'base_url' must be a non-empty string")
        model = mapping.get("model")
        if model is not None and (not isinstance(model, str) or not model):
            raise ValueError("'model' must be a non-empty string or unset")

        connect_timeout = _timeout(
            mapping.get("connect_timeout", DEFAULT_CONNECT_TIMEOUT), "connect_timeout"
        )
        read_timeout = _timeout(mapping.get("read_timeout", DEFAULT_READ_TIMEOUT), "read_timeout")
        keep_alive = mapping.get("keep_alive")
        if keep_alive is not None and not isinstance(keep_alive, str):
            raise ValueError("'keep_alive' must be a string or unset")
        options = mapping.get("options", {})
        if not isinstance(options, dict):
            raise ValueError("'options' must be a table")

        think = mapping.get("think")
        if think is not None and not isinstance(think, (bool, str)):
            raise ValueError("'think' must be a boolean or string")

        return cls(
            base_url=base_url,
            model=model,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            keep_alive=keep_alive,
            options=options,
            think=think,
        )


def _timeout(value: Any, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"'{name}' must be a number")
    if value <= 0:
        raise ValueError(f"'{name}' must be greater than zero")
    return float(value)
