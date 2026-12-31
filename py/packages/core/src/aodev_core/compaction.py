"""Deterministic, model-free session context compaction.

The transcript is never rewritten. A compaction publishes a compact extractive
summary plus the identity of the last message it replaces; later prompts use the
summary followed by the retained suffix.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from aodev_core.command_history import CommandEvent, CommandInvocation, CommandResult
from aodev_core.domain import (
    AssistantMessage,
    MemoryWriteMethod,
    Message,
    SaveCoverage,
    Session,
    SessionCompaction,
    SessionParticipant,
    Skill,
    ToolMessage,
    UserMessage,
)
from aodev_core.error_reporting import report_server_error
from aodev_core.memory import MemoryService, MemoryWriteContext
from aodev_core.memory_redaction import redact_memory_text
from aodev_core.participant_context import (
    LOAD_SKILL_AUTHOR,
    LoadedSkills,
    LogSnapshot,
    ViewedMessage,
    compaction_prompt,
    complete_exchange_starts,
    projection_bytes,
    view,
)
from aodev_core.protocols import Clock, IdGenerator, ParticipantStateStore, SessionStore

DEFAULT_SUMMARY_BUDGET_BYTES = 2048
_PREVIOUS_SUMMARY_BYTES = 1024
_PER_MESSAGE_EXCERPT_BYTES = 160
_RETAINED_EXCHANGES = 2
_DEFAULT_STALE_RESERVATION_SECONDS = 300


@dataclass(frozen=True, slots=True)
class CompactionPlan:
    summary: str
    boundary_message_id: str
    removed_messages: tuple[Message, ...]
    removed_positions: tuple[int, ...]
    retained_messages: tuple[Message, ...]
    previous_summary: str | None
    redacted: bool


@runtime_checkable
class CompactionStore(Protocol):
    """Session storage that reserves and atomically publishes compactions."""

    async def claim_compaction(
        self,
        session_id: str,
        *,
        token: str,
        boundary_message_id: str,
        expected_message_count: int,
        previous_boundary_id: str | None,
        claimed_at: str,
        stale_before: str,
    ) -> bool: ...

    async def release_compaction(self, session_id: str, token: str) -> None: ...

    async def publish_compaction(
        self,
        session_id: str,
        *,
        token: str,
        summary: str,
        boundary_message_id: str,
        event: CommandEvent,
        published_at: str,
    ) -> bool: ...

    async def compaction_reserved(self, session_id: str) -> bool: ...

    async def clear_compaction_reservations(self) -> None: ...


def _truncate_utf8(text: str, limit_bytes: int) -> str:
    if limit_bytes <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= limit_bytes:
        return text
    return encoded[:limit_bytes].decode("utf-8", errors="ignore")


def _eligible(message: Message) -> bool:
    return isinstance(message, (UserMessage, AssistantMessage)) and bool(message.text.strip())


def build_summary(
    previous: str | None,
    messages: Sequence[Message],
    *,
    budget_bytes: int = DEFAULT_SUMMARY_BUDGET_BYTES,
) -> str | None:
    """Build a bounded, chronological summary with speaker attribution."""
    if budget_bytes <= 0:
        return None
    eligible = [message for message in messages if _eligible(message)]
    if not eligible:
        return None

    remaining = budget_bytes
    lines: list[str] = []
    if previous:
        previous_budget = min(_PREVIOUS_SUMMARY_BYTES, max(0, budget_bytes // 2))
        previous_excerpt = _truncate_utf8(previous.strip(), previous_budget)
        if previous_excerpt:
            lines.append(previous_excerpt)
            remaining -= len(previous_excerpt.encode("utf-8")) + 1

    entries: list[str] = []
    for message in reversed(eligible):
        if remaining <= 0:
            break
        role = "user" if isinstance(message, UserMessage) else "assistant"
        prefix = f"{role}: "
        separator = 1 if entries else 0
        available = remaining - len(prefix.encode("utf-8")) - separator
        if available < 16:
            break
        excerpt = _truncate_utf8(
            " ".join(message.text.split()), min(_PER_MESSAGE_EXCERPT_BYTES, available)
        )
        if not excerpt:
            continue
        line = prefix + excerpt
        size = len(line.encode("utf-8")) + separator
        entries.append(line)
        remaining -= size

    if eligible and not entries:
        return None
    if not lines and not entries:
        return None
    return "\n".join(lines + list(reversed(entries)))


def plan_compaction(
    messages: Sequence[Message],
    compaction: SessionCompaction | None,
    *,
    participant: SessionParticipant | None = None,
    turn_inputs: tuple[tuple[str, str], ...] = (),
    group_participants: tuple[SessionParticipant, ...] = (),
    mentions_enabled: bool = False,
    summary_budget_bytes: int = DEFAULT_SUMMARY_BUDGET_BYTES,
    skills: tuple[Skill, ...] = (),
) -> CompactionPlan | None:
    """Select an older prefix and build a smaller prompt projection."""
    log = LogSnapshot(
        tuple(messages),
        compaction,
        historical_count=len(messages),
        turn_inputs=turn_inputs,
        group_participants=group_participants,
        mentions_enabled=mentions_enabled,
    )
    boundary_position = log.boundary_position
    if compaction is not None and boundary_position is None:
        # The model can replay full history, but this plan cannot advance an unknown boundary.
        return None
    active_start = 0 if boundary_position is None else boundary_position + 1
    previous_summary = compaction.summary if compaction is not None else None
    active = log.messages[active_start:]
    exchanges = [index for index, message in enumerate(active) if isinstance(message, UserMessage)]
    if len(exchanges) <= _RETAINED_EXCHANGES:
        return None
    # If a user record arrived during a batch, retain from the earlier exchange.
    target = exchanges[-_RETAINED_EXCHANGES]
    cutoff = max(
        (start for start in complete_exchange_starts(active, participant) if start <= target),
        default=0,
    )
    if cutoff == 0:
        return None

    removed = active[:cutoff]
    retained = active[cutoff:]
    prefix = view(
        LogSnapshot(
            removed,
            historical_count=len(removed),
            turn_inputs=turn_inputs,
            group_participants=group_participants,
            mentions_enabled=mentions_enabled,
        ),
        participant,
    )
    raw_summary = build_summary(
        previous_summary, [item.message for item in prefix], budget_bytes=summary_budget_bytes
    )
    if raw_summary is None:
        return None
    summary, redacted_kinds = redact_memory_text(raw_summary)
    if not summary.strip():
        return None

    boundary = removed[-1]
    loaded = LoadedSkills.from_history(log.messages, participant, skills)
    before = projection_bytes(view(log, participant, loaded_skills=loaded))
    suffix = view(
        LogSnapshot(
            retained,
            historical_count=len(retained),
            turn_inputs=turn_inputs,
            group_participants=group_participants,
            mentions_enabled=mentions_enabled,
        ),
        participant,
        loaded_skills=loaded,
    )
    after = projection_bytes((ViewedMessage(compaction_prompt(summary), ()), *suffix))
    if after >= before:
        return None

    return CompactionPlan(
        summary=summary,
        boundary_message_id=boundary.id,
        removed_messages=removed,
        removed_positions=tuple(range(active_start, active_start + cutoff)),
        retained_messages=retained,
        previous_summary=previous_summary,
        redacted=bool(redacted_kinds) or summary != raw_summary,
    )


def _merge_ranges(ranges: Sequence[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def uncovered_ranges(
    positions: Sequence[int], coverage: Sequence[SaveCoverage]
) -> tuple[tuple[int, int], ...]:
    """Return contiguous removed positions not covered by durable receipts."""
    if not positions:
        return ()
    covered = _merge_ranges([(item.from_position, item.through_position) for item in coverage])
    result: list[tuple[int, int]] = []
    for position in sorted(set(positions)):
        if any(start <= position <= end for start, end in covered):
            continue
        if result and position == result[-1][1] + 1:
            result[-1] = (result[-1][0], position)
        else:
            result.append((position, position))
    return tuple(result)


@dataclass(slots=True)
class CompactionService:
    sessions: SessionStore
    memory: MemoryService | None
    clock: Clock
    ids: IdGenerator
    summary_budget_bytes: int = DEFAULT_SUMMARY_BUDGET_BYTES
    stale_reservation_seconds: int = _DEFAULT_STALE_RESERVATION_SECONDS
    settle_memory_saves: Callable[[str], Awaitable[None]] | None = field(default=None)
    resolve_skills: Callable[[Session, str | None], Awaitable[tuple[Skill, ...]]] | None = field(
        default=None
    )

    def __post_init__(self) -> None:
        if self.summary_budget_bytes <= 0:
            raise ValueError("compaction summary budget must be positive")
        if self.stale_reservation_seconds <= 0:
            raise ValueError("compaction reservation timeout must be positive")

    async def compact(
        self,
        session_id: str,
        *,
        user_id: str | None,
        workspace_id: str | None,
        invocation: CommandInvocation | None = None,
    ) -> CommandResult | CommandEvent:
        if not isinstance(self.sessions, CompactionStore):
            return _result("unavailable", "Compaction is unavailable.", {})
        if self.settle_memory_saves is not None:
            await self.settle_memory_saves(session_id)

        session = await self.sessions.get(session_id)
        participant = session.agent_participant
        skills = ()
        if (
            self.resolve_skills is not None
            and participant is not None
            and any(
                isinstance(message, ToolMessage)
                and message.participant_id == participant.id
                and message.author == LOAD_SKILL_AUTHOR
                for message in session.messages
            )
        ):
            skills = await self.resolve_skills(session, user_id)
        checkpoint = session.compaction
        if participant is not None and isinstance(self.sessions, ParticipantStateStore):
            checkpoint = (
                await self.sessions.get_participant_state(session_id, participant.id)
            ).compaction
        plan = plan_compaction(
            session.messages,
            checkpoint,
            participant=participant,
            turn_inputs=session.turn_inputs,
            group_participants=session.agent_participants,
            mentions_enabled=session.mentions_enabled,
            summary_budget_bytes=self.summary_budget_bytes,
            skills=skills,
        )
        if plan is None:
            return _result(
                "noop",
                "No older context is eligible for compaction.",
                {"compaction": None, "memory": {"write": "skipped"}},
            )

        now = self.clock.now()
        token = invocation.id if invocation is not None else self.ids.new_id()
        stale_before = now.timestamp() - self.stale_reservation_seconds
        claimed = await self.sessions.claim_compaction(
            session.id,
            token=token,
            boundary_message_id=plan.boundary_message_id,
            expected_message_count=len(session.messages),
            previous_boundary_id=checkpoint.boundary_message_id if checkpoint else None,
            claimed_at=str(now.timestamp()),
            stale_before=str(stale_before),
        )
        if not claimed:
            return _result(
                "conflict",
                "The session is busy or another compaction is in progress.",
                {"compaction": None, "memory": {"write": "skipped"}},
            )

        published = False
        try:
            try:
                memory_result = await self._save_uncovered(
                    session,
                    plan,
                    checkpoint=checkpoint,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    turn_id=invocation.turn_id if invocation is not None else None,
                )
            except Exception as exc:  # noqa: BLE001
                report_server_error("runtime", "command_compact", error=exc)
                return _result(
                    "failed",
                    "Compaction could not save the removed activity.",
                    {"compaction": None, "memory": {"write": "failed"}},
                )
            if isinstance(memory_result, CommandResult):
                return memory_result
            event = CommandEvent(
                invocation.id if invocation is not None else self.ids.new_id(),
                session.id,
                "compact",
                invocation.created_at if invocation is not None else now.isoformat(),
                CommandResult(
                    "ok",
                    "Session context compacted.",
                    {
                        "compaction": {
                            "boundary_message_id": plan.boundary_message_id,
                            "summary_bytes": len(plan.summary.encode("utf-8")),
                            "removed_messages": len(plan.removed_messages),
                            "retained_messages": len(plan.retained_messages),
                            "redacted": plan.redacted,
                        },
                        "memory": memory_result,
                    },
                ),
            )
            try:
                published = await self.sessions.publish_compaction(
                    session.id,
                    token=token,
                    summary=plan.summary,
                    boundary_message_id=plan.boundary_message_id,
                    event=event,
                    published_at=self.clock.now().isoformat(),
                )
            except Exception as exc:  # noqa: BLE001
                report_server_error("runtime", "command_compact", error=exc)
                return _result(
                    "failed",
                    "Compaction could not be published; retry when the session is idle.",
                    {"compaction": None, "memory": memory_result},
                )
            if published:
                return event
            return _result(
                "failed",
                "Compaction could not be published; retry when the session is idle.",
                {
                    "compaction": None,
                    "memory": memory_result,
                },
            )
        finally:
            if not published:
                await self.sessions.release_compaction(session.id, token)

    async def _save_uncovered(
        self,
        session: Session,
        plan: CompactionPlan,
        *,
        checkpoint: SessionCompaction | None,
        user_id: str | None,
        workspace_id: str | None,
        turn_id: str | None = None,
    ) -> dict[str, Any] | CommandResult:
        coverage: tuple[SaveCoverage, ...] = ()
        if self.memory is not None:
            coverage = await self.memory.save_coverage(session.id)
        ranges = uncovered_ranges(plan.removed_positions, coverage)
        if not ranges:
            return {"write": "skipped", "covered_ranges": []}
        if self.memory is None:
            return _result(
                "failed",
                "Compaction requires durable memory for the removed activity.",
                {"compaction": None, "memory": {"write": "failed"}},
            )

        position_set = {position for start, end in ranges for position in range(start, end + 1)}
        uncovered = tuple(
            message for position, message in enumerate(session.messages) if position in position_set
        )
        projected = view(
            LogSnapshot(
                uncovered,
                historical_count=len(uncovered),
                turn_inputs=session.turn_inputs,
                group_participants=session.agent_participants,
                mentions_enabled=session.mentions_enabled,
            ),
            session.agent_participant,
        )
        summary = build_summary(
            None, [item.message for item in projected], budget_bytes=self.summary_budget_bytes
        )
        if summary is None:
            return {"write": "skipped", "covered_ranges": []}
        previous_boundary = checkpoint.boundary_message_id if checkpoint is not None else ""
        operation_id = hashlib.sha256(
            f"{session.id}|{previous_boundary}|{plan.boundary_message_id}".encode()
        ).hexdigest()[:32]
        recorded_at = self.clock.now().isoformat()
        receipts = tuple(
            SaveCoverage(
                session.id,
                start,
                end,
                operation_id=operation_id,
                recorded_at=recorded_at,
            )
            for start, end in ranges
        )
        outcome = await self.memory.add_with_coverage(
            summary,
            context=MemoryWriteContext(
                session=session,
                workspace_id=workspace_id,
                user_id=user_id,
                agent_id=session.agent_id,
                turn_id=turn_id,
                method=MemoryWriteMethod.compaction,
            ),
            coverage=receipts,
            metadata={"kind": "compaction"},
        )
        return {
            "write": "created" if outcome.created else "duplicate",
            "covered_ranges": [list(item) for item in ranges],
            "redacted_kinds": list(outcome.redacted_kinds),
        }


def _result(code: str, detail: str, data: Mapping[str, Any]) -> CommandResult:
    return CommandResult(code, detail, dict(data))
