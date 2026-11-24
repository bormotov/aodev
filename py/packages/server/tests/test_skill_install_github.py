from __future__ import annotations

import asyncio
import base64

import httpx
import pytest
from aodev_server.skill_installation.github import (
    GitHubSkillSource,
    InvalidSkillSource,
    SkillSourceTimeout,
    SkillSourceUnavailable,
    UnsupportedSkillLink,
)

ORIGIN = "https://github.com/octocat/skills"
REPO = b"/repos/octocat/skills"
COMMIT = "a" * 40
TREE = "b" * 40
FOLDER = "c" * 40
BLOB = "d" * 40
CONTENTS = b"---\nname: review\ndescription: Review a change\n---\nInstructions.\n"


def file(path: str = "SKILL.md") -> dict:
    return {"path": path, "mode": "100644", "sha": BLOB, "size": len(CONTENTS)}


def directory(path: str = "review") -> dict:
    return {"path": path, "mode": "040000", "sha": FOLDER}


def commit() -> dict:
    return {"sha": COMMIT, "commit": {"tree": {"sha": TREE}}}


def tree(sha: str, *entries: dict, truncated: bool = False) -> dict:
    return {"sha": sha, "truncated": truncated, "tree": list(entries)}


def source(responses: dict[bytes, dict | httpx.Response], **kwargs) -> GitHubSkillSource:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com"
        assert request.url.scheme == "https"
        assert "authorization" not in request.headers
        assert request.url.raw_path.startswith(REPO)
        suffix = request.url.raw_path.removeprefix(REPO)
        answer = responses.get(suffix)
        if isinstance(answer, httpx.Response):
            return answer
        if answer is None and suffix.startswith(b"/commits/"):
            return httpx.Response(404)
        assert answer is not None, suffix
        return httpx.Response(200, json=answer)

    return GitHubSkillSource(transport=httpx.MockTransport(handle), **kwargs)


def fixture(
    *entries: dict, refs: tuple[bytes, ...] = (b"main",)
) -> dict[bytes, dict | httpx.Response]:
    return {
        b"": {"private": False, "default_branch": "main"},
        **{b"/commits/" + ref: commit() for ref in refs},
        f"/git/trees/{TREE}".encode(): tree(TREE, *entries),
        f"/git/trees/{FOLDER}".encode(): tree(FOLDER, file(), file("Guide.md")),
        f"/git/blobs/{BLOB}".encode(): {
            "sha": BLOB,
            "size": len(CONTENTS),
            "encoding": "base64",
            "content": base64.encodebytes(CONTENTS).decode(),
        },
    }


@pytest.mark.parametrize(
    ("suffix", "refs", "path"),
    [
        ("", (b"main",), ("SKILL.md",)),
        ("/tree/main/review", (b"main",), ("review", "SKILL.md")),
        ("/blob/main/review/Guide.md", (b"main",), ("review", "Guide.md")),
        ("/tree/feature/review/review", (b"feature%2Freview",), ("review", "SKILL.md")),
        ("/tree/feature%2Freview/review", (b"feature%2Freview",), ("review", "SKILL.md")),
        (f"/blob/{COMMIT}/SKILL.md", (COMMIT.encode(),), ("SKILL.md",)),
    ],
)
async def test_resolves_link_and_reads_pinned_objects(suffix, refs, path):
    responses = fixture(file(), directory(), refs=refs)
    async with source(responses).open(ORIGIN + suffix) as revision:
        assert revision.source_url == ORIGIN + suffix
        assert revision.commit == COMMIT
        assert revision.skill_path == path
        entry = await revision.find(path)
        assert entry is not None
        assert await revision.read(entry) == CONTENTS


@pytest.mark.parametrize("matches", [0, 1, 2])
async def test_repository_fallback_requires_one_skill(matches):
    responses = fixture(directory())
    paths = (file("review/SKILL.md"), file("another/SKILL.md"))
    responses[f"/git/trees/{TREE}?recursive=1".encode()] = tree(TREE, *paths[:matches])
    if matches == 1:
        async with source(responses).open(ORIGIN) as revision:
            assert revision.skill_path == ("review", "SKILL.md")
    else:
        with pytest.raises(InvalidSkillSource, match="exactly one"):
            async with source(responses).open(ORIGIN):
                pytest.fail("A repository must identify a single Skill")


