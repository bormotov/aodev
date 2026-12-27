"""Execute fixed Debate phases with isolated structured requests."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict

from aodev_core.debate import (
    DebateAssignment,
    DebateProgress,
    DebateQuestion,
)
from aodev_core.domain import Session, TextPart, Turn
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import AgentNotFound, BackendError
from aodev_core.review import ReviewMember
from aodev_core.scenario_runs import ScenarioPhase, ScenarioStatus
from aodev_store import SqliteSessionStore

DEBATE_RESPONSE_TIMEOUT_SECONDS = 120


class DebateRun:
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

    def _brief(self, message_id: str) -> str:
        for message in self.session.messages:
            if message.id == message_id:
                return "".join(part.text for part in message.content if isinstance(part, TextPart))
        return ""

    @staticmethod
    def _reference(document: str | None) -> object | None:
        return json.loads(document) if document is not None else None

    @staticmethod
    def _idea_ids(
        progress: DebateProgress, assignment: DebateAssignment, *, active_only: bool
    ) -> tuple[str, ...]:
        return tuple(
            idea.id
            for idea in progress.ideas
            if idea.id in assignment.idea_ids and (not active_only or idea.withdrawal is None)
        )

    def _critique_questions(
        self, progress: DebateProgress, assignment: DebateAssignment
    ) -> tuple[DebateQuestion, ...]:
        return tuple(
            question
            for user_input in progress.user_input
            if user_input.round + 1 == progress.round
            for question in user_input.questions
            if question.id in assignment.question_ids
        )

    def _request(
        self,
        phase: ScenarioPhase,
        message_id: str,
        progress: DebateProgress,
        assignment: DebateAssignment,
        reference: object | None,
    ) -> tuple[str, dict]:
        member = assignment.member
        constraints = list(
            dict.fromkeys(
                constraint for item in progress.user_input for constraint in item.constraints
            )
        )
        data: dict = {
            "phase": phase.value,
            "round": progress.round,
            "max_rounds": progress.max_rounds,
            "brief": self._brief(message_id),
            "constraints": constraints,
            "member": self._member_dict(member),
        }
        if reference is not None:
            data["reference"] = reference
        if phase == ScenarioPhase.SEED:
            instruction = (
                f"You are {member.name}, a debate participant. Read the brief independently and "
                "return a JSON array of nonblank proposal strings. Return [] when you have no "
                "proposal."
            )
            return instruction, data
        if phase == ScenarioPhase.CRITIQUE:
            idea_ids = self._idea_ids(progress, assignment, active_only=True)
            data["ideas"] = [
                asdict(idea)
                for idea in progress.ideas
                if idea.id in assignment.idea_ids and idea.withdrawal is None
            ]
            data["objections"] = [
                asdict(objection)
                for objection in progress.objections
                if objection.idea_id in idea_ids
            ]
            data["questions"] = [
                {"id": question.id, "text": question.text}
                for question in self._critique_questions(progress, assignment)
            ]
            data["assigned_idea_ids"] = list(assignment.idea_ids)
            data["assigned_question_ids"] = list(assignment.question_ids)
            instruction = (
                f"You are {member.name}, a debate participant. Read the assigned active ideas "
                "and answer each assigned question. Return one JSON object with keys "
                "'objections' (array of objects with idea_id, nonblank argument and nonblank "
                "criterion) and 'answers' (array of objects with question_id and nonblank text). "
                "Answer every assigned question ID exactly once. Use [] when an array is empty."
            )
            return instruction, data
        if phase == ScenarioPhase.REPLY:
            idea_ids = self._idea_ids(progress, assignment, active_only=True)
            data["ideas"] = [asdict(idea) for idea in progress.ideas if idea.id in idea_ids]
            data["objections"] = [
                asdict(objection)
                for objection in progress.objections
                if objection.id in assignment.objection_ids
            ]
            data["assigned_idea_ids"] = list(assignment.idea_ids)
            data["assigned_objection_ids"] = list(assignment.objection_ids)
            instruction = (
                f"You are {member.name}, the author of the assigned ideas. Read the assigned "
                "outstanding objections and their exchange history. Return one JSON object with "
                "keys 'replies' (array of objects with objection_id, nonblank reason and "
                "optional argument), 'revisions' (array of objects with idea_id and nonblank "
                "replacement text, at most one per idea) and 'withdrawals' (array of objects "
                "with idea_id and nonblank reason). Reply to every assigned objection unless "
                "you withdraw its idea. Use [] when an array is empty."
            )
            return instruction, data
        if phase == ScenarioPhase.VERDICT:
            objections = tuple(
                objection
                for objection in progress.objections
                if objection.id in assignment.objection_ids
            )
            idea_ids = {objection.idea_id for objection in objections}
            data["ideas"] = [asdict(idea) for idea in progress.ideas if idea.id in idea_ids]
            data["objections"] = [asdict(objection) for objection in objections]
            data["assigned_objection_ids"] = list(assignment.objection_ids)
            instruction = (
                f"You are {member.name}, the critic of the assigned objections. Read each "
                "answered objection and judge it against its criterion. Return a JSON array "
                "with one object per assigned objection containing objection_id, outcome "
                "('resolved' or 'disputed'), nonblank reason and optional argument."
            )
            return instruction, data
        if phase == ScenarioPhase.NEW_IDEAS:
            data["ideas"] = [asdict(idea) for idea in progress.ideas]
            data["objections"] = [asdict(objection) for objection in progress.objections]
            data["user_input"] = [asdict(item) for item in progress.user_input]
            instruction = (
                f"You are {member.name}, a debate participant. Read the full discussion and "
                "return a JSON array of new nonblank proposal strings. Return [] when there "
                "are no new ideas."
            )
            return instruction, data
        raise ValueError(f"unexpected Debate phase {phase}")  # pragma: no cover

    @staticmethod
    def _member_dict(member: ReviewMember) -> dict:
        return asdict(member)

    async def _complete(self, instruction: str, data: dict) -> object:
        task: asyncio.Task[str] | None = None
        try:
            async with asyncio.timeout(DEBATE_RESPONSE_TIMEOUT_SECONDS):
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
                "debate_contribution",
                kind="contribution_failed",
                session_id=self.session.id,
                turn_id=self.turn.id,
            )
            return None

    async def run(self) -> None:
        while True:
            work = await self.store.get_board_debate_turn(self.session.id)
            if work is None:
                return
            self.turn = work.turn
            progress = work.progress
            debate = progress.debate
            if debate is None or self.turn.participant_id is None:
                return
            member = work.assignment.member
            if member.membership_id != self.turn.participant_id:  # pragma: no cover
                raise ValueError("Debate assignment does not match the scheduled turn")
            reference = self._reference(work.input_result_document)
            instruction, data = self._request(
                progress.phase, progress.message_id, debate, work.assignment, reference
            )
            response = await self._complete(instruction, data)
            settled = await self.store.settle_board_debate_turn(
                self.session.id,
                work.turn.id,
                debate.round,
                progress.phase,
                response,
            )
            self.turn_settled.set()
            self.turn_settled = asyncio.Event()
            if settled is None or settled.status is not ScenarioStatus.RUNNING:
                return
