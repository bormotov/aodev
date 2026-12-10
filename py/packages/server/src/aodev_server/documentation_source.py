"""Locate and load the packaged built-in documentation artifact."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

from aodev_store import DocumentationSource, load_documentation

PACKAGE_DIRECTORY = "built_in_documentation"


def built_in_documentation_directory() -> Path:
    """Return the installed package's documentation artifact directory."""
    return Path(str(files("aodev_server").joinpath(PACKAGE_DIRECTORY)))


def load_built_in_documentation() -> DocumentationSource | None:
    """Load the packaged artifact, or return ``None`` when it is unavailable."""
    return load_documentation(built_in_documentation_directory())
