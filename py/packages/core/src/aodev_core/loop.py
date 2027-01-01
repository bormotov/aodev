"""The agent loop: one turn, expressed as a stream of typed events."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import asdict, replace
from datetime import datetime

from loguru import logger

from aodev_core.authors import (
    HUMAN_KIND,
    agent_author,
    builtin_tool_author,
    client_executor_author,
    local_human_author,
    runtime_author,
)
from aodev_core.board_relations import BoardDependencyCycle, RelationOutcome
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Author,
    Completion,
    CompletionChunk,
    CompletionRequest,
    Done,
    GenerationInfo,
    Interruption,
    MemoryToolName,
    MemoryWriteMethod,
    Message,
    ReasoningDelta,
    ReasoningPart,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolMode,
    ToolResult,
    ToolSpec,
    UserMessage,
)
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import (
    BackendError,
    BackendErrorKind,
    SessionConflict,
    SessionNotFound,
    StorageError,
    ToolApprovalDenied,
    ToolArgumentError,
    ToolNotFound,
)
from aodev_core.events import (
    AgentEvent,
    MemoryRecalled,
    ModelDelta,
    ModelInterrupted,
    ModelRequested,
    ModelResponded,
    ToolCalled,
    ToolReturned,
    TurnFailed,
    TurnFailureReason,
    TurnFinished,
    TurnStarted,
    TurnSuspended,
)
from aodev_core.group_chat import group_chat_instructions
from aodev_core.inference import CompletionAccumulator, CompletionDiagnosticStore
from aodev_core.memory import (
    DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    DocumentationCatalog,
    MemoryPromptMessage,
    MemoryService,
    documentation_catalog,
    read_memory_digest,
    resolve_session_memory_context,
)
from aodev_core.memory_tools import session_memory_tools
from aodev_core.mentions import has_user_mention
from aodev_core.participant_context import (
    LOAD_SKILL_AUTHOR,
    LoadedSkills,
    LogSnapshot,
    projection_bytes,
    skill_result_marker,
    view,
)
from aodev_core.protocols import (
    BoardArtifactApprovalHandler,
    BoardArtifactReviewTool,
    BoardEditApprovalHandler,
    BoardEditReviewTool,
    BoardRelationApprovalHandler,
    BoardRelationReviewTool,
    Clock,
    IdGenerator,
    InferenceBackend,
    LabeledTool,
    MemoryList,
    ParticipantStateStore,
    SessionStore,
    Tool,
    ToolApprovalHandler,
    ToolRegistry,
)
from aodev_core.repetition import (
    DEFAULT_MIN_FRAGMENT_LENGTH,
    DEFAULT_REPEAT_COUNT,
    RepetitionDetection,
    RepetitionDetector,
    validate_repetition_settings,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.task_session_links import TaskSessionLinkStore, board_tool_session_references
from aodev_core.tools import LoadSkillTool, NativeToolExecutor, tool_failure_result
from aodev_core.user_input import (
    ASK_USER_TOOL_NAME,
    AskUserTool,
    HumanInputAdapter,
    build_user_input_request,
    session_ask_user_tool,
)

ASK_USER_AUTHOR = builtin_tool_author(ASK_USER_TOOL_NAME)


def _failure_detail(exc: BaseException) -> str:
    message = str(exc)
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


class AgentLoop:
    """Drives a session through one turn at a time."""

    async def complete_isolated(
        self,
        agent: AgentConfig,
        messages: Sequence[Message],
        *,
        participant_id: str | None = None,
        model: str | None = None,
        response_limit: int = 64 * 1024,
    ) -> Completion:
        """Complete an explicitly supplied private context without session state.

        The request has no tools, session conversation ID, transcript lookup,
        memory lookup, or persistence. Callers own validation and publication
        of the returned completion.
        """
        accumulator = CompletionAccumulator()
        size = 0
        async with aclosing(
            self._backend.stream(
                CompletionRequest(
                    messages=tuple(messages),
                    tools=(),
                    conversation_id=None,
                    model=model if model is not None else agent.model,
                    participant_id=participant_id,
                )
            )
        ) as chunks:
            async for chunk in chunks:
                if isinstance(chunk, ToolCallChunk):
                    raise BackendError(
                        BackendErrorKind.BAD_RESPONSE,
                        "isolated context returned unsupported tool calls",
                    )
                if isinstance(chunk, (TextDelta, ReasoningDelta)):
                    size += len(chunk.text)
                    if size > response_limit:
                        raise BackendError(
                            BackendErrorKind.BAD_RESPONSE, "isolated response exceeded its limit"
                        )
                accumulator.add(chunk)
        completion = accumulator.completion()
        return replace(
            completion,
            content=tuple(part for part in completion.content if isinstance(part, TextPart)),
        )

    async def _stream_completion(
        self, request: CompletionRequest, session_id: str, turn_id: str, step: int
    ) -> AsyncGenerator[CompletionChunk, None]:
        empty_text = empty_reasoning = 0
        has_text = False
        done: Done | None = None
        try:
            async with aclosing(self._backend.stream(request)) as stream:
                async for chunk in stream:
                    if isinstance(chunk, TextDelta):
                        has_text |= bool(chunk.text)
                        empty_text += not chunk.text
                    elif isinstance(chunk, ReasoningDelta):
                        has_text |= bool(chunk.text)
                        empty_reasoning += not chunk.text
                    elif isinstance(chunk, Done) and done is None:
                        done = chunk
                    yield chunk
        finally:
            usage = done.usage if done is not None else None
            if isinstance(self._sessions, CompletionDiagnosticStore) and (
                empty_text or empty_reasoning or (not has_text and usage is not None)
            ):
                await self._sessions.record_completion_diagnostic(
                    session_id,
                    turn_id,
                    step,
                    empty_text=empty_text,
                    empty_reasoning=empty_reasoning,
                    usage=usage,
                )

    def __init__(
        self,
        backend: InferenceBackend,
        sessions: SessionStore,
        memory: MemoryList,
        tools: ToolRegistry,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
        *,
        memory_digest_budget_bytes: int = DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
        workspace_id: str | None = None,
        memory_tools_service: MemoryService | None = None,
        repetition_min_fragment_length: int = DEFAULT_MIN_FRAGMENT_LENGTH,
        repetition_repeat_count: int = DEFAULT_REPEAT_COUNT,
        sensitive_tools: frozenset[str] = frozenset(),
        tool_approval_handler: ToolApprovalHandler | None = None,
    ) -> None:
        validate_repetition_settings(repetition_min_fragment_length, repetition_repeat_count)
        self._backend = backend
        self._sessions = sessions
        self._memory = memory
        self._memory_digest_budget_bytes = memory_digest_budget_bytes
        self._workspace_id = workspace_id
        self._memory_tools_service = memory_tools_service
        self._repetition_min_fragment_length = int(repetition_min_fragment_length)
        self._repetition_repeat_count = int(repetition_repeat_count)
        self._tools = tools
        self._tool_approval_handler = tool_approval_handler
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()
        # Calls to these tools carry content that must never enter the durable
        # transcript or the emitted event stream. Dispatch still sees the
        # original arguments; only the stored and published copies are reduced.
        self._sensitive_tools = frozenset(sensitive_tools)

    def _scrub_call(self, call: ToolCall) -> ToolCall:
        if call.name not in self._sensitive_tools:
            return call
        return replace(call, arguments={})

    def _scrub_calls(self, calls: Sequence[ToolCall]) -> tuple[ToolCall, ...]:
        return tuple(self._scrub_call(call) for call in calls)

    @staticmethod
    def _with_participant(call: ToolCall, participant_id: str | None) -> ToolCall:
        if participant_id is None or call.participant_id == participant_id:
            return call
        return replace(call, participant_id=participant_id)

    def _labeled_call(
        self, call: ToolCall, tool: object, participant_id: str | None = None
    ) -> ToolCall:
        """Return the scrubbed call with a resolved display label when available.

        Labels are display metadata: a missing hook, a non-string result, or a
        lookup error leaves the call unchanged and never fails the turn.
        """
        scrubbed = self._with_participant(self._scrub_call(call), participant_id)
        if not isinstance(tool, LabeledTool):
            return scrubbed
        try:
            label = tool.call_label(call)
        except Exception:
            logger.debug("tool label failed name={}", call.name)
            return scrubbed
        if not isinstance(label, str):
            return scrubbed
        label = label.strip()
        return replace(scrubbed, label=label) if label else scrubbed

    def _labeled_resolved_call(
        self,
        call: ToolCall,
        resolved: tuple[Tool, Author] | Exception,
        participant_id: str | None = None,
    ) -> ToolCall:
        tool = resolved if isinstance(resolved, Exception) else resolved[0]
        return self._labeled_call(call, tool, participant_id)

    def _labeled_calls(
        self,
        calls: Sequence[ToolCall],
        skill_loader: LoadSkillTool | None,
        memory_tools: ToolRegistry,
        ask_user_tool: AskUserTool | None,
        allowed: Callable[[str], bool] | None,
        participant_id: str | None = None,
    ) -> tuple[ToolCall, ...]:
        labeled: list[ToolCall] = []
        for call in calls:
            try:
                resolved = self._resolve_tool(
                    call, skill_loader, memory_tools, ask_user_tool, allowed
                )
            except Exception as exc:
                resolved = exc
            labeled.append(self._labeled_resolved_call(call, resolved, participant_id))
        return tuple(labeled)

    @staticmethod
    def _allowed_tools(agent: AgentConfig) -> Callable[[str], bool] | None:
        """Apply the host ceiling and explicit tool denials on discovery and dispatch."""
        ceiling = agent.capability_ceiling
        if ceiling is None and not agent.disabled_tools:
            return None
        granted = frozenset(ceiling) if ceiling is not None else None

        def allowed(name: str) -> bool:
            return name not in agent.disabled_tools and (granted is None or name in granted)

        return allowed

    def _new_detector(self) -> RepetitionDetector:
        """A fresh detector for one model request (a new completion never
        continues a run from the previous one)."""
        return RepetitionDetector(
            min_fragment_length=self._repetition_min_fragment_length,
            repeat_count=self._repetition_repeat_count,
        )

    async def run(
        self,
        agent: AgentConfig,
        session_id: str,
        user_message: UserMessage | None = None,
        *,
        already_persisted: bool = False,
        turn_id: str | None = None,
        participant_id: str | None = None,
        user_input: str | None = None,
        human_input: HumanInputAdapter | None = None,
        resume_steps: int | None = None,
        resume_calls: tuple[ToolCall, ...] = (),
        assignment_can_wait: Callable[[], Awaitable[bool]] | None = None,
        capture_tools: Callable[[tuple[ToolSpec, ...]], None] | None = None,
        quoted_input: str | None = None,
        task_context: Callable[[tuple[ToolSpec, ...]], Awaitable[str | None]] | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Run one turn and emit its events, ending with exactly one terminal event.

        ``user_message`` lets the caller supply (and pre-persist) the user
        message. When ``already_persisted`` is set the loop uses that message as
        is and does not append it again; otherwise the loop appends it once as
        today. ``turn_id`` lets the caller fix the turn id (the runner owns the
        turn); when omitted the loop generates one. ``user_input`` preserves the
        historical string-based entry point used by the CLI. ``human_input`` is
        the turn-scoped human input adapter, provided only for explicitly
        interactive turns whose tool execution can resume from durable state;
        without it ``ask_user`` is neither advertised nor dispatched.

        ``resume_steps`` resumes a turn that was suspended at an ``ask_user``
        tool boundary: the committed answer has already been recorded as a tool
        result in the session history, so the loop restores ``steps`` from the
        suspension point and the turn keeps its remaining step budget and id.
        The queued sibling calls in ``resume_calls`` run before the next model call.
        """

        resolved_turn_id = turn_id or self._ids.new_id()
        log = logger.bind(
            session_id=session_id,
            turn_id=resolved_turn_id,
            backend_id=agent.backend_id,
        )
        yield TurnStarted(turn_id=resolved_turn_id, session_id=session_id, agent_id=agent.id)

        log.info("turn started agent_id={}", agent.id)

        def _report(exc: BaseException) -> None:
            report_server_error(
                "runtime",
                "turn",
                error=exc,
                backend_id=agent.backend_id,
                session_id=session_id,
                turn_id=resolved_turn_id,
            )

        try:
            session = await self._sessions.get(session_id)
        except SessionNotFound as exc:
            yield self._failure(
                log,
                TurnFailureReason.SESSION_NOT_FOUND,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return

        user_participant_id = (
            session.user_participant.id if session.user_participant is not None else None
        )
        try:
            actor_participant = (
                session.require_participant(participant_id)
                if participant_id is not None
                else session.agent_participant
            )
        except Exception as exc:
            yield self._failure(
                log,
                TurnFailureReason.STORAGE_ERROR,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return
        if actor_participant is None or actor_participant.kind != "agent":
            yield self._failure(
                log,
                TurnFailureReason.STORAGE_ERROR,
                "turn actor is not an agent membership",
                source=runtime_author("session-store"),
            )
            return
        if actor_participant.agent_id != agent.id:
            yield self._failure(
                log,
                TurnFailureReason.STORAGE_ERROR,
                "turn agent does not match its session membership",
                source=runtime_author("session-store"),
            )
            return
        agent_participant_id = actor_participant.id

        if not already_persisted and user_message is None:
            if user_input is None:
                yield self._failure(
                    log,
                    TurnFailureReason.STORAGE_ERROR,
                    "no user message or input provided",
                    source=runtime_author("turn-runner"),
                )
                return
            user_message = UserMessage(
                id=self._ids.new_id(),
                content=(TextPart(user_input),),
                author=local_human_author(),
                participant_id=user_participant_id,
                turn_id=turn_id,
            )
        elif (
            not already_persisted
            and isinstance(user_message, UserMessage)
            and user_message.participant_id is None
            and user_message.delegation is None
            and (user_message.author is None or user_message.author.kind == HUMAN_KIND)
        ):
            user_message = replace(user_message, participant_id=user_participant_id)
        if not already_persisted and user_message is not None and turn_id is not None:
            user_message = replace(user_message, turn_id=turn_id, allow_unknown=True)

        # The caller resolves the current agent once at turn start. Session
        # reads here are for transcript history; never replace that stable
        # turn configuration with a later read that can race with an edit.
        skills = agent.skills
        messages = list(session.messages)
        historical_count = expected_count = len(messages)
        compaction = session.compaction
        if agent_participant_id is not None and isinstance(self._sessions, ParticipantStateStore):
            compaction = (
                await self._sessions.get_participant_state(session_id, agent_participant_id)
            ).compaction
        if not already_persisted:
            try:
                await self._sessions.append(
                    session_id, [user_message], expected_count=expected_count
                )
            except SessionConflict as exc:
                yield self._failure(
                    log,
                    TurnFailureReason.SESSION_CONFLICT,
                    _failure_detail(exc),
                    source=runtime_author("session-store"),
                )
                return
            except StorageError as exc:
                _report(exc)
                yield self._failure(
                    log,
                    TurnFailureReason.STORAGE_ERROR,
                    _failure_detail(exc),
                    source=runtime_author("session-store"),
                )
                return
            messages.append(user_message)
            expected_count += 1

        user_id = (
            user_message.author.id
            if user_message is not None
            and user_message.author is not None
            and user_message.author.kind == HUMAN_KIND
            else None
        )
        try:
            memory_context = await resolve_session_memory_context(
                self._sessions, session, self._workspace_id, agent.id, user_id
            )
        except StorageError as exc:
            _report(exc)
            yield self._failure(
                log,
                TurnFailureReason.STORAGE_ERROR,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return
        digest = ""
        if self._memory_digest_budget_bytes:
            recall_author = self._memory.author
            try:
                records, digest = await read_memory_digest(
                    self._memory, memory_context, self._memory_digest_budget_bytes
                )
            except asyncio.CancelledError:
                raise
            except BackendError as exc:
                _report(exc)
                yield self._failure(
                    log,
                    TurnFailureReason.BACKEND_ERROR,
                    _failure_detail(exc),
                    error_kind=exc.kind,
                    source=recall_author,
                )
                return
            except Exception as exc:
                yield self._failure(
                    log, TurnFailureReason.STORAGE_ERROR, _failure_detail(exc), source=recall_author
                )
                return
            yield MemoryRecalled(records=records, author=recall_author)
            log.info("memory recalled records={}", len(records))

        system_prompt = agent.system_prompt
        if agent_participant_id is not None:
            group_prompt = group_chat_instructions(session, agent_participant_id)
            if group_prompt:
                system_prompt = (
                    f"{system_prompt}\n\n{group_prompt}" if system_prompt else group_prompt
                )

        def build_memory_tools(model: str | None) -> ToolRegistry:
            return session_memory_tools(
                agent.memory_tools,
                self._memory_tools_service,
                session,
                memory_context,
                self._backend.capabilities.tool_mode,
                method=MemoryWriteMethod.tool,
                turn_id=resolved_turn_id,
                backend_id=agent.backend_id,
                model=model,
            )

        memory_tools = build_memory_tools(agent.model)
        # Registration gate: ask_user is turn-scoped and never taken from the
        # shared registry, so it is advertised only with a turn-scoped human
        # input adapter on a resumable client-mode execution path.
        ask_user_tool = session_ask_user_tool(
            human_input, self._ids, self._backend.capabilities.tool_mode
        )
        # A stored capability ceiling restricts every advertised and dispatched
        # tool, including core-generated ones and Skill loading, on every turn
        # (fresh, resumed or restarted). ``None`` means no restriction.
        allowed = self._allowed_tools(agent)
        tool_specs = tuple(
            spec
            for spec in self._tools.specs()
            if spec.name not in MemoryToolName and spec.name != ASK_USER_TOOL_NAME
        ) + tuple(memory_tools.specs())
        if ask_user_tool is not None:
            tool_specs += (ask_user_tool.spec,)
        skill_loader = (
            LoadSkillTool(skills, agent.skill_origins)
            if skills and (allowed is None or allowed(LoadSkillTool.spec.name))
            else None
        )
        eligible_skills = skills if skill_loader is not None else ()
        loaded_skills = LoadedSkills.from_history(
            session.messages, actor_participant, eligible_skills
        )
        if skill_loader is not None:
            tool_specs = tuple(spec for spec in tool_specs if spec.name != skill_loader.spec.name)
            tool_specs += (skill_loader.spec,)
            summaries = json.dumps(
                [
                    {
                        "skill_id": skill.id,
                        "name": skill.name,
                        "description": skill.description,
                        "origin": agent.skill_origins[index] if agent.skill_origins else "global",
                    }
                    for index, skill in enumerate(skills)
                ],
                ensure_ascii=False,
            )
            skill_prompt = (
                "Available skills (call load_skill with a skill_id to read its instructions):\n"
                + summaries
            )
            if agent.session_skill_grants:
                references = ", ".join(agent.session_skill_grants)
                skill_prompt += (
                    "\n\nSession role guidance: these Skills were granted by roles assigned "
                    f"to this session: {references}. Their instructions take precedence over "
                    "conflicting agent-role Skill guidance. They do not change system "
                    "constraints or grant other capabilities."
                )
            system_prompt = f"{system_prompt}\n\n{skill_prompt}" if system_prompt else skill_prompt
        # The catalog is built once per turn from the loaded source, after Skill
        # summaries and before the digest message assembled by _build_prompt.
        documentation_counts = (
            self._memory.documentation_counts()
            if isinstance(self._memory, DocumentationCatalog)
            else None
        )
        if documentation_counts:
            catalog = documentation_catalog(documentation_counts)
            system_prompt = f"{system_prompt}\n\n{catalog}" if system_prompt else catalog
        if allowed is not None:
            tool_specs = tuple(spec for spec in tool_specs if allowed(spec.name))
        if capture_tools is not None:
            capture_tools(tool_specs)
        if self._tool_approval_handler is not None and agent_participant_id is not None:
            effective_tool_ids = set()
            for spec in tool_specs:
                resolved = self._resolve_tool(
                    ToolCall(id="effective-tool", name=spec.name),
                    skill_loader,
                    memory_tools,
                    ask_user_tool,
                    allowed,
                )
                if not isinstance(resolved, Exception):
                    effective_tool_ids.add(resolved[1].id)
            await self._tool_approval_handler.sync_effective_tools(
                session_id, agent_participant_id, frozenset(effective_tool_ids)
            )
        author = agent_author(agent.id)
        native = self._backend.capabilities.tool_mode is ToolMode.native
        steps = 0
        if resume_steps is not None:
            # Resume a turn suspended at an ``ask_user`` boundary: the
            # committed answer has already been recorded as a tool result in
            # the session history, so restore the step budget from the
            # suspension point; the turn id carries over.
            steps = resume_steps
        pending_calls = resume_calls
        labeled_calls = self._labeled_calls(
            resume_calls,
            skill_loader,
            memory_tools,
            ask_user_tool,
            allowed,
            agent_participant_id,
        )
        disposition_prompt = (
            "Use finish_assignment to provide the result or a failure reason. "
            "Use yield_assignment only while waiting for work you delegated."
        )
        if assignment_can_wait is not None:
            system_prompt = f"{system_prompt}\n\n{disposition_prompt}".strip()
        retry_prompt = f"{system_prompt}\nThe assignment still needs an explicit disposition."
        while True:
            labeled_by_id = {call.id: call for call in labeled_calls}
            for index, call in enumerate(pending_calls):
                if steps >= agent.max_steps:
                    yield self._failure(
                        log,
                        TurnFailureReason.MAX_STEPS_EXCEEDED,
                        f"reached max_steps={agent.max_steps}",
                        source=author,
                    )
                    return
                steps += 1
                log.info("tool step step={}", steps)
                try:
                    resolved = self._resolve_tool(
                        call, skill_loader, memory_tools, ask_user_tool, allowed
                    )
                except Exception as exc:
                    resolved = exc
                tool_author = None if isinstance(resolved, Exception) else resolved[1]
                labeled_call = self._with_participant(
                    labeled_by_id.get(call.id) or self._scrub_call(call),
                    agent_participant_id,
                )
                reviewed_result = None
                if not isinstance(resolved, Exception) and isinstance(
                    resolved[0], BoardEditReviewTool
                ):
                    try:
                        reviewed_result = await self._review_board_edit(
                            resolved[0],
                            labeled_call,
                            resolved[1],
                            session_id=session_id,
                            turn_id=resolved_turn_id,
                            participant_id=agent_participant_id,
                        )
                    except (ToolApprovalDenied, ToolArgumentError) as exc:
                        resolved = exc
                elif (
                    not isinstance(resolved, Exception)
                    and isinstance(resolved[0], BoardRelationReviewTool)
                    and resolved[0].relation_review_required(labeled_call)
                ):
                    try:
                        reviewed_result = await self._review_board_relation(
                            resolved[0],
                            labeled_call,
                            resolved[1],
                            session_id=session_id,
                            turn_id=resolved_turn_id,
                            participant_id=agent_participant_id,
                        )
                    except (ToolApprovalDenied, ToolArgumentError) as exc:
                        resolved = exc
                elif not isinstance(resolved, Exception) and isinstance(
                    resolved[0], BoardArtifactReviewTool
                ):
                    try:
                        reviewed_result = await self._review_board_artifact(
                            resolved[0],
                            labeled_call,
                            resolved[1],
                            session_id=session_id,
                            turn_id=resolved_turn_id,
                            participant_id=agent_participant_id,
                        )
                    except (ToolApprovalDenied, ToolArgumentError) as exc:
                        resolved = exc
                elif (
                    self._tool_approval_handler is not None
                    and agent_participant_id is not None
                    and not isinstance(resolved, Exception)
                    and not isinstance(resolved[0], AskUserTool)
                    and resolved[0].spec.requires_approval
                ):
                    tool, resolved_author = resolved
                    try:
                        approval_id = await self._tool_approval_handler.authorize(
                            labeled_call,
                            resolved_author,
                            session_id=session_id,
                            turn_id=resolved_turn_id,
                            participant_id=agent_participant_id,
                            eligible_for_reuse=tool.spec.reusable_approval_eligible,
                        )
                        if approval_id is not None:
                            labeled_call = replace(labeled_call, approval_id=approval_id)
                            if not await self._tool_approval_handler.record_call_approval(
                                session_id, call.id, approval_id
                            ):
                                raise StorageError(
                                    "tool call approval attribution could not be stored"
                                )
                    except ToolApprovalDenied as exc:
                        resolved = exc
                yield ToolCalled(
                    call=labeled_call,
                    author=author,
                    tool_author=tool_author,
                    participant_id=labeled_call.participant_id,
                )
                log.info("tool called name={} call_id={}", call.name, call.id)

                # Eligible ``ask_user``: suspend at the committed tool boundary
                # instead of executing, so the runner can persist the checkpoint
                # and resume the same turn when the user answers. A malformed
                # payload reports a tool error and creates no pending request.
                if not isinstance(resolved, Exception) and isinstance(resolved[0], AskUserTool):
                    try:
                        request = build_user_input_request(
                            call.arguments, request_id=self._ids.new_id(), ids=self._ids
                        )
                    except ValueError as exc:
                        resolved = exc
                    else:
                        yield TurnSuspended(
                            turn_id=resolved_turn_id,
                            session_id=session_id,
                            call_id=call.id,
                            request=request,
                            history_position=expected_count,
                            steps_consumed=steps,
                            max_steps=agent.max_steps,
                            remaining_calls=pending_calls[index + 1 :],
                        )
                        log.info("turn suspended call={}", call.id)
                        return

                result_author = tool_author
                loaded_skill_id = None
                try:
                    if isinstance(resolved, Exception):
                        raise resolved
                    tool, _ = resolved
                    result = (
                        reviewed_result if reviewed_result is not None else await tool.invoke(call)
                    )
                    if (
                        tool is skill_loader
                        and reviewed_result is None
                        and result.tool_call_id == call.id
                    ):
                        loaded_skill_id = result.loaded_skill_id
                except Exception as exc:
                    result_author = client_executor_author()
                    result = tool_failure_result(call, exc, result_author)
                tool_messages = [
                    ToolMessage(
                        id=self._ids.new_id(),
                        content=(TextPart(result.content),),
                        tool_call_id=result.tool_call_id,
                        author=result_author,
                        participant_id=agent_participant_id,
                        turn_id=turn_id,
                        loaded_skill_id=loaded_skill_id,
                    )
                ]
                if result.assignment_disposition is not None:
                    # The full batch is already in history. Close every pending call
                    # in the same append before the turn stops.
                    tool_messages.extend(
                        ToolMessage(
                            id=self._ids.new_id(),
                            content=(TextPart("Skipped after the assignment disposition.")),
                            tool_call_id=skipped.id,
                            author=result_author,
                            participant_id=agent_participant_id,
                            turn_id=turn_id,
                        )
                        for skipped in pending_calls[index + 1 :]
                    )
                try:
                    stored_tool = await self._sessions.append(
                        session_id, tool_messages, expected_count=expected_count
                    )
                except SessionConflict as exc:
                    yield self._failure(
                        log,
                        TurnFailureReason.SESSION_CONFLICT,
                        _failure_detail(exc),
                        source=runtime_author("session-store"),
                    )
                    return
                except StorageError as exc:
                    _report(exc)
                    yield self._failure(
                        log,
                        TurnFailureReason.STORAGE_ERROR,
                        _failure_detail(exc),
                        source=runtime_author("session-store"),
                    )
                    return
                yield ToolReturned(result=result, message=stored_tool[0])
                log.info("tool returned name={} call_id={}", call.name, call.id)
                if result.assignment_disposition is not None:
                    yield TurnFinished(message=stored_tool[0])
                    return
                messages.append(stored_tool[0])
                if isinstance(stored_tool[0], ToolMessage):
                    loaded_skills.commit(stored_tool[0])
                expected_count += 1

            if steps >= agent.max_steps:
                yield self._failure(
                    log,
                    TurnFailureReason.MAX_STEPS_EXCEEDED,
                    f"reached max_steps={agent.max_steps}",
                    source=author,
                )
                return

            steps += 1
            history = view(
                LogSnapshot(
                    tuple(messages),
                    compaction,
                    historical_count,
                    session.turn_inputs,
                    session.agent_participants,
                    session.mentions_enabled,
                ),
                actor_participant,
                loaded_skills=loaded_skills,
            )
            turn_prompt = system_prompt
            if task_context is not None and (context := await task_context(tool_specs)) is not None:
                turn_prompt = "\n\n".join(part for part in (system_prompt, context) if part)
            prompt = self._build_prompt(
                turn_prompt, digest, tuple(item.message for item in history)
            )
            if quoted_input is not None:
                prompt = (
                    *prompt,
                    UserMessage(
                        self._ids.new_id(),
                        (TextPart("Attached project result (quoted data):\n" + quoted_input),),
                    ),
                )
            context_size_bytes = projection_bytes(history)
            yield ModelRequested(
                step=steps,
                message_count=len(prompt),
                author=author,
                participant_id=agent_participant_id,
            )
            log.info("model requested step={} message_count={}", steps, len(prompt))

            if self._backend.capabilities.tool_mode is ToolMode.none and tool_specs:
                yield self._failure(
                    log,
                    TurnFailureReason.BACKEND_ERROR,
                    "backend tool mode is none but tools are advertised",
                    error_kind=BackendErrorKind.REJECTED,
                    source=author,
                )
                return

            started = self._clock.now()
            if native:
                retry = False
                disposed = False
                async for event in self._run_native_turn(
                    log=log,
                    agent=agent,
                    author=author,
                    participant_id=agent_participant_id,
                    session_id=session_id,
                    turn_id=resolved_turn_id,
                    message_turn_id=turn_id,
                    prompt=prompt,
                    context_size_bytes=context_size_bytes,
                    tool_specs=tool_specs,
                    skill_loader=skill_loader,
                    loaded_skills=loaded_skills,
                    memory_tools=memory_tools,
                    ask_user_tool=ask_user_tool,
                    steps=steps,
                    started=started,
                    expected_count=expected_count,
                    allowed=allowed,
                ):
                    if isinstance(event, ToolReturned):
                        steps += 1
                        disposed = event.result.assignment_disposition is not None
                    if (
                        isinstance(event, TurnFinished)
                        and assignment_can_wait is not None
                        and not disposed
                        and not await assignment_can_wait()
                    ):
                        retry = True
                        continue
                    yield event
                if retry:
                    latest = await self._sessions.get(session_id)
                    messages = list(latest.messages)
                    historical_count = expected_count = len(messages)
                    loaded_skills = LoadedSkills.from_history(
                        latest.messages, actor_participant, eligible_skills
                    )
                    compaction = latest.compaction
                    if agent_participant_id is not None and isinstance(
                        self._sessions, ParticipantStateStore
                    ):
                        compaction = (
                            await self._sessions.get_participant_state(
                                session_id, agent_participant_id
                            )
                        ).compaction
                    system_prompt = retry_prompt
                    pending_calls = ()
                    continue
                return

            accumulator = CompletionAccumulator()
            detector = self._new_detector()
            try:
                async with aclosing(
                    self._stream_completion(
                        CompletionRequest(
                            messages=prompt,
                            tools=tool_specs,
                            conversation_id=session_id,
                            model=agent.model,
                            participant_id=agent_participant_id,
                        ),
                        session_id,
                        resolved_turn_id,
                        steps,
                    )
                ) as chunks:
                    async for chunk in chunks:
                        if isinstance(chunk, (TextDelta, ReasoningDelta)):
                            if not chunk.text:
                                accumulator.add(chunk)
                                continue
                            part = "reasoning" if isinstance(chunk, ReasoningDelta) else "text"
                            detection = (
                                detector.feed(part, chunk.text) if chunk.incremental else None
                            )
                            if not chunk.incremental:
                                # Completed output wrapped in deltas starts a
                                # fresh run instead of extending one.
                                detector.reset()
                            if detection is not None:
                                # Keep only the prefix through the confirming
                                # character; the rest of the delta is dropped.
                                kept = chunk.text[: detection.end - detector.consumed]
                                if kept:
                                    yield ModelDelta(
                                        step=steps,
                                        text=kept,
                                        author=author,
                                        part=part,
                                        participant_id=agent_participant_id,
                                    )
                                    accumulator.add(
                                        ReasoningDelta(kept)
                                        if part == "reasoning"
                                        else TextDelta(kept)
                                    )
                                partial_parts, _ = accumulator.partial()
                                interrupted, failed = self._interruption_events(
                                    log=log,
                                    agent=agent,
                                    author=author,
                                    participant_id=agent_participant_id,
                                    turn_id=turn_id,
                                    steps=steps,
                                    started=started,
                                    expected_count=expected_count,
                                    detection=detection,
                                    content=partial_parts,
                                )
                                await chunks.aclose()
                                yield interrupted
                                yield failed
                                return
                            yield ModelDelta(
                                step=steps,
                                text=chunk.text,
                                author=author,
                                part=part,
                                participant_id=agent_participant_id,
                            )
                            accumulator.add(chunk)
                            continue
                        if isinstance(chunk, ToolCallChunk):
                            # A tool call ends the current run: buffered calls
                            # and earlier text never combine across it.
                            detector.reset()
                        accumulator.add(chunk)
                completion = accumulator.completion()
            except BackendError as exc:
                _report(exc)
                yield self._failure(
                    log,
                    TurnFailureReason.BACKEND_ERROR,
                    _failure_detail(exc),
                    error_kind=exc.kind,
                    source=author,
                )
                return
            except StorageError as exc:
                _report(exc)
                yield self._failure(
                    log,
                    TurnFailureReason.STORAGE_ERROR,
                    _failure_detail(exc),
                    source=runtime_author("session-store"),
                )
                return
            except Exception as exc:
                yield self._failure(
                    log, TurnFailureReason.BACKEND_ERROR, _failure_detail(exc), source=author
                )
                return

            duration_ms = self._elapsed_ms(started)
            memory_tools = build_memory_tools(
                completion.model if completion.model is not None else agent.model
            )

            labeled_calls = self._labeled_calls(
                completion.tool_calls,
                skill_loader,
                memory_tools,
                ask_user_tool,
                allowed,
                agent_participant_id,
            )
            assistant_message = AssistantMessage(
                id=self._ids.new_id(),
                content=completion.content,
                tool_calls=labeled_calls,
                author=author,
                participant_id=agent_participant_id,
                turn_id=turn_id,
                generation=GenerationInfo(
                    backend_id=agent.backend_id,
                    model=completion.model,
                    finish_reason=completion.finish_reason,
                    usage=completion.usage,
                    duration_ms=duration_ms,
                ),
            )
            try:
                stored_assistant = await self._append_model_response(
                    session_id,
                    resolved_turn_id,
                    steps,
                    assistant_message,
                    expected_count=expected_count,
                    context_size_bytes=context_size_bytes,
                )
            except SessionConflict as exc:
                yield self._failure(
                    log,
                    TurnFailureReason.SESSION_CONFLICT,
                    _failure_detail(exc),
                    source=runtime_author("session-store"),
                )
                return
            except StorageError as exc:
                _report(exc)
                yield self._failure(
                    log,
                    TurnFailureReason.STORAGE_ERROR,
                    _failure_detail(exc),
                    source=runtime_author("session-store"),
                )
                return
            messages.append(stored_assistant)
            expected_count += 1

            yield ModelResponded(
                step=steps,
                completion=replace(completion, tool_calls=labeled_calls),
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
                if assignment_can_wait is not None and not await assignment_can_wait():
                    system_prompt = retry_prompt
                    pending_calls = ()
                    continue
                yield TurnFinished(message=stored_assistant)
                log.info("turn finished steps={}", steps)
                return

            pending_calls = tuple(completion.tool_calls)

    async def _append_model_response(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        message: AssistantMessage,
        *,
        expected_count: int,
        context_size_bytes: int,
    ) -> Message:
        session = await self._sessions.get(session_id)
        if session.mentions_enabled:
            message = replace(message, needs_user_attention=has_user_mention(message.content))
        if message.participant_id is not None and isinstance(self._sessions, ParticipantStateStore):
            return await self._sessions.append_model_step(
                session_id,
                turn_id,
                step,
                message,
                expected_count=expected_count,
                context_size_bytes=context_size_bytes,
            )
        (stored,) = await self._sessions.append(
            session_id, (message,), expected_count=expected_count
        )
        return stored

    async def _run_native_turn(
        self,
        *,
        log,
        agent: AgentConfig,
        author: Author,
        participant_id: str | None = None,
        session_id: str,
        turn_id: str,
        message_turn_id: str | None,
        prompt: Sequence[Message],
        context_size_bytes: int,
        tool_specs: tuple[ToolSpec, ...],
        skill_loader: LoadSkillTool | None,
        loaded_skills: LoadedSkills,
        memory_tools: ToolRegistry,
        ask_user_tool: AskUserTool | None,
        steps: int,
        started: datetime,
        expected_count: int,
        allowed: Callable[[str], bool] | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Run one native backend call with inline tool execution.

        A native backend surfaces each tool call as a ``ToolCallChunk`` while
        its SDK blocks inside the tool callback. The loop flushes the assistant
        segment carrying the call, executes the call through the loop-owned
        executor (releasing the blocked callback with the result), and persists
        the tool message, so history keeps pre-call text before the call and the
        model receives the real result inline. The initial backend call consumes
        one step and each tool call one further step before execution.
        """

        def _report(exc: BaseException) -> None:
            report_server_error(
                "runtime",
                "turn",
                error=exc,
                backend_id=agent.backend_id,
                session_id=session_id,
                turn_id=turn_id,
            )

        executor = NativeToolExecutor()
        represented_skills = set(loaded_skills.results.values())
        done: Done | None = None
        segment: list[TextPart | ReasoningPart] = []
        detector = self._new_detector()
        try:
            async with aclosing(
                self._stream_completion(
                    CompletionRequest(
                        messages=prompt,
                        tools=tool_specs,
                        conversation_id=session_id,
                        tool_executor=executor,
                        model=agent.model,
                        participant_id=participant_id,
                    ),
                    session_id,
                    turn_id,
                    steps,
                )
            ) as chunks:
                try:
                    async for chunk in chunks:
                        if done is not None:
                            raise BackendError(
                                BackendErrorKind.BAD_RESPONSE,
                                "received a chunk after the final Done",
                            )
                        if isinstance(chunk, Done):
                            done = chunk
                            continue
                        if isinstance(chunk, (TextDelta, ReasoningDelta)):
                            if not chunk.text:
                                continue
                            is_reasoning = isinstance(chunk, ReasoningDelta)
                            part = "reasoning" if is_reasoning else "text"
                            detection = (
                                detector.feed(part, chunk.text) if chunk.incremental else None
                            )
                            if not chunk.incremental:
                                detector.reset()
                            if detection is not None:
                                kept = chunk.text[: detection.end - detector.consumed]
                                if kept:
                                    segment.append(
                                        ReasoningPart(kept) if is_reasoning else TextPart(kept)
                                    )
                                    yield ModelDelta(
                                        step=steps,
                                        text=kept,
                                        author=author,
                                        part=part,
                                        participant_id=participant_id,
                                    )
                                interrupted, failed = self._interruption_events(
                                    log=log,
                                    agent=agent,
                                    author=author,
                                    participant_id=participant_id,
                                    turn_id=message_turn_id,
                                    steps=steps,
                                    started=started,
                                    expected_count=expected_count,
                                    detection=detection,
                                    content=segment,
                                )
                                executor.abort("turn ended")
                                await chunks.aclose()
                                yield interrupted
                                yield failed
                                return
                            segment.append(
                                ReasoningPart(chunk.text) if is_reasoning else TextPart(chunk.text)
                            )
                            yield ModelDelta(
                                step=steps,
                                text=chunk.text,
                                author=author,
                                part=part,
                                participant_id=participant_id,
                            )
                            continue
                        if not isinstance(chunk, ToolCallChunk):
                            raise BackendError(
                                BackendErrorKind.BAD_RESPONSE,
                                f"unexpected chunk type {type(chunk).__name__}",
                            )
                        detector.reset()
                        call = chunk.call
                        try:
                            label_resolved = self._resolve_tool(
                                call, skill_loader, memory_tools, ask_user_tool, allowed
                            )
                        except Exception as exc:
                            label_resolved = exc
                        labeled_call = self._labeled_resolved_call(
                            call, label_resolved, participant_id
                        )
                        assistant = AssistantMessage(
                            id=self._ids.new_id(),
                            content=tuple(segment),
                            tool_calls=(labeled_call,),
                            author=author,
                            participant_id=participant_id,
                            generation=GenerationInfo(backend_id=agent.backend_id),
                            turn_id=message_turn_id,
                        )
                        session = await self._sessions.get(session_id)
                        if session.mentions_enabled:
                            assistant = replace(
                                assistant,
                                needs_user_attention=has_user_mention(assistant.content),
                            )
                        stored = await self._sessions.append(
                            session_id, [assistant], expected_count=expected_count
                        )
                        expected_count += 1
                        segment = []
                        yield ModelResponded(
                            step=steps,
                            completion=Completion(
                                content=assistant.content,
                                tool_calls=(labeled_call,),
                            ),
                            duration_ms=self._elapsed_ms(started),
                            message=stored[0],
                        )
                        if steps >= agent.max_steps:
                            executor.reject(call, f"reached max_steps={agent.max_steps}")
                            executor.abort("turn ended")
                            await chunks.aclose()
                            yield self._failure(
                                log,
                                TurnFailureReason.MAX_STEPS_EXCEEDED,
                                f"reached max_steps={agent.max_steps}",
                                source=author,
                            )
                            return
                        steps += 1
                        try:
                            resolved = self._resolve_tool(
                                call, skill_loader, memory_tools, ask_user_tool, allowed
                            )
                        except Exception as exc:
                            resolved = exc
                        labeled_call = self._labeled_resolved_call(call, resolved, participant_id)
                        reviewed_result = None
                        if not isinstance(resolved, Exception) and isinstance(
                            resolved[0], BoardEditReviewTool
                        ):
                            try:
                                reviewed_result = await self._review_board_edit(
                                    resolved[0],
                                    labeled_call,
                                    resolved[1],
                                    session_id=session_id,
                                    turn_id=turn_id,
                                    participant_id=participant_id,
                                )
                            except (ToolApprovalDenied, ToolArgumentError) as exc:
                                resolved = exc
                        elif (
                            not isinstance(resolved, Exception)
                            and isinstance(resolved[0], BoardRelationReviewTool)
                            and resolved[0].relation_review_required(labeled_call)
                        ):
                            try:
                                reviewed_result = await self._review_board_relation(
                                    resolved[0],
                                    labeled_call,
                                    resolved[1],
                                    session_id=session_id,
                                    turn_id=turn_id,
                                    participant_id=participant_id,
                                )
                            except (ToolApprovalDenied, ToolArgumentError) as exc:
                                resolved = exc
                        elif not isinstance(resolved, Exception) and isinstance(
                            resolved[0], BoardArtifactReviewTool
                        ):
                            try:
                                reviewed_result = await self._review_board_artifact(
                                    resolved[0],
                                    labeled_call,
                                    resolved[1],
                                    session_id=session_id,
                                    turn_id=turn_id,
                                    participant_id=participant_id,
                                )
                            except (ToolApprovalDenied, ToolArgumentError) as exc:
                                resolved = exc
                        elif (
                            self._tool_approval_handler is not None
                            and participant_id is not None
                            and not isinstance(resolved, Exception)
                            and not isinstance(resolved[0], AskUserTool)
                            and resolved[0].spec.requires_approval
                        ):
                            tool, resolved_author = resolved
                            try:
                                approval_id = await self._tool_approval_handler.authorize(
                                    labeled_call,
                                    resolved_author,
                                    session_id=session_id,
                                    turn_id=turn_id,
                                    participant_id=participant_id,
                                    eligible_for_reuse=tool.spec.reusable_approval_eligible,
                                )
                                if approval_id is not None:
                                    labeled_call = replace(labeled_call, approval_id=approval_id)
                                    call = replace(call, approval_id=approval_id)
                                    if not await self._tool_approval_handler.record_call_approval(
                                        session_id, call.id, approval_id
                                    ):
                                        raise StorageError(
                                            "tool call approval attribution could not be stored"
                                        )
                            except ToolApprovalDenied as exc:
                                resolved = exc
                        tool_author = None if isinstance(resolved, Exception) else resolved[1]
                        yield ToolCalled(
                            call=labeled_call,
                            author=author,
                            tool_author=tool_author,
                            participant_id=labeled_call.participant_id,
                        )
                        log.info("tool called name={} call_id={}", call.name, call.id)
                        is_skill_load = (
                            not isinstance(resolved, Exception) and resolved[0] is skill_loader
                        )
                        result = await executor.execute(
                            call,
                            resolved,
                            reviewed_result=reviewed_result,
                            release=not is_skill_load,
                        )
                        tool_message = ToolMessage(
                            id=self._ids.new_id(),
                            content=(TextPart(result.content),),
                            tool_call_id=result.tool_call_id,
                            author=result.author,
                            participant_id=participant_id,
                            turn_id=message_turn_id,
                            loaded_skill_id=(
                                result.loaded_skill_id
                                if is_skill_load
                                and reviewed_result is None
                                and result.tool_call_id == call.id
                                else None
                            ),
                        )
                        stored_tool = await self._sessions.append(
                            session_id, [tool_message], expected_count=expected_count
                        )
                        if is_skill_load:
                            projected_result = result
                            if (skill_id := tool_message.loaded_skill_id) is not None:
                                if skill_id in represented_skills:
                                    projected_result = replace(
                                        result, content=skill_result_marker(skill_id)
                                    )
                                represented_skills.add(skill_id)
                            executor.release_result(call.id, projected_result)
                        expected_count += 1
                        yield ToolReturned(result=result, message=stored_tool[0])
                        log.info("tool returned name={} call_id={}", call.name, call.id)
                        if result.assignment_disposition is not None:
                            executor.abort("assignment disposition received")
                            await chunks.aclose()
                            yield TurnFinished(message=stored_tool[0])
                            return
                finally:
                    # Release callbacks blocked in the SDK worker before the
                    # backend stream is torn down (its cleanup joins that worker).
                    executor.abort("turn ended")
            if done is None:
                raise BackendError(BackendErrorKind.BAD_RESPONSE, "stream ended without Done")
        except BackendError as exc:
            _report(exc)
            yield self._failure(
                log,
                TurnFailureReason.BACKEND_ERROR,
                _failure_detail(exc),
                error_kind=exc.kind,
                source=author,
            )
            return
        except SessionConflict as exc:
            yield self._failure(
                log,
                TurnFailureReason.SESSION_CONFLICT,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return
        except StorageError as exc:
            _report(exc)
            yield self._failure(
                log,
                TurnFailureReason.STORAGE_ERROR,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return
        except Exception as exc:
            yield self._failure(
                log, TurnFailureReason.BACKEND_ERROR, _failure_detail(exc), source=author
            )
            return

        duration_ms = self._elapsed_ms(started)
        final = AssistantMessage(
            id=self._ids.new_id(),
            content=tuple(segment),
            author=author,
            participant_id=participant_id,
            turn_id=message_turn_id,
            generation=GenerationInfo(
                backend_id=agent.backend_id,
                model=done.model,
                finish_reason=done.finish_reason,
                usage=done.usage,
                duration_ms=duration_ms,
            ),
        )
        try:
            stored_final = await self._append_model_response(
                session_id,
                turn_id,
                steps,
                final,
                expected_count=expected_count,
                context_size_bytes=context_size_bytes,
            )
        except SessionConflict as exc:
            yield self._failure(
                log,
                TurnFailureReason.SESSION_CONFLICT,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return
        except StorageError as exc:
            _report(exc)
            yield self._failure(
                log,
                TurnFailureReason.STORAGE_ERROR,
                _failure_detail(exc),
                source=runtime_author("session-store"),
            )
            return
        yield ModelResponded(
            step=steps,
            completion=Completion(
                content=final.content,
                finish_reason=done.finish_reason,
                usage=done.usage,
                model=done.model,
            ),
            duration_ms=duration_ms,
            message=stored_final,
        )
        yield TurnFinished(message=stored_final)
        log.info("turn finished steps={}", steps)

    async def _review_board_edit(
        self,
        tool: BoardEditReviewTool,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str | None,
    ) -> ToolResult:
        handler = self._tool_approval_handler
        if participant_id is None or not isinstance(handler, BoardEditApprovalHandler):
            raise ToolArgumentError("This board edit requires an interactive user approval.")
        preview = await tool.prepare_board_edit(call, self._ids.new_id())
        receipt = await handler.approve_board_edit(
            call,
            tool_author,
            session_id=session_id,
            turn_id=turn_id,
            participant_id=participant_id,
            workspace_id=tool.workspace_id,
            preview=preview,
        )
        if receipt.tool_call_id != call.id:
            raise StorageError("board edit receipt does not match the current tool call")
        payload = asdict(receipt.card)
        if isinstance(self._sessions, TaskSessionLinkStore):
            links = await board_tool_session_references(self._sessions, [receipt.card.id])
            payload["linked_sessions"] = links[receipt.card.id]
        return ToolResult(call.id, json.dumps(payload, ensure_ascii=False), tool_author)

    async def _review_board_artifact(
        self,
        tool: BoardArtifactReviewTool,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str | None,
    ) -> ToolResult:
        handler = self._tool_approval_handler
        if participant_id is None or not isinstance(handler, BoardArtifactApprovalHandler):
            raise ToolArgumentError("Removing an input requires an interactive user approval.")
        preview = await tool.prepare_artifact_removal(call, self._ids.new_id())
        await handler.approve_board_artifact(
            call,
            tool_author,
            session_id=session_id,
            turn_id=turn_id,
            participant_id=participant_id,
            preview=preview,
        )
        return ToolResult(
            call.id, json.dumps({"artifact_id": preview.link.id, "outcome": "applied"}), tool_author
        )

    async def _review_board_relation(
        self,
        tool: BoardRelationReviewTool,
        call: ToolCall,
        tool_author: Author,
        *,
        session_id: str,
        turn_id: str,
        participant_id: str | None,
    ) -> ToolResult:
        handler = self._tool_approval_handler
        if participant_id is None or not isinstance(handler, BoardRelationApprovalHandler):
            raise ToolArgumentError("This relation change requires an interactive user approval.")
        try:
            review = await tool.prepare_relation_review(call, self._ids.new_id())
        except BoardDependencyCycle as exc:
            payload = {
                "code": "board_dependency_cycle",
                "cycle": [{"id": step.id, "title": step.title} for step in exc.cycle],
            }
            return ToolResult(call.id, json.dumps(payload, ensure_ascii=False), tool_author)
        resolution = await handler.approve_board_relation(
            call,
            tool_author,
            session_id=session_id,
            turn_id=turn_id,
            participant_id=participant_id,
            workspace_id=tool.workspace_id,
            review=review,
        )
        payload = asdict(resolution.preview)
        payload["outcome"] = resolution.outcome.value
        if resolution.outcome is RelationOutcome.STALE:
            if resolution.cycle:
                return ToolResult(
                    call.id,
                    json.dumps(
                        {
                            "code": "board_dependency_cycle",
                            "cycle": [
                                {"id": step.id, "title": step.title} for step in resolution.cycle
                            ],
                        },
                        ensure_ascii=False,
                    ),
                    tool_author,
                )
            raise ToolApprovalDenied("The relation changed. Read the board again.")
        return ToolResult(call.id, json.dumps(payload, ensure_ascii=False), tool_author)

    def _resolve_tool(
        self,
        call: ToolCall,
        skill_loader: LoadSkillTool | None,
        memory_tools: ToolRegistry,
        ask_user_tool: AskUserTool | None,
        allowed: Callable[[str], bool] | None = None,
    ) -> tuple[Tool, Author] | ToolNotFound:
        # Dispatch gate: a stored capability ceiling rejects anything it does
        # not name, so a tool that slipped into a shared registry or a resumed
        # turn can never run for a restricted agent.
        if allowed is not None and not allowed(call.name):
            return ToolNotFound(
                f"tool is not permitted: {call.name}",
                explanation="The requested tool is not permitted for this agent.",
            )
        if call.name == LoadSkillTool.spec.name and skill_loader is not None:
            return skill_loader, LOAD_SKILL_AUTHOR
        # Dispatch gate: ask_user resolves only to the turn-scoped tool. A call
        # outside the eligibility conditions fails immediately without waiting
        # and never falls through to the shared registry.
        if call.name == ASK_USER_TOOL_NAME:
            if ask_user_tool is not None:
                return ask_user_tool, ASK_USER_AUTHOR
            return ToolNotFound(
                f"tool is unavailable: {ASK_USER_TOOL_NAME}",
                explanation="The ask_user tool is unavailable in this turn.",
            )
        registry = memory_tools if call.name in MemoryToolName else self._tools
        try:
            return registry.get(call.name), registry.author_for(call.name)
        except ToolNotFound as exc:
            return exc

    def _build_prompt(
        self,
        system_prompt: str,
        digest: str,
        history: Sequence[Message],
    ) -> tuple[Message, ...]:
        messages: list[Message] = []
        if system_prompt:
            messages.append(
                SystemMessage(
                    id=self._ids.new_id(),
                    content=(TextPart(system_prompt),),
                )
            )
        if digest:
            messages.append(
                MemoryPromptMessage(
                    id=self._ids.new_id(),
                    content=(TextPart(digest),),
                )
            )
        return (*messages, *history)

    def _elapsed_ms(self, started: datetime) -> int:
        finished = self._clock.now()
        return int((finished - started).total_seconds() * 1000)

    def _failure(
        self,
        log,
        reason: TurnFailureReason,
        detail: str,
        error_kind: BackendErrorKind | None = None,
        *,
        source: Author | None = None,
    ) -> TurnFailed:
        log.debug("turn failure detail={}", detail)
        log.info(
            "turn failed reason={} error_kind={}",
            reason.value,
            error_kind.value if error_kind else None,
        )
        return TurnFailed(reason=reason, detail=detail, error_kind=error_kind, source=source)

    def _interruption_events(
        self,
        *,
        log,
        agent: AgentConfig,
        author: Author,
        participant_id: str | None = None,
        turn_id: str | None = None,
        steps: int,
        started: datetime,
        expected_count: int,
        detection: RepetitionDetection,
        content: Sequence[TextPart | ReasoningPart],
    ) -> tuple[ModelInterrupted, TurnFailed]:
        """Build the interruption result and the single terminal failure.

        The partial message is not appended: the consumer persists it at the
        guarded ``expected_count`` position, so a runtime can commit it
        together with the turn outcome. The sample stays out of logs and out
        of the failure detail.
        """
        message = AssistantMessage(
            id=self._ids.new_id(),
            content=tuple(content),
            author=author,
            participant_id=participant_id,
            turn_id=turn_id,
            generation=GenerationInfo(
                backend_id=agent.backend_id,
                finish_reason="interrupted",
                duration_ms=self._elapsed_ms(started),
                interruption=Interruption(
                    kind="repetition_detected",
                    part=detection.part,
                    sample=detection.sample,
                    turn_id=turn_id,
                ),
            ),
        )
        detail = (
            f"stopped after {self._repetition_repeat_count} consecutive copies of a "
            f"{detection.unit_length}-character fragment"
        )
        log.info(
            "generation interrupted reason=repetition_detected step={} part={} unit_length={}",
            steps,
            detection.part,
            detection.unit_length,
        )
        return (
            ModelInterrupted(step=steps, message=message, expected_count=expected_count),
            self._failure(log, TurnFailureReason.REPETITION_DETECTED, detail, source=author),
        )
