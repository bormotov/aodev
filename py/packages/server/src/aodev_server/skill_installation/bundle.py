"""Build an immutable, text-only review bundle from a pinned Skill revision."""

from __future__ import annotations

import re
import unicodedata
from collections import deque
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import unquote, urlsplit

import yaml
from markdown_it import MarkdownIt
from yaml.events import AliasEvent, CollectionEndEvent, CollectionStartEvent

from aodev_server.skill_installation.github import (
    MARKDOWN_SUFFIXES,
    GitHubRevision,
    GitHubSkillSource,
    InvalidSkillSource,
)
from aodev_server.skill_markdown import split_skill_markdown

MAX_FILES = 64
MAX_BUNDLE_BYTES = 2 * 1024 * 1024
_MAX_FRONTMATTER_BYTES = 16 * 1024
_MAX_REFERENCES = 512
_MAX_REFERENCE_BYTES = 2048
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PATH_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_BAD_ESCAPE = re.compile(r"%(?![a-fA-F0-9]{2})")
_INLINE_PATH = re.compile(r"[^\s`<>|*]+(?:/[^\s`<>|*]+|\.[a-zA-Z0-9]+)")
_TEXT_SUFFIXES = {*MARKDOWN_SUFFIXES, ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv"}
_SCRIPT_SUFFIXES = {
    ".bash",
    ".bat",
    ".cmd",
    ".fish",
    ".js",
    ".jsx",
    ".lua",
    ".mjs",
    ".php",
    ".pl",
    ".ps1",
    ".psm1",
    ".py",
    ".rb",
    ".sh",
    ".ts",
    ".tsx",
    ".vbs",
    ".zsh",
}
_BINARY_SUFFIXES = {
    ".bin",
    ".dll",
    ".exe",
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".so",
    ".tar",
    ".wasm",
    ".webp",
    ".zip",
}

SkipReason = Literal[
    "script",
    "executable",
    "binary",
    "symlink",
    "submodule",
    "missing",
    "unsafe_path",
    "unsupported_type",
    "external",
]
_MODE_WARNINGS: dict[str, SkipReason] = {
    "040000": "unsupported_type",
    "100755": "executable",
    "120000": "symlink",
    "160000": "submodule",
}


@dataclass(frozen=True, slots=True)
class BundleFile:
    path: str
    content: bytes


@dataclass(frozen=True, slots=True)
class SkipWarning:
    reference: str
    reason: SkipReason


@dataclass(frozen=True, slots=True)
class SkillBundle:
    source_url: str
    commit: str
    name: str
    description: str
    body: str
    files: tuple[BundleFile, ...]
    warnings: tuple[SkipWarning, ...]


def _text(content: bytes) -> tuple[str, None] | tuple[None, SkipReason]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return None, "binary"
    if _CONTROL.search(text):
        return None, "binary"
    if text.lstrip("\ufeff \t\r\n").startswith("#!"):
        return None, "script"
    return text, None


def _metadata(text: str) -> tuple[str, str, str]:
    try:
        raw, body = split_skill_markdown(text)
        if raw is None or len(raw.encode()) > _MAX_FRONTMATTER_BYTES:
            raise ValueError
        depth = 0
        for event in yaml.parse(raw, Loader=yaml.SafeLoader):
            if isinstance(event, AliasEvent):
                raise ValueError
            if isinstance(event, CollectionStartEvent):
                depth += 1
                if depth > 32:
                    raise ValueError
            if isinstance(event, CollectionEndEvent):
                depth -= 1
        fields = yaml.safe_load(raw)
        if not isinstance(fields, dict):
            raise ValueError
        name, description = fields.get("name"), fields.get("description")
        if not all(isinstance(value, str) and value.strip() for value in (name, description)):
            raise ValueError
        return name.strip(), description, body
    except (ValueError, yaml.YAMLError, RecursionError) as exc:
        raise InvalidSkillSource(
            "The Skill requires valid YAML with a name and description."
        ) from exc


def _reference_targets(markdown: MarkdownIt, text: str) -> list[str]:
    environment: dict = {}
    found = []
    for block in markdown.parse(text, environment):
        for token in block.children or ():
            if token.type in ("link_open", "image"):
                href = token.attrGet("href" if token.type == "link_open" else "src")
                if isinstance(href, str) and href:
                    found.append(href)
            elif token.type == "code_inline" and _INLINE_PATH.fullmatch(token.content):
                found.append(token.content)
    found.extend(
        item["href"] for item in environment.get("references", {}).values() if item["href"]
    )
    return list(dict.fromkeys(found))


def _path(
    parent: tuple[str, ...], reference: str
) -> tuple[tuple[str, ...] | None, SkipReason | None]:
    if len(reference.encode()) > _MAX_REFERENCE_BYTES:
        raise InvalidSkillSource("A Skill reference exceeds the lookup limit.")
    try:
        if _PATH_CONTROL.search(reference) or _BAD_ESCAPE.search(reference):
            return None, "unsafe_path"
        url = urlsplit(reference)
        if url.scheme or url.netloc or reference.startswith("//"):
            return None, "external"
        if not url.path:
            return None, None
        if re.search(r"%2f|%5c", url.path, re.IGNORECASE):
            return None, "unsafe_path"
        path = unquote(url.path, errors="strict")
    except ValueError:
        return None, "unsafe_path"
    if path.startswith("/") or "\\" in path or _PATH_CONTROL.search(path):
        return None, "unsafe_path"

    parts = list(parent)
    for part in path.split("/"):
        if part == ".":
            continue
        if part == "..":
            if not parts:
                return None, "unsafe_path"
            parts.pop()
            continue
        normalized = unicodedata.normalize("NFC", part)
        if not normalized or normalized.startswith(".") or normalized.rstrip(" .") != normalized:
            return None, "unsafe_path"
        parts.append(part)
    return (tuple(parts), None) if parts else (None, "unsupported_type")


def _alias(path: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(unicodedata.normalize("NFC", part.casefold()) for part in path)


def _conflicts(
    path: tuple[str, ...],
    aliases: dict[tuple[str, ...], tuple[str, ...]],
    files: set[tuple[str, ...]],
) -> bool:
    for end in range(1, len(path) + 1):
        prefix = path[:end]
        key = _alias(prefix)
        prior = aliases.get(key)
        if (prior is not None and prior != prefix) or key in files:
            return True
    return _alias(path) in aliases


async def _collect(revision: GitHubRevision) -> SkillBundle:
    entry = await revision.find(revision.skill_path)
    if entry is None:
        raise InvalidSkillSource("The Skill Markdown file is missing.")
    raw = await revision.read(entry)
    text, reason = _text(raw)
    if text is None:
        raise InvalidSkillSource(f"The Skill entry is not eligible text ({reason}).")
    name, description, body = _metadata(text)

    root = revision.skill_path[:-1]
    entry_file = ("SKILL.md",)
    files = [BundleFile(entry_file[0], raw)]
    written = {_alias(entry_file)}
    aliases = {_alias(entry_file): entry_file}
    seen = {(revision.skill_path[-1],)}
    warnings: dict[SkipWarning, None] = {}
    remaining = MAX_BUNDLE_BYTES - len(raw)
    references = 0
    pending = deque([((), body)])
    markdown = MarkdownIt("commonmark")
    # Capture unsafe links for the warning list. The parsed tokens are never rendered.
    markdown.validateLink = lambda _url: True

    while pending:
        parent, document = pending.popleft()
        for reference in _reference_targets(markdown, document):
            references += 1
            if references > _MAX_REFERENCES:
                raise InvalidSkillSource("The Skill reference count exceeds the lookup limit.")
            path, reason = _path(parent, reference)
            if reason:
                warnings[SkipWarning(reference, reason)] = None
            if path is None or path in seen:
                continue
            seen.add(path)
            entry = await revision.find((*root, *path))
            suffix = PurePosixPath(path[-1]).suffix.lower()
            if _conflicts(path, aliases, written):
                reason = "unsafe_path"
            elif entry is None:
                reason = "missing"
            elif entry.mode != "100644":
                reason = _MODE_WARNINGS[entry.mode]
            elif suffix in _SCRIPT_SUFFIXES:
                reason = "script"
            elif suffix in _BINARY_SUFFIXES:
                reason = "binary"
            elif suffix not in _TEXT_SUFFIXES:
                reason = "unsupported_type"
            else:
                if entry.size is not None and entry.size > remaining:
                    raise InvalidSkillSource("The Skill text exceeds the bundle size limit.")
                raw = await revision.read(entry)
                text, reason = _text(raw)
                if text is not None:
                    remaining -= len(raw)
                    if remaining < 0 or len(files) >= MAX_FILES:
                        raise InvalidSkillSource(
                            "The Skill text exceeds the bundle size or file limit."
                        )
                    files.append(BundleFile("/".join(path), raw))
                    for end in range(1, len(path) + 1):
                        prefix = path[:end]
                        aliases[_alias(prefix)] = prefix
                    written.add(_alias(path))
                    if suffix in MARKDOWN_SUFFIXES:
                        pending.append((path[:-1], text))
            if reason:
                warnings[SkipWarning(reference, reason)] = None

    return SkillBundle(
        revision.source_url, revision.commit, name, description, body, tuple(files), tuple(warnings)
    )


async def load_skill_bundle(source: GitHubSkillSource, url: str) -> SkillBundle:
    """Load and review all eligible text for one GitHub Skill."""
    async with source.open(url) as revision:
        return await _collect(revision)
