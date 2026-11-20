"""Author identity helpers shared by the loop, the stores and the CLI.

An author identity is opaque to clients: ``kind`` names the producer category
and ``id`` identifies the producer within that category. The helpers here build
the identities this implementation uses, so the same producer is described by
the same identity everywhere: in a live turn, in a stored message and in a
message backfilled from legacy history.
"""

from __future__ import annotations

import hashlib
import re

from aodev_core.domain import Author

HUMAN_KIND = "human"
AGENT_KIND = "agent"
TOOL_KIND = "tool"
UNKNOWN_KIND = "unknown"
RUNTIME_KIND = "runtime"
MEMORY_KIND = "memory"

#: The single implicit human identity of a local deployment. It is stable
#: across token rotation and independent of any credential.
LOCAL_HUMAN_ID = "local-human"

#: The source of the tools this implementation registers itself.
BUILTIN_SOURCE_TYPE = "builtin"
BUILTIN_SOURCE_INSTANCE = ""

#: Source of tool results the native executor synthesizes itself. Diagnostics it
#: generates are not a tool's output, so they carry their own reserved identity.
NATIVE_EXECUTOR_SOURCE_TYPE = "native-executor"
NATIVE_EXECUTOR_SOURCE_INSTANCE = ""
NATIVE_EXECUTOR_PRODUCER_KEY = "diagnostic"

#: Legacy source categories whose original producer may be unrecoverable.
LEGACY_CATEGORIES = ("user", "assistant", "tool")

_ALLOWED = re.compile(r"[^A-Za-z0-9_-]")
_DIGEST_LENGTH = 16
_LABEL_LENGTH = 96


def local_human_author() -> Author:
    """The implicit human of a local deployment."""
    return Author(kind=HUMAN_KIND, id=LOCAL_HUMAN_ID)


def agent_author(agent_id: str) -> Author:
    """The identity of a configured agent."""
    return Author(kind=AGENT_KIND, id=agent_id)


def memory_author(memory_id: str) -> Author:
    """The identity of a configured memory implementation."""
    return Author(kind=MEMORY_KIND, id=memory_id)


def runtime_author(component: str) -> Author:
    """Stable identity for a runtime or storage component."""
    return Author(kind=RUNTIME_KIND, id=component)


def unknown_author(category: str) -> Author:
    """A reserved identity for history whose original producer is unknown.

    Each legacy source category gets a distinct id, so unresolvable rows stay
    distinguishable from known producers and from each other.
    """
    return Author(kind=UNKNOWN_KIND, id=f"legacy_{_ALLOWED.sub('_', category)}")


def tool_author_id(source_type: str, source_instance: str, producer_key: str) -> str:
    """Canonical, bounded and opaque tool identity inside the API alphabet.

    The id encodes the source type, the source instance and the producer key,
    so tools that share a name but differ in source or producer get distinct
    identities. The digest keeps the result unique when the readable label
    collides after sanitising.
    """
    raw = f"{source_type}\x1f{source_instance}\x1f{producer_key}".encode()
    digest = hashlib.sha256(raw).hexdigest()[:_DIGEST_LENGTH]
    parts = [part for part in (source_type, source_instance, producer_key) if part]
    label = "_".join(_ALLOWED.sub("_", part) for part in parts)[:_LABEL_LENGTH]
    return f"{label}_{digest}"


def builtin_tool_author(name: str) -> Author:
    """The identity of a tool registered from the built-in source.

    Built-in registrations and the migration that backfills legacy history
    share this constructor, so a tool keeps one identity across the upgrade.
    """
    return Author(
        kind=TOOL_KIND,
        id=tool_author_id(BUILTIN_SOURCE_TYPE, BUILTIN_SOURCE_INSTANCE, name),
    )


def native_executor_author() -> Author:
    """The reserved identity of error text the native executor synthesizes.

    Successful output and error content a tool actually returned keep that
    tool's identity; only diagnostics the runtime produced itself resolve here.
    """
    return Author(
        kind=TOOL_KIND,
        id=tool_author_id(
            NATIVE_EXECUTOR_SOURCE_TYPE,
            NATIVE_EXECUTOR_SOURCE_INSTANCE,
            NATIVE_EXECUTOR_PRODUCER_KEY,
        ),
    )


def client_executor_author() -> Author:
    """The reserved identity of diagnostics recorded by the client tool loop."""
    return Author(kind=TOOL_KIND, id=tool_author_id("client-executor", "", "diagnostic"))
