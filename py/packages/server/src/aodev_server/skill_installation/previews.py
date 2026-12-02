"""Bounded viewer-owned reviews and one explicit publication per preview."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic
from typing import Literal

from aodev_core.domain import Author, Skill
from aodev_core.error_reporting import report_server_error
from aodev_core.protocols import Clock
from aodev_core.runtime import SystemClock, Uuid4IdGenerator

from aodev_server.skill_installation.bundle import SkillBundle

InstallAction = Literal["create", "replace"]


class PreviewNotFound(LookupError):
    """An unknown preview, including a preview belonging to another viewer."""


class PreviewGone(LookupError):
    """A known preview that was cancelled or expired."""


class PreviewConflict(RuntimeError):
    """The requested action does not match the review or current state."""


class DestinationChanged(PreviewConflict):
    """The destination must be reviewed again before confirming."""


class PreviewLimitExceeded(RuntimeError):
    """The review registry has no capacity for another preview."""


@dataclass(frozen=True, slots=True)
class InstallTarget:
    workspace_id: str | None = None


@dataclass(frozen=True, slots=True)
class NameMatch:
    id: str
    name: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class DestinationReview:
    """A destination snapshot provided by the installer before any writes."""

    revision: str
    files_to_write: tuple[str, ...]
    matches: tuple[NameMatch, ...] = ()
    affected_paths: tuple[str, ...] = ()
    replaceable: bool = False
    expected_skill: Skill | None = None

    @property
    def action(self) -> InstallAction | None:
        if not self.matches:
            return "create"
        if self.replaceable and len(self.matches) == 1:
            return "replace"
        return None


@dataclass(frozen=True, slots=True)
class InstallPreview:
    id: str
    expires_at: datetime
    target: InstallTarget
    bundle: SkillBundle
    destination: DestinationReview


def _review_bytes(bundle: SkillBundle, review: DestinationReview) -> int:
    # Include the decoded instructions, path manifests, warnings, and conflict inventory.
    strings = [
        bundle.source_url,
        bundle.commit,
        bundle.name,
        bundle.description,
        bundle.body,
        review.revision,
        *review.files_to_write,
        *review.affected_paths,
    ]
    for file in bundle.files:
        strings.append(file.path)
    for warning in bundle.warnings:
        strings.extend((warning.reference, warning.reason))
    for match in review.matches:
        strings.extend((match.id, match.name, match.path or ""))
    if review.expected_skill is not None:
        strings.extend(
            (
                review.expected_skill.id,
                review.expected_skill.name,
                review.expected_skill.description,
                review.expected_skill.body,
            )
        )
        for file in review.expected_skill.files:
            strings.extend((file.path, file.content))
        if review.expected_skill.provenance is not None:
            strings.extend(
                (
                    review.expected_skill.provenance.source_url,
                    review.expected_skill.provenance.commit,
                )
            )
    return sum(len(value.encode()) + 64 for value in strings) + sum(
        len(file.content) + 64 for file in bundle.files
    )


@dataclass(slots=True)
class _Slot[Result]:
    viewer: Author
    expires: float
    forget_at: float
    reserved: int
    preview: InstallPreview | None
    action: InstallAction | None
    publication: asyncio.Task[Result] | None = None
    gone: bool = False
    stale: bool = False


def _consume_exception(task: asyncio.Task) -> None:
    # The request may have disconnected. Its publication still owns the outcome.
    if not task.cancelled():
        task.exception()


class PreviewRegistry[Result]:
    """Keep reviews on the server and serialize decisions on its event loop.

    The publisher receives the original bundle and destination revision. It must
    check that revision when applying the reviewed action and raise
    DestinationChanged if the reviewed state cannot be committed.
    """

    def __init__(
        self,
        publish: Callable[[InstallPreview, InstallAction], Awaitable[Result]],
        *,
        clock: Clock | None = None,
        timer: Callable[[], float] = monotonic,
        ttl: timedelta = timedelta(minutes=15),
        max_previews: int = 256,
        max_per_viewer: int = 8,
        max_bytes: int = 32 * 1024 * 1024,
    ) -> None:
        self._publish = publish
        self._clock = clock or SystemClock()
        self._ids = Uuid4IdGenerator()
        self._timer = timer
        self._ttl = ttl
        self._max_previews = max_previews
        self._max_per_viewer = max_per_viewer
        self._max_bytes = max_bytes
        self._slots: dict[str, _Slot[Result]] = {}
        self._reserved = 0

    def _release(self, slot: _Slot[Result]) -> None:
        self._reserved -= slot.reserved
        slot.reserved = 0
        slot.preview = None

    def _prune(self, now: float) -> None:
        forgotten = []
        for id_, slot in self._slots.items():
            if now < slot.expires or (slot.publication is not None and not slot.publication.done()):
                continue
            self._release(slot)
            slot.publication = None
            slot.gone = True
            if now >= slot.forget_at:
                forgotten.append(id_)
        for id_ in forgotten:
            del self._slots[id_]
        self._trim_retired()

    def _trim_retired(self) -> None:
        retired = [id_ for id_, slot in self._slots.items() if slot.gone or slot.stale]
        for id_ in retired[: max(0, len(retired) - self._max_previews)]:
            del self._slots[id_]

    def create(
        self, viewer: Author, target: InstallTarget, bundle: SkillBundle, review: DestinationReview
    ) -> InstallPreview:
        now = self._timer()
        self._prune(now)
        reserved = _review_bytes(bundle, review)
        active = [slot for slot in self._slots.values() if not (slot.gone or slot.stale)]
        owned = sum(slot.viewer == viewer for slot in active)
        if (
            len(active) >= self._max_previews
            or owned >= self._max_per_viewer
            or self._reserved + reserved > self._max_bytes
        ):
            raise PreviewLimitExceeded("Too many Skill previews. Try again later.")

        id_ = self._ids.new_id()
        while id_ in self._slots:
            id_ = self._ids.new_id()
        preview = InstallPreview(id_, self._clock.now() + self._ttl, target, bundle, review)
        seconds = self._ttl.total_seconds()
        self._slots[id_] = _Slot(
            viewer, now + seconds, now + 2 * seconds, reserved, preview, review.action
        )
        self._reserved += reserved
        return preview

    def _lookup(self, viewer: Author, id_: str) -> _Slot[Result]:
        now = self._timer()
        self._prune(now)
        slot = self._slots.get(id_)
        if slot is None or slot.viewer != viewer:
            raise PreviewNotFound("Skill preview not found.")
        if slot.gone or now >= slot.expires:
            raise PreviewGone("Skill preview expired or was cancelled.")
        return slot

    async def _complete(
        self, slot: _Slot[Result], preview: InstallPreview, action: InstallAction
    ) -> Result:
        try:
            result = await self._publish(preview, action)
        except DestinationChanged:
            self._release(slot)
            slot.stale = True
            slot.publication = None
            self._trim_retired()
            raise
        except BaseException as exc:
            # A failed publication must leave the destination intact. Callers can retry.
            report_server_error("skills", "installation", error=exc)
            slot.publication = None
            raise
        slot.preview = None
        return result

    async def confirm(self, viewer: Author, id_: str, action: InstallAction) -> Result:
        slot = self._lookup(viewer, id_)
        if slot.stale:
            raise DestinationChanged("The destination changed. Review the Skill again.")
        if slot.action is None or slot.action != action:
            raise PreviewConflict("The requested action is not available for this Skill preview.")
        if slot.publication is None:
            assert slot.preview is not None
            slot.publication = asyncio.create_task(self._complete(slot, slot.preview, action))
            slot.publication.add_done_callback(_consume_exception)
        return await asyncio.shield(slot.publication)

    def cancel(self, viewer: Author, id_: str) -> None:
        slot = self._lookup(viewer, id_)
        if slot.publication is not None:
            raise PreviewConflict("The Skill installation has already been confirmed.")
        self._release(slot)
        slot.gone = True
        self._trim_retired()
