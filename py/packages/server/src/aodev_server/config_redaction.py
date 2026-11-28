"""Sanitize configuration option values for API output and audit logs."""

from __future__ import annotations

import math
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from aodev_server.config_validation import is_known_option

REDACTED = "[redacted]"
_ENV_REFERENCES = {"api_key_env", "token_env"}
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s]+")


def redact_url_credentials(text: str) -> str:
    """Keep the endpoint while masking userinfo, query and fragment data."""

    def redact(match: re.Match[str]) -> str:
        try:
            url = urlsplit(match[0])
            port = url.port
            if not url.hostname or port is None and url.netloc.endswith(":"):
                return REDACTED
        except ValueError:
            return REDACTED
        authority = url.netloc
        if "@" in authority:
            authority = "****@" + authority.rsplit("@", 1)[1]
        return urlunsplit(
            (url.scheme, authority, url.path, REDACTED if url.query or url.fragment else "", "")
        )

    return _URL.sub(redact, text)


def mask_option(path: tuple[str, ...], value: Any) -> Any:
    if value is None:
        return None
    if path[-1] == "api_key":
        return REDACTED
    if not is_known_option(path):
        return REDACTED
    if path[-1] in _ENV_REFERENCES:
        return value if isinstance(value, str) else REDACTED
    return _mask_value(value)


def _mask_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: REDACTED for key in value}
    if isinstance(value, list):
        return [_mask_value(child) for child in value]
    if isinstance(value, str):
        return redact_url_credentials(value)
    if isinstance(value, (bool, int)) or isinstance(value, float) and math.isfinite(value):
        return value
    return REDACTED


def audit_value(path: tuple[str, ...], value: Any) -> str:
    safe = mask_option(path, value)
    if safe is None:
        return "unset"
    return str(safe).replace("\n", r"\n").replace("\r", r"\r")[:300]
