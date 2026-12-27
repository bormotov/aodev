"""Execute the fixed Review phases without exposing intermediate model output."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from uuid import uuid4

from aodev_core.domain import Session, Turn
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import AgentNotFound, BackendError
from aodev_core.review import ReviewMember, ReviewProgress, ReviewThread
from aodev_core.scenario_runs import ScenarioPhase, ScenarioStatus
from aodev_store import SqliteSessionStore

REVIEW_RESPONSE_TIMEOUT_SECONDS = 120


class ReviewRun:
    def __init__(
        self,
        store: SqliteSessionStore,
        session: Session,
        turn: Turn,
        complete: Callable[[Turn, str, dict], Awaitable[str]],
        now: Callable[[], str],
    ) -> None:
        self.store = store
        self.session = session
        self.turn = turn
        self.complete = complete
        self.now = now
        self.inference: asyncio.Task[str] | None = None
        self.turn_settled = asyncio.Event()

    def _member(self, membership_id: str, review: ReviewProgress) -> ReviewMember:
        if review.holder.membership_id == membership_id:
            return review.holder
        participant = self.session.require_participant(membership_id)
        return ReviewMember(
            participant.id,
            participant.agent_id,
            participant.display_name or participant.agent_id,
        )

    @staticmethod
    def _reference(document: str | None) -> object | None:
        return json.loads(document) if document is not None else None

    def _review_request(
        self,
        member: ReviewMember,
        review: ReviewProgress,
        reference: object | None,
    ) -> tuple[str, dict]:
        own_threads = [
            thread.to_dict()
            for thread in review.threads
            if thread.author.membership_id == member.membership_id
        ]
        data: dict = {
            "round": review.round,
            "max_rounds": review.max_rounds,
            "draft": review.draft,
            "own_threads": own_threads,
        }
        if reference is not None:
            data["reference"] = reference
        instruction = (
            f"You are {member.name}, a reviewer. Read the current draft and return a JSON "
            "array of new comments. Each object must have exactly two keys: classification "
            "('blocking' or 'suggestion') and nonblank text. Return [] when there are no new "
            "comments. Prior open blockers are preserved by the server."
        )
        return instruction, data

    def _revision_request(
        self,
        member: ReviewMember,
        review: ReviewProgress,
        assigned: tuple[ReviewThread, ...],
        reference: object | None,
    ) -> tuple[str, dict]:
        new_comments = [thread.to_dict() for thread in assigned if thread.round == review.round]
        carried = [thread.to_dict() for thread in assigned if thread.round != review.round]
        data: dict = {
            "round": review.round,
            "max_rounds": review.max_rounds,
            "draft": review.draft,
            "new_comments": new_comments,
            "carried_blockers": carried,
        }
        if reference is not None:
            data["reference"] = reference
        instruction = (
            f"You are {member.name}, the draft holder. Read the draft, new comments and "
            "carried blockers with prior answers. Return one JSON object with keys 'draft' "
            "(a complete nonblank replacement document) and 'replies' (an array of objects "
            "with exactly comment_id and nonblank text). Answer every listed comment ID "
            "exactly once. You may keep the draft text unchanged with an explanation."
        )
        return instruction, data

    def _decision_request(
        self,
        member: ReviewMember,
        review: ReviewProgress,
        assigned: tuple[ReviewThread, ...],
        reference: object | None,
    ) -> tuple[str, dict]:
        data: dict = {
            "round": review.round,
            "max_rounds": review.max_rounds,
            "draft": review.draft,
            "blockers": [thread.to_dict() for thread in assigned],
        }
        if reference is not None:
            data["reference"] = reference
        instruction = (
            f"You are {member.name}, the author of the listed blockers. Check the current "
            "draft and the holder's replies. Return a JSON array with one object per assigned "
            "blocker containing exactly comment_id and decision ('close' or 'keep')."
        )
        return instruction, data

    async def _complete(self, instruction: str, data: dict) -> object:
        task: asyncio.Task[str] | None = None
        try:
            async with asyncio.timeout(REVIEW_RESPONSE_TIMEOUT_SECONDS):
                task = asyncio.create_task(self.complete(self.turn, instruction, data))
                self.inference = task
                try:
                    raw = await task
                finally:
                    self.inference = None
            return json.loads(raw)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                if task is not None and not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                raise
            return None
        except (AgentNotFound, BackendError, TimeoutError, ValueError, RecursionError):
            report_server_error(
                "runtime",
                "review_contribution",
                kind="contribution_failed",
                session_id=self.session.id,
                turn_id=self.turn.id,
            )
            return None

    async def run(self) -> None:
        while True:
            work = await self.store.get_board_review_turn(self.session.id)
            if work is None:
                return
            self.turn = work.turn
            progress = work.progress
            review = progress.review
            if review is None or self.turn.participant_id is None:
                return
            member = self._member(self.turn.participant_id, review)
            reference = self._reference(work.input_result_document)
            if progress.phase == ScenarioPhase.REVIEW:
                instruction, data = self._review_request(member, review, reference)
            elif progress.phase == ScenarioPhase.REVISION:
                instruction, data = self._revision_request(member, review, work.assigned, reference)
            elif progress.phase == ScenarioPhase.DECISION:
                instruction, data = self._decision_request(member, review, work.assigned, reference)
            elif progress.phase == ScenarioPhase.PUBLICATION:
                await self.store.publish_board_review_result(
                    self.session.id,
                    review.round,
                    uuid4().hex,
                    self.now(),
                )
                return
            else:  # pragma: no cover - storage and validation prevent other phases
                raise ValueError(f"unexpected Review phase {progress.phase}")
            response = await self._complete(instruction, data)
            settled = await self.store.settle_board_review_turn(
                self.session.id,
                work.turn.id,
                review.round,
                progress.phase,
                response,
            )
            self.turn_settled.set()
            self.turn_settled = asyncio.Event()
            if settled is None or settled.status is not ScenarioStatus.RUNNING:
                return
            if settled.phase == ScenarioPhase.PUBLICATION:
                settled_review = settled.review
                if settled_review is None:
                    return
                await self.store.publish_board_review_result(
                    self.session.id,
                    settled_review.round,
                    uuid4().hex,
                    self.now(),
                )
                return