async def test_ambiguous_ref_and_path_require_a_permalink():
    responses = fixture(file(), directory(), refs=(b"main", b"main%2Freview"))
    with pytest.raises(InvalidSkillSource, match="multiple Skills"):
        async with source(responses).open(ORIGIN + "/tree/main/review"):
            pytest.fail("The link could identify two different Skills")


@pytest.mark.parametrize(
    "url",
    [
        "https://example.invalid/owner/repo",
        "http://github.com/owner/repo",
        "https://github.com@other.example/owner/repo",
        "https://github.com:443/owner/repo",
        ORIGIN + "/tree/main/../repo",
        ORIGIN + "/blob/main/guide%2Ffile.md",
        ORIGIN + "/blob/main/file.sh",
        ORIGIN + "/tree/main?token=secret",
        ORIGIN + "/tree/%2e%2e/review",
        ORIGIN + "/tree/main/%zz",
        ORIGIN + "/tree/main#",
    ],
)
async def test_unsupported_links_make_no_network_request(url):
    def unexpected(request):
        pytest.fail("Unexpected upstream request")

    github = GitHubSkillSource(transport=httpx.MockTransport(unexpected))
    with pytest.raises(UnsupportedSkillLink):
        async with github.open(url):
            pytest.fail("The link must be rejected")


async def test_private_repositories_are_rejected_without_tree_access():
    with pytest.raises(InvalidSkillSource, match="not public"):
        async with source({b"": {"private": True}}).open(ORIGIN):
            pytest.fail("The repository is private")


@pytest.mark.parametrize("status", [302, 403, 429, 503])
async def test_never_follows_redirects_and_reports_upstream_failures(status):
    response = httpx.Response(
        status,
        headers={"location": "https://elsewhere.invalid/", "x-ratelimit-remaining": "0"},
    )
    message = "rate limit" if status in (403, 429) else "could not serve"
    with pytest.raises(SkillSourceUnavailable, match=message):
        async with source({b"": response}).open(ORIGIN):
            pytest.fail("The upstream request failed")


async def test_truncated_repository_search_never_guesses():
    responses = fixture(directory())
    responses[f"/git/trees/{TREE}?recursive=1".encode()] = tree(
        TREE, file("review/SKILL.md"), truncated=True
    )
    with pytest.raises(InvalidSkillSource, match="incomplete"):
        async with source(responses).open(ORIGIN):
            pytest.fail("The listing is incomplete")
    async with source(responses).open(ORIGIN + "/tree/main/review") as revision:
        assert revision.skill_path == ("review", "SKILL.md")


async def test_resolve_and_blob_reads_share_a_request_budget():
    async with source(fixture(file()), request_limit=3).open(ORIGIN) as revision:
        entry = await revision.find(revision.skill_path)
        assert entry is not None
        with pytest.raises(InvalidSkillSource, match="lookup limit"):
            await revision.read(entry)


async def test_timeout_is_distinct_from_other_transport_failures():
    def timeout(request):
        raise httpx.ReadTimeout("transport details", request=request)

    github = GitHubSkillSource(transport=httpx.MockTransport(timeout))
    with pytest.raises(SkillSourceTimeout, match="GitHub request timed out"):
        async with github.open(ORIGIN):
            pytest.fail("The upstream request timed out")


async def test_overall_deadline_covers_delayed_upstream_responses():
    async def stalled(request):
        await asyncio.Event().wait()

    github = GitHubSkillSource(transport=httpx.MockTransport(stalled), deadline=0.01)
    with pytest.raises(SkillSourceTimeout, match="deadline expired"):
        async with github.open(ORIGIN):
            pytest.fail("The upstream request exceeded the deadline")
