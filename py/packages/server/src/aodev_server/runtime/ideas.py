"""Execute the fixed Ideas phases without exposing intermediate model output."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from functools import partial
from random import SystemRandom
from uuid import uuid4

from aodev_core.domain import Session, Turn
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import AgentNotFound, BackendError
from aodev_core.scenario_runs import (
    ScenarioBallot,
    ScenarioPhase,
    ScenarioProposal,
    ScenarioStatus,
    ScenarioValidationError,
    eligible_memberships,
    rank_options,
    singleton_options,
    validate_ballot,
    validate_grouping,
    validate_proposals,
)
from aodev_store import SqliteSessionStore

IDEAS_RESPONSE_TIMEOUT_SECONDS = 120


class IdeasRun:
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
        self.phase = ScenarioPhase.PROPOSAL
        self.total = len(session.agent_participants)
        self.settled = 0
        self.failures: list[str] = []
        self.turn_status = "finished"
        self.first = True
        self.random = SystemRandom()
        self.inference: asyncio.Task[str] | None = None
        self.turn_settled = asyncio.Event()

    async def progress(self, phase: ScenarioPhase, total: int) -> None:
        settled = self.settled if phase == self.phase else 0
        updated = await self.store.update_board_run_progress(
            self.session.id,
            expected_phase=self.phase,
            phase=phase,
            completed_steps=settled,
            total_steps=total,
            failure_count=len(self.failures),
        )
        if updated is None:
            raise asyncio.CancelledError
        self.phase, self.total, self.settled = phase, total, settled

    async def step[T](
        self,
        member: str,
        instruction: str,
        data: dict,
        validate: Callable[[object], T],
        *,
        pending: Turn | None = None,
    ) -> T | None:
        if not self.first:
            successor = (
                replace(pending, status="running", started_at=self.now())
                if pending
                else Turn(
                    uuid4().hex,
                    self.session.id,
                    "running",
                    input_message_id=self.turn.input_message_id,
                    participant_id=member,
                    started_at=self.now(),
                )
            )
            if not await self.store.handoff_ideas_turn(self.turn, successor, self.turn_status):
                raise asyncio.CancelledError
            self.turn_settled.set()
            self.turn_settled = asyncio.Event()
            self.turn = successor
        self.first = False
        self.turn_status = "finished"
        result = None
        try:
            async with asyncio.timeout(IDEAS_RESPONSE_TIMEOUT_SECONDS):
                self.inference = asyncio.create_task(self.complete(self.turn, instruction, data))
                try:
                    raw = await self.inference
                except asyncio.CancelledError:
                    if asyncio.current_task().cancelling():
                        raise
                    self.turn_status = "cancelled"
                    raise ScenarioValidationError("contribution stopped") from None
                finally:
                    self.inference = None
            response = json.loads(raw)
            result = validate(response)
            if not await self.store.save_board_run_private_response(
                self.session.id,
                self.phase,
                member,
                json.dumps(response),
            ):
                raise asyncio.CancelledError
        except (AgentNotFound, BackendError, TimeoutError, ValueError, RecursionError):
            if self.turn_status != "cancelled":
                self.turn_status = "failed"
                report_server_error(
                    "runtime",
                    "ideas_contribution",
                    kind="contribution_failed",
                    session_id=self.session.id,
                    turn_id=self.turn.id,
                )
            name = self.session.require_participant(member).display_name
            failure = (
                "Grouping failed. Proposals were kept separate."
                if self.phase == ScenarioPhase.GROUPING
                else f"{name}: {self.phase.value} contribution unavailable."
            )
            self.failures.append(failure)
        self.settled += 1
        await self.progress(self.phase, self.total)
        return result

    def anonymous(self, text: str) -> str:
        for member in self.session.agent_participants:
            for label in (member.display_name, member.agent_id, member.id):
                if label:
                    text = re.sub(rf"(?<!\w)@?{re.escape(label)}(?!\w)", "", text, flags=re.I)
        text = re.sub(r"(?im)^\s*(?:author|proposed by|submitted by)\s*[:–-]\s*.*$", "", text)
        return text.strip(" \t\n:-")

    async def run(self, brief: str, limit: int, attachment: str | None) -> None:
        input_data = {"brief": brief}
        if attachment is not None:
            input_data["saved_result"] = json.loads(attachment)
        members = tuple(member.id for member in self.session.agent_participants)
        pending = {turn.participant_id: turn for turn in self.session.pending_turns}
        proposals: list[ScenarioProposal] = []
        for member in members:

            def validate(response: object, member: str = member) -> tuple[ScenarioProposal, ...]:
                original = validate_proposals(
                    response,
                    membership_id=member,
                    proposal_limit=limit,
                    id_prefix=uuid4().hex,
                )
                if not original or any(not self.anonymous(item.text) for item in original):
                    raise ScenarioValidationError("no usable proposals")
                return original

            contribution = await self.step(
                member,
                f"Return a JSON array with one to {limit} proposal strings.",
                input_data,
                validate,
                pending=pending.get(member),
            )
            proposals.extend(contribution or ())
        if not proposals:
            await self.store.terminate_board_run(self.session.id, ScenarioStatus.FAILED)
            return

        await self.progress(ScenarioPhase.GROUPING, 1)
        review = [{"id": p.id, "text": self.anonymous(p.text)} for p in proposals]
        self.random.shuffle(review)
        originals = tuple(proposals)
        options = await self.step(
            proposals[0].author_membership_id,
            "Group equivalent proposals. Return a JSON array of arrays of IDs. "
            "Use every ID exactly once.",
            {"proposals": review},
            lambda response: validate_grouping(response, originals),
        )
        options = options or singleton_options(originals)
        electorates = {option.id: eligible_memberships(option, members) for option in options}
        voters = [
            (member, [option for option in options if member in electorates[option.id]])
            for member in members
        ]
        voters = [(member, eligible) for member, eligible in voters if eligible]
        ballots: list[ScenarioBallot] = []
        if voters:
            await self.progress(ScenarioPhase.SCORING, len(voters))
        for member, eligible in voters:
            aliases = {uuid4().hex: option.id for option in eligible}
            review = [
                {
                    "id": alias,
                    "variants": list(
                        dict.fromkeys(
                            self.anonymous(proposal.text) for proposal in option.originals
                        )
                    ),
                }
                for alias, option in zip(aliases, eligible, strict=True)
            ]
            self.random.shuffle(review)
            ballot = await self.step(
                member,
                "Return a JSON array with one object per option containing option_id, "
                "integer score from 1 to 5, and optional objection.",
                {**input_data, "options": review},
                partial(
                    validate_ballot,
                    membership_id=member,
                    eligible_option_ids=tuple(aliases),
                ),
            )
            if ballot is not None:
                ballots.append(
                    replace(
                        ballot,
                        votes=tuple(
                            replace(vote, option_id=aliases[vote.option_id])
                            for vote in ballot.votes
                        ),
                    )
                )
        await self.progress(ScenarioPhase.PUBLICATION, 1)
        ranked = rank_options(options, tuple(ballots), electorates)
        rows = []
        for option in ranked:
            row = asdict(option)
            author_ids = row.pop("author_membership_ids")
            reason = row.pop("unscored_reason")
            if reason is not None:
                self.failures.append(f"Option {option.id}: {reason.replace('_', ' ')}.")
            row["authors"] = [
                {
                    "membership_id": member.id,
                    "agent_id": member.agent_id,
                    "name": member.display_name,
                }
                for author_id in author_ids
                for member in (self.session.require_participant(author_id),)
            ]
            rows.append(row)
        await self.store.publish_board_run_result(
            self.session.id,
            uuid4().hex,
            self.now(),
            json.dumps(
                {
                    "options": rows,
                    "failures": self.failures,
                    "unscored_option_ids": [row.id for row in ranked if row.rank is None],
                }
            ),
            last_turn_status=self.turn_status,
        )
