"""The agent loop: one turn, expressed as a stream of typed events."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from dataclasses import replace
from datetime import datetime

from loguru import logger

from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    CompletionRequest,
    GenerationInfo,
    MemoryRecord,
    Message,
    ReasoningDelta,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolMessage,
    UserMessage,
)
from aodev_core.errors import (
    BackendError,
    BackendErrorKind,
    SessionConflict,
    SessionNotFound,
    StorageError,
)
from aodev_core.events import (
    AgentEvent,
    MemoryRecalled,
    ModelDelta,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFailed,
    TurnFailureReason,
    TurnFinished,
    TurnStarted,
)
from aodev_core.inference import CompletionAccumulator
from aodev_core.protocols import (
    Clock,
    IdGenerator,
    InferenceBackend,
    Memory,
    SessionStore,
    ToolRegistry,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator

MEMORY_RECALL_LIMIT = 3


def _failure_detail(exc: BaseException) -> str:
    message = str(exc)
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


class AgentLoop:
    """Drives a session through one turn at a time."""

    def __init__(
        self,
        backend: InferenceBackend,
        sessions: SessionStore,
        memory: Memory,
        tools: ToolRegistry,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
    ) -> None:
        self._backend = backend
        self._sessions = sessions
        self._memory = memory
        self._tools = tools
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()

    async def run(
        self,
        agent: AgentConfig,
        session_id: str,
        user_message: UserMessage | None = None,
        *,
        already_persisted: bool = False,
        turn_id: str | None = None,
        user_input: str | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Run one turn and emit its events, ending with exactly one terminal event.

        ``user_message`` lets the caller supply (and pre-persist) the user
        message. When ``already_persisted`` is set the loop uses that message as
        is and does not append it again; otherwise the loop appends it once as
        today. ``turn_id`` lets the caller fix the turn id (the runner owns the
        turn); when omitted the loop generates one. ``user_input`` preserves the
        historical string-based entry point used by the CLI.
        """

        resolved_turn_id = turn_id or self._ids.new_id()
        log = logger.bind(
            session_id=session_id,
            turn_id=resolved_turn_id,
            backend_id=agent.backend_id,
        )
        yield TurnStarted(turn_id=resolved_turn_id, session_id=session_id, agent_id=agent.id)

        log.info("turn started agent_id={}", agent.id)

        try:
            session = await self._sessions.get(session_id)
        except SessionNotFound as exc:
            yield self._failure(log, TurnFailureReason.SESSION_NOT_FOUND, _failure_detail(exc))
            return

        if user_message is None:
            if user_input is None:
                yield self._failure(
                    log,
                    TurnFailureReason.STORAGE_ERROR,
                    "no user message or input provided",
                )
                return
            user_message = UserMessage(id=self._ids.new_id(), content=(TextPart(user_input),))

        messages: list[Message] = list(session.messages)
        expected_count = len(messages)
        if not already_persisted:
            try:
                await self._sessions.append(
                    session_id, [user_message], expected_count=expected_count
                )
            except SessionConflict as exc:
                yield self._failure(log, TurnFailureReason.SESSION_CONFLICT, _failure_detail(exc))
                return
            except StorageError as exc:
                yield self._failure(log, TurnFailureReason.STORAGE_ERROR, _failure_detail(exc))
                return
            messages.append(user_message)
            expected_count += 1

        records = tuple(await self._memory.recall(user_message.text, MEMORY_RECALL_LIMIT))
        yield MemoryRecalled(records=records)
        log.info("memory recalled records={}", len(records))

        steps = 0
        while True:
            if steps >= agent.max_steps:
                yield self._failure(
                    log,
                    TurnFailureReason.MAX_STEPS_EXCEEDED,
                    f"reached max_steps={agent.max_steps}",
                )
                return

            steps += 1
            prompt = self._build_prompt(agent, records, tuple(messages))
            yield ModelRequested(step=steps, message_count=len(prompt))
            log.info("model requested step={} message_count={}", steps, len(prompt))

            started = self._clock.now()
            accumulator = CompletionAccumulator()
            try:
                async with aclosing(
                    self._backend.stream(
                        CompletionRequest(
                            messages=prompt,
                            tools=tuple(self._tools.specs()),
                        )
                    )
                ) as chunks:
                    async for chunk in chunks:
                        if isinstance(chunk, (TextDelta, ReasoningDelta)):
                            yield ModelDelta(
                                step=steps,
                                text=chunk.text,
                                part="reasoning" if isinstance(chunk, ReasoningDelta) else "text",
                            )
                        accumulator.add(chunk)
                completion = accumulator.completion()
            except BackendError as exc:
                yield self._failure(
                    log,
                    TurnFailureReason.BACKEND_ERROR,
                    _failure_detail(exc),
                    error_kind=exc.kind,
                )
                return
            except Exception as exc:
                yield self._failure(log, TurnFailureReason.BACKEND_ERROR, _failure_detail(exc))
                return

            duration_ms = self._elapsed_ms(started)

            assistant_message = AssistantMessage(
                id=self._ids.new_id(),
                content=completion.content,
                tool_calls=completion.tool_calls,
                generation=GenerationInfo(
                    backend_id=agent.backend_id,
                    model=completion.model,
                    finish_reason=completion.finish_reason,
                    usage=completion.usage,
                    duration_ms=duration_ms,
                ),
            )
            try:
                stored = await self._sessions.append(
                    session_id, [assistant_message], expected_count=expected_count
                )
            except SessionConflict as exc:
                yield self._failure(log, TurnFailureReason.SESSION_CONFLICT, _failure_detail(exc))
                return
            except StorageError as exc:
                yield self._failure(log, TurnFailureReason.STORAGE_ERROR, _failure_detail(exc))
                return
            stored_assistant = stored[0]
            messages.append(stored_assistant)
            expected_count += 1

            yield ModelResponded(
                step=steps,
                completion=completion,
                duration_ms=duration_ms,
                message=stored_assistant,
            )
            usage = completion.usage
            log.info(
                "model responded step={} duration_ms={} finish_reason={} tool_calls={} "
                "prompt_tokens={} completion_tokens={}",
                steps,
                duration_ms,
                completion.finish_reason,
                len(completion.tool_calls),
                usage.prompt_tokens if usage else None,
                usage.completion_tokens if usage else None,
            )

            if not completion.tool_calls:
                yield TurnFinished(message=stored_assistant)
                log.info("turn finished steps={}", steps)
                return

            for call in completion.tool_calls:
                yield ToolCalled(call=call)
                log.info("tool called name={} call_id={}", call.name, call.id)

                try:
                    tool = self._tools.get(call.name)
                    result = await tool.invoke(call)
                except Exception as exc:
                    yield self._failure(log, TurnFailureReason.TOOL_ERROR, _failure_detail(exc))
                    return

                tool_message = ToolMessage(
                    id=self._ids.new_id(),
                    content=(TextPart(result.content),),
                    tool_call_id=result.tool_call_id,
                )
                try:
                    stored_tool = await self._sessions.append(
                        session_id, [tool_message], expected_count=expected_count
                    )
                except SessionConflict as exc:
                    yield self._failure(
                        log, TurnFailureReason.SESSION_CONFLICT, _failure_detail(exc)
                    )
                    return
                except StorageError as exc:
                    yield self._failure(log, TurnFailureReason.STORAGE_ERROR, _failure_detail(exc))
                    return
                yield ToolReturned(result=result, message=stored_tool[0])
                log.info("tool returned name={} call_id={}", call.name, call.id)
                messages.append(stored_tool[0])
                expected_count += 1

    def _build_prompt(
        self,
        agent: AgentConfig,
        records: Sequence[MemoryRecord],
        history: Sequence[Message],
    ) -> tuple[Message, ...]:
        messages: list[Message] = []
        if agent.system_prompt:
            messages.append(
                SystemMessage(
                    id=self._ids.new_id(),
                    content=(TextPart(agent.system_prompt),),
                )
            )
        if records:
            messages.append(
                SystemMessage(
                    id=self._ids.new_id(),
                    content=(TextPart("\n".join(record.text for record in records)),),
                )
            )
        for message in history:
            parts = tuple(part for part in message.content if isinstance(part, TextPart))
            messages.append(replace(message, content=parts))
        return tuple(messages)

    def _elapsed_ms(self, started: datetime) -> int:
        finished = self._clock.now()
        return int((finished - started).total_seconds() * 1000)

    def _failure(
        self,
        log,
        reason: TurnFailureReason,
        detail: str,
        error_kind: BackendErrorKind | None = None,
    ) -> TurnFailed:
        log.debug("turn failure detail={}", detail)
        log.info(
            "turn failed reason={} error_kind={}",
            reason.value,
            error_kind.value if error_kind else None,
        )
        return TurnFailed(reason=reason, detail=detail, error_kind=error_kind)
