from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from aodev_core.domain import Author
from aodev_server.skill_installation.bundle import BundleFile, SkillBundle, load_skill_bundle
from aodev_server.skill_installation.previews import (
    DestinationChanged,
    DestinationReview,
    InstallTarget,
    NameMatch,
    PreviewConflict,
    PreviewGone,
    PreviewLimitExceeded,
    PreviewNotFound,
    PreviewRegistry,
)
from test_skill_install_github import COMMIT, CONTENTS, ORIGIN, file, fixture, source

VIEWER = Author("human", "owner")
OTHER_VIEWER = Author("human", "other")
TARGET = InstallTarget(workspace_id="workspace")
REVIEW = DestinationReview("target-version", (".agents/skills/review/SKILL.md",))
BUNDLE = SkillBundle(
    ORIGIN,
    COMMIT,
    "review",
    "Review a change",
    "Instructions.",
    (BundleFile("SKILL.md", CONTENTS),),
    (),
)


async def unexpected_publication(preview, action):
    pytest.fail("This preview must not be published")


class TestTime:
    __test__ = False

    def __init__(self):
        self.elapsed = 0.0

    def now(self):
        return datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=self.elapsed)

    def timer(self):
        return self.elapsed


async def test_preview_ownership_and_cancellation():
    registry = PreviewRegistry(unexpected_publication)
    preview = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)

    for viewer in (OTHER_VIEWER, Author("agent", VIEWER.id)):
        with pytest.raises(PreviewNotFound):
            await registry.confirm(viewer, preview.id, "create")
        with pytest.raises(PreviewNotFound):
            registry.cancel(viewer, preview.id)
    registry.cancel(VIEWER, preview.id)
    with pytest.raises(PreviewGone):
        await registry.confirm(VIEWER, preview.id, "create")
    with pytest.raises(PreviewGone):
        registry.cancel(VIEWER, preview.id)


async def test_expiration_frees_capacity_and_reports_a_bounded_tombstone():
    time = TestTime()
    ttl = timedelta(seconds=60)
    registry = PreviewRegistry(
        unexpected_publication, clock=time, timer=time.timer, ttl=ttl, max_per_viewer=1
    )
    preview = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    assert preview.expires_at == time.now() + ttl

    time.elapsed = 60
    with pytest.raises(PreviewGone):
        await registry.confirm(VIEWER, preview.id, "create")
    assert registry.create(VIEWER, TARGET, BUNDLE, REVIEW).id != preview.id
    time.elapsed = 120
    with pytest.raises(PreviewNotFound):
        registry.cancel(VIEWER, preview.id)


async def test_install_and_replace_require_matching_explicit_actions():
    calls = []

    async def publish(preview, action):
        calls.append((preview, action))
        return "installed"

    registry = PreviewRegistry(publish)
    replacement = replace(REVIEW, matches=(NameMatch("existing", "review"),), replaceable=True)
    ambiguous = replace(replacement, matches=(*replacement.matches, NameMatch("other", "review")))
    new_preview = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    replace_preview = registry.create(VIEWER, TARGET, BUNDLE, replacement)
    ambiguous_preview = registry.create(VIEWER, TARGET, BUNDLE, ambiguous)
    for preview, action in [
        (new_preview, "replace"),
        (replace_preview, "create"),
        (ambiguous_preview, "create"),
        (ambiguous_preview, "replace"),
    ]:
        with pytest.raises(PreviewConflict):
            await registry.confirm(VIEWER, preview.id, action)

    assert calls == []
    assert await registry.confirm(VIEWER, replace_preview.id, "replace") == "installed"
    assert calls == [(replace_preview, "replace")]
    with pytest.raises(PreviewConflict):
        await registry.confirm(VIEWER, replace_preview.id, "create")
    with pytest.raises(PreviewConflict):
        registry.cancel(VIEWER, replace_preview.id)


