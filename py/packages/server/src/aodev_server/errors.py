"""Errors raised by the composition root."""

from __future__ import annotations


class ConfigError(Exception):
    """Raised when backend configuration cannot be resolved or validated."""
