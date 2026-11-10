"""Stub persistence adapters."""

from aodev_store.memory import StubMemory
from aodev_store.sessions import InMemorySessionStore

__all__ = ["InMemorySessionStore", "StubMemory"]