async def test_only_one_publication_runs_when_confirmation_races_or_a_response_is_lost():
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def publish(preview, action):
        calls.append((preview, action))
        started.set()
        await release.wait()
        return "installed"

    registry = PreviewRegistry(publish)
    preview = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    disconnected = asyncio.create_task(registry.confirm(VIEWER, preview.id, "create"))
    await started.wait()
    concurrent = asyncio.create_task(registry.confirm(VIEWER, preview.id, "create"))

    with pytest.raises(PreviewConflict):
        registry.cancel(VIEWER, preview.id)
    disconnected.cancel()
    with pytest.raises(asyncio.CancelledError):
        await disconnected
    release.set()

    assert await concurrent == "installed"
    assert await registry.confirm(VIEWER, preview.id, "create") == "installed"
    assert calls == [(preview, "create")]


async def test_destination_changes_require_a_new_review():
    calls = []

    async def publish(preview, action):
        calls.append(preview.destination.revision)
        raise DestinationChanged("The reviewed entry was edited.")

    registry = PreviewRegistry(publish, max_per_viewer=1)
    preview = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    with pytest.raises(DestinationChanged, match="edited"):
        await registry.confirm(VIEWER, preview.id, "create")
    with pytest.raises(DestinationChanged, match="Review"):
        await registry.confirm(VIEWER, preview.id, "create")
    assert calls == [REVIEW.revision]
    assert registry.create(VIEWER, TARGET, BUNDLE, REVIEW).id != preview.id


async def test_failed_publication_can_retry_the_same_review():
    calls = 0

    async def publish(preview, action):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("write failed")
        return "installed"

    registry = PreviewRegistry(publish)
    preview = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    with pytest.raises(OSError, match="write failed"):
        await registry.confirm(VIEWER, preview.id, "create")
    assert await registry.confirm(VIEWER, preview.id, "create") == "installed"
    assert calls == 2


def test_registry_caps_active_count_and_retained_payload_bytes():
    registry = PreviewRegistry(unexpected_publication, max_per_viewer=1, max_previews=2)
    first = registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    with pytest.raises(PreviewLimitExceeded):
        registry.create(VIEWER, TARGET, BUNDLE, REVIEW)
    registry.create(OTHER_VIEWER, TARGET, BUNDLE, REVIEW)
    with pytest.raises(PreviewLimitExceeded):
        registry.create(Author("human", "third"), TARGET, BUNDLE, REVIEW)
    registry.cancel(VIEWER, first.id)
    assert registry.create(VIEWER, TARGET, BUNDLE, REVIEW).id != first.id

    registry = PreviewRegistry(unexpected_publication, max_bytes=4096)
    large = replace(BUNDLE, files=(BundleFile("SKILL.md", b" " * 2600),))
    first = registry.create(VIEWER, TARGET, large, REVIEW)
    with pytest.raises(PreviewLimitExceeded):
        registry.create(OTHER_VIEWER, TARGET, large, REVIEW)
    registry.cancel(VIEWER, first.id)
    registry.create(OTHER_VIEWER, TARGET, large, REVIEW)


async def test_confirmation_uses_reviewed_commit_and_bytes_after_branch_moves():
    responses = fixture(file())
    github = source(responses)
    reviewed = await load_skill_bundle(github, ORIGIN)
    calls = []

    async def publish(preview, action):
        calls.append((preview.target, preview.destination.revision, action, preview.bundle))
        return "installed"

    registry = PreviewRegistry(publish)
    preview = registry.create(VIEWER, TARGET, reviewed, REVIEW)

    new_commit = "1" * 40
    responses[b"/commits/main"] = {**responses[b"/commits/main"], "sha": new_commit}
    assert (await load_skill_bundle(github, ORIGIN)).commit == new_commit
    responses.clear()

    assert await registry.confirm(VIEWER, preview.id, "create") == "installed"
    assert calls == [(TARGET, REVIEW.revision, "create", reviewed)]
    assert reviewed.commit == COMMIT
    assert reviewed.files[0].content == CONTENTS
