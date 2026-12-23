"""Guard test: legacy dev-tooling names must not reappear in tracked files.

"tool" means an agent tool; development tooling is "devtools". This test keeps the old names
(`aodev-tools`, `aodev_tools`) and the repository-root `tools/` directory reference from
reappearing after the rename.

Agent-tool paths such as `aodev_core/tools.py` / `aodev_core/tools/` are deliberately *not* flagged.
"""

from __future__ import annotations

import pathlib
import re
import subprocess

# Tokens that must never appear in development-tooling contexts outside the allowlist.
LEGACY_TOKENS = ("aodev-tools", "aodev_tools")

# Anchored so it never matches agent-tool paths such as `aodev_core/tools.py`,
# `aodev_core/tools/` or package names containing `tools`, nor `devtools/`.
# MCP JSON-RPC method names (`tools/list`, `tools/call`) are protocol identifiers,
# not references to a repository-root `tools/` directory.
ROOT_TOOLS_DIR_PATTERN = re.compile(r"(^|[^A-Za-z0-9_./-])tools/(?!list\b|call\b)")

# Explicit allowlist: historical records, this change's own text, the capability spec that
# defines the forbidden tokens, and the guard module itself.
ALLOWLIST = (
    "openspec/changes/archive/",
    "openspec/changes/rename-tools-to-devtools/",
    "openspec/specs/repo-layout/",
    "devtools/tests/test_no_legacy_tooling_names.py",
)


def _tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    return [line.decode("utf-8") for line in result.stdout.split(b"\x00") if line]


def _is_allowlisted(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in ALLOWLIST)


def find_legacy_references(paths: list[str]) -> dict[str, list[str]]:
    """Return {path: [matches]} of legacy dev-tooling references outside the allowlist."""
    hits: dict[str, list[str]] = {}
    for path in paths:
        if _is_allowlisted(path):
            continue
        try:
            data = pathlib.Path(path).read_bytes()
        except OSError:
            # Binary or unreadable files cannot contain these ASCII tokens.
            continue
        text = data.decode("utf-8", errors="replace")
        matches: list[str] = []
        for token in LEGACY_TOKENS:
            if token in text:
                matches.append(token)
        if ROOT_TOOLS_DIR_PATTERN.search(text):
            matches.append("root tools/")
        if matches:
            hits[path] = matches
    return hits


def test_no_legacy_dev_tooling_names() -> None:
    """Fail if any tracked file outside the allowlist still uses legacy dev-tooling names."""
    paths = _tracked_files()
    hits = find_legacy_references(paths)
    assert not hits, "Legacy dev-tooling names found outside the allowlist:\n" + "\n".join(
        f"  {path}: {', '.join(matches)}" for path, matches in sorted(hits.items())
    )


def test_agent_tool_paths_are_not_flagged() -> None:
    """Agent-tool paths must pass the matcher so real agent-tool code is not blocked."""
    positive_texts = [
        "from aodev_core.tools import ToolSpec\n",
        "aodev_core/tools/foo.py",
        "devtools/pyproject.toml",
        "rs/xtask/src/main.rs",
        'assert method == "tools/list"',
        '"method": "tools/call"',
    ]
    negative_texts = [
        "run aodev-tools api lint\n",
        "import aodev_tools\n",
        'members = ["tools/"]',
    ]
    for text in positive_texts:
        for token in LEGACY_TOKENS:
            assert token not in text
        assert not ROOT_TOOLS_DIR_PATTERN.search(text), text
    for text in negative_texts:
        assert any(token in text for token in LEGACY_TOKENS) or ROOT_TOOLS_DIR_PATTERN.search(
            text
        ), f"expected a match for: {text!r}"
