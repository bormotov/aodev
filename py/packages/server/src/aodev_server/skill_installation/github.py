"""Bounded reads of public GitHub Skills pinned to a Git commit."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

import httpx
from aodev_core.error_reporting import report_server_error

_API_ORIGIN = "https://api.github.com"
_REPOSITORY_PART = re.compile(r"[A-Za-z0-9_.-]+")
_SHA = re.compile(r"[0-9a-f]{40}")
_INVALID_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024
_MAX_DOWNLOAD_BYTES = 16 * 1024 * 1024
MAX_FILE_BYTES = 256 * 1024
MARKDOWN_SUFFIXES = (".md", ".markdown")


class SkillSourceError(Exception):
    """A source failure with a message safe to return to the client."""


class UnsupportedSkillLink(SkillSourceError):
    """The input is not a supported public GitHub link."""


class InvalidSkillSource(SkillSourceError):
    """The repository cannot supply a complete installable Skill."""


class SkillSourceUnavailable(SkillSourceError):
    """GitHub could not supply a valid response."""


class SkillSourceTimeout(SkillSourceError):
    """The upstream request or overall deadline expired."""


@dataclass(frozen=True, slots=True)
class _Link:
    source_url: str
    owner: str
    repo: str
    kind: str = "repository"
    parts: tuple[str, ...] = ()

    @property
    def api_path(self) -> str:
        return f"/repos/{self.owner}/{self.repo}"


def _valid_part(part: str) -> bool:
    return bool(part and part not in (".", "..") and not re.search(r"[\\/\x00-\x1f\x7f]", part))


def _parse_link(url: str) -> _Link:
    message = "Enter a public HTTPS GitHub repository, folder, or Markdown file link."
    if not url or len(url) > 2048 or any(c.isspace() or ord(c) < 32 for c in url):
        raise UnsupportedSkillLink(message)
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != "github.com"
            or "?" in url
            or "#" in url
            or _INVALID_ESCAPE.search(parsed.path)
        ):
            raise UnsupportedSkillLink(message)
        raw = parsed.path.removeprefix("/").removesuffix("/").split("/")
        parts = [unquote(part, errors="strict") for part in raw]
    except ValueError as exc:
        raise UnsupportedSkillLink(message) from exc

    if len(parts) > 3 and "/" in parts[3]:
        parts[3:4] = parts[3].split("/")
    if not 2 <= len(parts) <= 32 or not all(map(_valid_part, parts)):
        raise UnsupportedSkillLink(message)
    owner, repo = parts[:2]
    if len(parts) == 2:
        repo = repo.removesuffix(".git")
    if not all(_REPOSITORY_PART.fullmatch(part) and _valid_part(part) for part in (owner, repo)):
        raise UnsupportedSkillLink(message)
    if len(parts) == 2:
        return _Link(url, owner, repo)
    kind, *source_parts = parts[2:]
    if kind not in ("tree", "blob") or not source_parts:
        raise UnsupportedSkillLink(message)
    if kind == "blob" and (
        len(source_parts) < 2 or not source_parts[-1].lower().endswith(MARKDOWN_SUFFIXES)
    ):
        raise UnsupportedSkillLink(message)
    return _Link(url, owner, repo, kind, tuple(source_parts))


def _sha(value: object) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise SkillSourceUnavailable("GitHub returned an invalid object identifier.")
    return value


class _Requests:
    def __init__(self, client: httpx.AsyncClient, link: _Link, budget: int) -> None:
        self.client = client
        self.link = link
        self.remaining = budget
        self.downloaded = 0

    async def get(self, suffix: str = "", *, missing_statuses: tuple[int, ...] = ()) -> dict | None:
        try:
            return await self._get(suffix, missing_statuses=missing_statuses)
        except SkillSourceError as exc:
            report_server_error("skills", "github_fetch", error=exc, diagnostic=str(exc))
            raise

    async def _get(
        self, suffix: str = "", *, missing_statuses: tuple[int, ...] = ()
    ) -> dict | None:
        if self.remaining <= 0:
            raise InvalidSkillSource("GitHub lookup limit reached. Use a more specific Skill link.")
        self.remaining -= 1
        try:
            async with self.client.stream("GET", _API_ORIGIN + self.link.api_path + suffix) as r:
                if r.status_code in missing_statuses:
                    return None
                if r.status_code == 429 or (
                    r.status_code == 403
                    and (
                        "retry-after" in r.headers or r.headers.get("x-ratelimit-remaining") == "0"
                    )
                ):
                    raise SkillSourceUnavailable("GitHub rate limit reached. Try again later.")
                if r.status_code != 200:
                    raise SkillSourceUnavailable("GitHub could not serve the requested repository.")
                if r.headers.get("content-encoding", "identity").lower() != "identity":
                    raise SkillSourceUnavailable("GitHub returned an unexpected content encoding.")
                content = bytearray()
                async for chunk in r.aiter_bytes(chunk_size=64 * 1024):
                    self.downloaded += len(chunk)
                    if (
                        len(content) + len(chunk) > _MAX_RESPONSE_BYTES
                        or self.downloaded > _MAX_DOWNLOAD_BYTES
                    ):
                        raise InvalidSkillSource(
                            "GitHub response exceeds the lookup limit. Use a more specific link."
                        )
                    content.extend(chunk)
        except httpx.TimeoutException as exc:
            raise SkillSourceTimeout("GitHub request timed out.") from exc
        except httpx.HTTPError as exc:
            raise SkillSourceUnavailable("GitHub could not be reached.") from exc
        try:
            result = json.loads(content)
        except (ValueError, RecursionError) as exc:
            raise SkillSourceUnavailable("GitHub returned an invalid response.") from exc
        if not isinstance(result, dict):
            raise SkillSourceUnavailable("GitHub returned an invalid response.")
        return result


@dataclass(frozen=True, slots=True)
class GitEntry:
    mode: str
    sha: str
    size: int | None

    @classmethod
    def from_response(cls, item: dict) -> GitEntry:
        mode = item.get("mode")
        if mode not in ("040000", "100644", "100755", "120000", "160000"):
            raise SkillSourceUnavailable("GitHub returned an invalid tree entry.")
        size = item.get("size")
        if size is not None and (type(size) is not int or size < 0):
            raise SkillSourceUnavailable("GitHub returned an invalid file size.")
        return cls(mode, _sha(item.get("sha")), size)


class _TreeReader:
    def __init__(self, requests: _Requests) -> None:
        self.requests = requests
        self.cache: dict[str, dict[str, GitEntry]] = {}

    async def _rows(self, tree: str, *, recursive: bool = False) -> list[dict]:
        suffix = "?recursive=1" if recursive else ""
        response = await self.requests.get(f"/git/trees/{tree}{suffix}")
        assert response is not None
        if response.get("truncated") is True:
            raise InvalidSkillSource("GitHub tree is incomplete. Use a more specific Skill link.")
        rows = response.get("tree")
        if (
            response.get("sha") != tree
            or response.get("truncated") is not False
            or not isinstance(rows, list)
            or not all(isinstance(row, dict) for row in rows)
        ):
            raise SkillSourceUnavailable("GitHub returned an invalid tree.")
        return rows

    async def find(self, tree: str, parts: tuple[str, ...]) -> GitEntry | None:
        entry = GitEntry("040000", tree, None)
        for part in parts:
            if entry.mode != "040000":
                return None
            sha = entry.sha
            if sha not in self.cache:
                children = {}
                for row in await self._rows(sha):
                    key = row.get("path")
                    if not isinstance(key, str) or key in children:
                        raise SkillSourceUnavailable("GitHub returned an invalid tree path.")
                    children[key] = GitEntry.from_response(row)
                self.cache[sha] = children
            match = self.cache[sha].get(part)
            if match is None:
                return None
            entry = match
        return entry

    async def sole_nested_skill(self, tree: str) -> tuple[str, ...]:
        paths = []
        for row in await self._rows(tree, recursive=True):
            path = row.get("path")
            if not isinstance(path, str):
                raise SkillSourceUnavailable("GitHub returned an invalid tree path.")
            parts = tuple(path.split("/"))
            if (
                len(parts) > 1
                and parts[-1] == "SKILL.md"
                and all(_valid_part(part) for part in parts)
                and row.get("mode") == "100644"
            ):
                paths.append(parts)
        if len(paths) != 1:
            raise InvalidSkillSource(
                "The repository does not identify exactly one Skill. Link to its folder or file."
            )
        return paths[0]


@dataclass(frozen=True, slots=True)
class GitHubRevision:
    source_url: str
    commit: str
    tree: str
    skill_path: tuple[str, ...]
    _reader: _TreeReader

    async def find(self, path: tuple[str, ...]) -> GitEntry | None:
        if not all(map(_valid_part, path)):
            raise ValueError("Invalid repository path")
        return await self._reader.find(self.tree, path)

    async def read(self, entry: GitEntry) -> bytes:
        if entry.mode != "100644":
            raise InvalidSkillSource("Only non-executable regular files can be read.")
        if entry.size is not None and entry.size > MAX_FILE_BYTES:
            raise InvalidSkillSource("A Skill file exceeds the per-file limit.")
        response = await self._reader.requests.get(f"/git/blobs/{_sha(entry.sha)}")
        assert response is not None
        size = response.get("size")
        if type(size) is int and size > MAX_FILE_BYTES:
            raise InvalidSkillSource("A Skill file exceeds the per-file limit.")
        try:
            if (
                response.get("sha") != entry.sha
                or response.get("encoding") != "base64"
                or type(size) is not int
                or (entry.size is not None and entry.size != size)
            ):
                raise ValueError
            data = base64.b64decode(response["content"].replace("\n", ""), validate=True)
            if len(data) != size:
                raise ValueError
        except (KeyError, AttributeError, ValueError, binascii.Error) as exc:
            raise SkillSourceUnavailable("GitHub returned an invalid file.") from exc
        return data


async def _resolve_commit(requests: _Requests, ref: str) -> tuple[str, str] | None:
    result = await requests.get(f"/commits/{quote(ref, safe='')}", missing_statuses=(404, 409, 422))
    if result is None:
        return None
    metadata = result.get("commit")
    tree = metadata.get("tree") if isinstance(metadata, dict) else None
    if not isinstance(tree, dict):
        raise SkillSourceUnavailable("GitHub returned an invalid commit.")
    return _sha(result.get("sha")), _sha(tree.get("sha"))


async def _select(requests: _Requests, reader: _TreeReader) -> GitHubRevision:
    link = requests.link
    repo = await requests.get(missing_statuses=(404,))
    if repo is None or repo.get("private") is not False:
        raise InvalidSkillSource("The source repository is unavailable or is not public.")
    if link.kind == "repository":
        ref = repo.get("default_branch")
        if not isinstance(ref, str) or not all(map(_valid_part, ref.split("/"))):
            raise SkillSourceUnavailable("GitHub returned an invalid default branch.")
        revision = await _resolve_commit(requests, ref)
        if revision is None:
            raise InvalidSkillSource("The default branch does not have a readable commit.")
        commit, tree = revision
        path = ("SKILL.md",)
        if await reader.find(tree, path) is None:
            path = await reader.sole_nested_skill(tree)
        entry = await reader.find(tree, path)
        if entry is not None and entry.mode == "100644":
            return GitHubRevision(link.source_url, commit, tree, path, reader)
    else:
        matches = set()
        bound = len(link.parts) if link.kind == "tree" else len(link.parts) - 1
        for length in range(1, bound + 1):
            revision = await _resolve_commit(requests, "/".join(link.parts[:length]))
            if revision is None:
                continue
            commit, tree = revision
            tail = link.parts[length:]
            path = (*tail, "SKILL.md") if link.kind == "tree" else tail
            entry = await reader.find(tree, path)
            if entry is not None and entry.mode == "100644":
                matches.add((commit, tree, path))
                if len(matches) > 1:
                    raise InvalidSkillSource(
                        "The link resolves to multiple Skills. Use a commit permalink."
                    )
            if length == 1 and _SHA.fullmatch(link.parts[0]) and commit == link.parts[0]:
                break
        if matches:
            commit, tree, path = matches.pop()
            return GitHubRevision(link.source_url, commit, tree, path, reader)
    raise InvalidSkillSource("No regular Skill Markdown file was found at this link.")


class GitHubSkillSource:
    """Open a pinned revision with one deadline and request budget for its reads."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        deadline: float = 15,
        request_limit: int = 128,
    ) -> None:
        self._transport = transport
        self._deadline = deadline
        self._request_limit = request_limit

    @asynccontextmanager
    async def open(self, url: str) -> AsyncIterator[GitHubRevision]:
        link = _parse_link(url)
        async with httpx.AsyncClient(
            transport=self._transport,
            follow_redirects=False,
            trust_env=False,
            timeout=5,
            headers={
                "Accept": "application/vnd.github+json",
                "Accept-Encoding": "identity",
                "X-GitHub-Api-Version": "2026-03-10",
            },
        ) as client:
            requests = _Requests(client, link, self._request_limit)
            reader = _TreeReader(requests)
            timeout = asyncio.timeout(self._deadline)
            try:
                async with timeout:
                    yield await _select(requests, reader)
            except TimeoutError as exc:
                if not timeout.expired():
                    raise
                error = SkillSourceTimeout("GitHub request deadline expired.")
                report_server_error("skills", "github_fetch", error=error, diagnostic=str(error))
                raise error from exc
