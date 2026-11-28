"""Reflection's hosted Chat Completions settings."""

from aodev_inference.chat_completions_config import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    HOSTED_CHAT_KEYS,
)
from aodev_inference.chat_completions_config import HostedChatParams as ReflectionParams

__all__ = [
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_READ_TIMEOUT",
    "ReflectionParams",
    "reflection_allowed_keys",
]


def reflection_allowed_keys() -> frozenset[str]:
    """Return the recognized Reflection params parsed by the adapter."""
    return HOSTED_CHAT_KEYS - {"api_key"}
