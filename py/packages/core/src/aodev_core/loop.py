"""The agent loop: one turn, expressed as a stream of typed events."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import datetime

from loguru import logger

from aodev_core.domain import (
    AgentConfig,
    CompletionRequest,
    MemoryRecord,
    Message,
)
from aodev_core.errors import SessionNotFound
from aodev_core.events import (
    AgentEvent,
    MemoryRecalled,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFailed,
    TurnFailureReason,
    TurnFinished,
    TurnStarted,
)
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
        user_input: str,
    ) -> AsyncIterator[AgentEvent]:
        """Run one turn and emit its events, ending with exactly one terminal event."""

        turn_id = self._ids.new_id()
        yield TurnStarted(turn_id=turn_id, session_id=session_id, agent_id=agent.id)

        with logger.contextualize(session_id=session_id, turn_id=turn_id):
            logger.info("turn started agent_id={}", agent.id)

            try:
                session = await self._sessions.get(session_id)
            except SessionNotFound as exc:
                yield self._failure(TurnFailureReason.SESSION_NOT_FOUND, _failure_detail(exc))
                return

            user_message = Message(
                id=self._ids.new_id(),
                role="user",
                content=user_input,
            )
            session = await self._sessions.append(session_id, [user_message])

            records = tuple(await self._memory.recall(user_input, MEMORY_RECALL_LIMIT))
            yield MemoryRecalled(records=records)
            logger.info("memory recalled records={}", len(records))

            steps = 0
            while True:
                if steps >= agent.max_steps:
                    yield self._failure(
                        TurnFailureReason.MAX_STEPS_EXCEEDED,
                        f"reached max_steps={agent.max_steps}",
                    )
                    return

                steps += 1
                prompt = self._build_prompt(agent, records, session.messages)
                yield ModelRequested(step=steps, message_count=len(prompt))
                logger.info("model requested step={} message_count={}", steps, len(prompt))

                started = self._clock.now()
                try:
                    completion = await self._backend.complete(
                        CompletionRequest(
                            messages=prompt,
                            tools=tuple(self._tools.specs()),
                        )
                    )
                except Exception as exc:
                    yield self._failure(TurnFailureReason.BACKEND_ERROR, _failure_detail(exc))
                    return

                duration_ms = self._elapsed_ms(started)
                yield ModelResponded(step=steps, completion=completion, duration_ms=duration_ms)
                logger.info(
                    "model responded step={} duration_ms={} tool_calls={}",
                    steps,
                    duration_ms,
                    len(completion.tool_calls),
                )

                assistant_message = Message(
                    id=self._ids.new_id(),
                    role="assistant",
                    content=completion.content or "",
                    tool_calls=completion.tool_calls,
                )
                session = await self._sessions.append(session_id, [assistant_message])

                if not completion.tool_calls:
                    yield TurnFinished(message=assistant_message)
                    logger.info("turn finished steps={}", steps)
                    return

                for call in completion.tool_calls:
                    yield ToolCalled(call=call)
                    logger.info("tool called name={} call_id={}", call.name, call.id)

                    try:
                        tool = self._tools.get(call.name)
                        result = await tool.invoke(call)
                    except Exception as exc:
                        yield self._failure(TurnFailureReason.TOOL_ERROR, _failure_detail(exc))
                        return

                    yield ToolReturned(result=result)
                    logger.info("tool returned name={} call_id={}", call.name, call.id)

                    tool_message = Message(
                        id=self._ids.new_id(),
                        role="tool",
                        content=result.content,
                        tool_call_id=result.tool_call_id,
                    )
                    session = await self._sessions.append(session_id, [tool_message])

    def _build_prompt(
        self,
        agent: AgentConfig,
        records: Sequence[MemoryRecord],
        history: Sequence[Message],
    ) -> tuple[Message, ...]:
        messages: list[Message] = []
        if agent.system_prompt:
            messages.append(
                Message(
                    id=self._ids.new_id(),
                    role="system",
                    content=agent.system_prompt,
                )
            )
        if records:
            messages.append(
                Message(
                    id=self._ids.new_id(),
                    role="system",
                    content="\n".join(record.text for record in records),
                )
            )
        messages.extend(history)
        return tuple(messages)

    def _elapsed_ms(self, started: datetime) -> int:
        finished = self._clock.now()
        return int((finished - started).total_seconds() * 1000)

    def _failure(self, reason: TurnFailureReason, detail: str) -> TurnFailed:
        logger.debug("turn failure detail={}", detail)
        logger.info("turn failed reason={}", reason.value)
        return TurnFailed(reason=reason, detail=detail)
