"""OpenSpec project support: opt-in, probe seam and change events.

OpenSpec itself is files plus a globally installed CLI. This module owns only
the small, store-agnostic values core needs: the durable change event delivered
through the session feed and the seam through which the server checks the
installed CLI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

# The release line this implementation knows how to read. A later change can
# change the release line without changing the wire shape.
SUPPORTED_OPENSPEC_MAJOR = 2
SUPPORTED_OPENSPEC_MINOR = 5
SUPPORTED_OPENSPEC_VERSIONS = (
    f">={SUPPORTED_OPENSPEC_MAJOR}.{SUPPORTED_OPENSPEC_MINOR}.0 "
    f"<{SUPPORTED_OPENSPEC_MAJOR}.{SUPPORTED_OPENSPEC_MINOR + 1}.0"
)
_STABLE_VERSION = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


_REFERENCE_NAME = re.compile(r"[^/\\\x00-\x1f\x7f]{1,128}")


def is_openspec_reference_name(name: str) -> bool:
    return (
        isinstance(name, str)
        and name not in {".", ".."}
        and _REFERENCE_NAME.fullmatch(name) is not None
    )


def is_supported_openspec_version(value: str) -> bool:
    """Return whether ``value`` is a stable release in the supported line."""
    if not isinstance(value, str):
        return False
    match = _STABLE_VERSION.fullmatch(value.strip())
    if match is None:
        return False
    return (int(match.group(1)), int(match.group(2))) == (
        SUPPORTED_OPENSPEC_MAJOR,
        SUPPORTED_OPENSPEC_MINOR,
    )


@dataclass(frozen=True, slots=True)
class OpenSpecSessionEvent:
    """A project's OpenSpec data changed; refresh the receiving session panel.

    The event carries no OpenSpec data. ``session_id`` is the session whose
    stream delivered it, and ``project_id`` identifies the changed project.
    """

    sequence: int
    session_id: str
    project_id: str
    type: Literal["openspec.updated"] = field(default="openspec.updated", init=False)

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("event sequence must be positive")
        if not self.session_id:
            raise ValueError("event session is required")
        if not self.project_id:
            raise ValueError("event project is required")


@dataclass(frozen=True, slots=True)
class OpenSpecProbeResult:
    """The outcome of checking the installed OpenSpec CLI in a project.

    ``available`` reports whether the CLI could be launched and read at all;
    ``supported`` additionally requires a version inside ``supported_range``.
    ``version`` is the reported version, if one was readable. ``detail`` is a
    bounded, single-line explanation suitable for logs and safe responses.
    """

    available: bool
    supported: bool
    version: str | None = None
    install_scope: str | None = None
    supported_range: str = SUPPORTED_OPENSPEC_VERSIONS
    detail: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.available, bool) or not isinstance(self.supported, bool):
            raise ValueError("probe outcomes must be boolean")
        if self.supported and not self.available:
            raise ValueError("a supported probe must be available")
        if self.version is not None and not isinstance(self.version, str):
            raise ValueError("probe version must be text")
        if self.install_scope is not None and not isinstance(self.install_scope, str):
            raise ValueError("probe install scope must be text")
        if not isinstance(self.supported_range, str) or not self.supported_range.strip():
            raise ValueError("supported range must be nonblank text")
        if not isinstance(self.detail, str):
            raise ValueError("probe detail must be text")


@runtime_checkable
class OpenSpecProbe(Protocol):
    """Checks the OpenSpec CLI for a project directory."""

    async def check(self, project_directory: str, *, refresh: bool = False) -> OpenSpecProbeResult:
        """Return the CLI compatibility outcome for ``project_directory``.

        ``refresh`` bypasses a cached result and checks the CLI again.
        """
        ...
