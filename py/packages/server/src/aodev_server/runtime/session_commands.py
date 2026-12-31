"""Command-aware session input for trusted harness adapters."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from aodev_core.authors import HUMAN_KIND
from aodev_core.command_history import (
    CommandEvent,
    CommandHistoryStore,
    CommandInvocation,
    CommandResult,
)
from aodev_core.compaction import DEFAULT_SUMMARY_BUDGET_BYTES, CompactionService
from aodev_core.domain import (
    Author,
    CommandDisplay,
    CommandProvenance,
    CommandSource,
    MemoryMode,
    MemoryQuery,
    MemoryRecord,
    Page,
    Session,
    Skill,
    Turn,
)
from aodev_core.error_reporting import report_server_error, server_error_context
from aodev_core.errors import SessionNotFound, StorageError
from aodev_core.memory import MemoryService, resolve_session_memory_context
from aodev_core.protocols import Clock, IdGenerator, SessionStore

from aodev_server.command_templates import (
    CommandTemplate,
    command_argument_hint,
    expand_command_template,
)
from aodev_server.runtime.command_workers import CommandWorkers

_SEARCH_LIMIT = 20
_SEARCH_EXCERPT_BYTES = 1024
_MEMORY_RESOURCE = "memory"


@dataclass(frozen=True, slots=True)
class CommandInfo:
    name: str
    kind: Literal["system", "template"]
    origin: CommandSource
    description: str = ""
    argument_hint: str | None = None

    def catalog_entry(self) -> dict[str, str | None]:
        return {
            "name": self.name,
            "description": self.description,
            "kind": self.kind,
            "argument_hint": self.argument_hint,
            "source": self.origin,
        }


@dataclass(frozen=True, slots=True)
class CommandInput:
    name: str
    arguments: str = ""
    command_line: str | None = None


@dataclass(frozen=True, slots=True)
class PreparedCommand:
    info: CommandInfo
    arguments: str
    expanded_text: str | None = None
    display: CommandDisplay | None = None


@dataclass(frozen=True, slots=True)
class AcceptedCommand:
    invocation_id: str
    command: CommandInfo
    turn: Turn | None = None


_SYSTEM_COMMANDS = {
    "compact": CommandInfo("compact", "system", "system", "Reduce the active session context."),
    "help": CommandInfo("help", "system", "system", "List commands available in this session."),
    "search": CommandInfo("search", "system", "system", "Search available data.", "<query>"),
}


class UnknownCommand(ValueError):
    """A submitted name has no effective command in the session."""


type SessionAccess = Callable[[Author, Session], Awaitable[bool]]
type ResourceAccess = Callable[[Author, Session, str], Awaitable[bool]]
type ResolveTemplates = Callable[[Session], Awaitable[Mapping[str, CommandTemplate]]]
type StartTextTurn = Callable[[Session, Author, str, CommandProvenance | None], Awaitable[Turn]]


def classify_session_input(text: str) -> str | CommandInput:
    if text.startswith("//"):
        return text[1:]
    if text.startswith("/") and len(text) > 1 and not text[1].isspace():
        name, *arguments = text[1:].split(maxsplit=1)
        return CommandInput(name, arguments[0] if arguments else "", text)
    return text


def _template_info(template: CommandTemplate) -> CommandInfo:
    return CommandInfo(
        template.name,
        "template",
        template.origin,
        template.description,
        command_argument_hint(template.body),
    )


class SessionCommands:
    def __init__(
        self,
        store: SessionStore,
        can_access_session: SessionAccess,
        resolve_templates: ResolveTemplates,
        start_text_turn: StartTextTurn,
        *,
        clock: Clock,
        ids: IdGenerator,
        workspace_id: str | None,
        memory: MemoryService | None,
        can_read_resource: ResourceAccess | None = None,
        workers: CommandWorkers | None = None,
        settle_memory_saves: Callable[[str], Awaitable[None]] | None = None,
        compaction_summary_budget_bytes: int = DEFAULT_SUMMARY_BUDGET_BYTES,
        resolve_compaction_skills: Callable[[Session, str | None], Awaitable[tuple[Skill, ...]]]
        | None = None,
    ) -> None:
        self._store = store
        self._can_access_session = can_access_session
        self._resolve_templates = resolve_templates
        self._start_text_turn = start_text_turn
        self._clock = clock
        self._ids = ids
        self._workspace_id = workspace_id
        self._memory = memory
        self._can_read_resource = can_read_resource
        self._workers = workers
        self._compaction = CompactionService(
            store,
            memory,
            clock,
            ids,
            summary_budget_bytes=compaction_summary_budget_bytes,
            settle_memory_saves=settle_memory_saves,
            resolve_skills=resolve_compaction_skills,
        )

    async def _authorized_session(self, session_id: str, actor: Author) -> Session:
        session = await self._store.get(session_id)
        if not await self._can_access_session(actor, session):
            raise SessionNotFound(session_id)
        return session

    async def catalog(
        self, session_id: str, actor: Author, *, available_only: bool = False
    ) -> tuple[CommandInfo, ...]:
        session = await self._authorized_session(session_id, actor)
        return await self._catalog(session, actor if available_only else None)

    async def _catalog(
        self, session: Session, viewer: Author | None = None
    ) -> tuple[CommandInfo, ...]:
        templates = await self._resolve_templates(session)
        entries = [_template_info(item) for item in templates.values()]
        system = list(_SYSTEM_COMMANDS.values())
        if viewer is not None and not await self._resource_allowed(
            viewer, session, _MEMORY_RESOURCE
        ):
            system.remove(_SYSTEM_COMMANDS["search"])
        return tuple(sorted((*system, *entries), key=lambda entry: entry.name))

    async def submit(self, session_id: str, actor: Author, text: str) -> Turn | CommandEvent:
        session = await self._authorized_session(session_id, actor)
        submission = classify_session_input(text)
        if isinstance(submission, CommandInput):
            return await self._invoke(session, actor, submission)
        return await self._start_text_turn(session, actor, submission, None)

    async def invoke(
        self, session_id: str, actor: Author, name: str, arguments: str = ""
    ) -> Turn | CommandEvent:
        session = await self._authorized_session(session_id, actor)
        return await self._invoke(session, actor, CommandInput(name, arguments))

    async def admit(self, session_id: str, actor: Author, command: CommandInput) -> AcceptedCommand:
        session = await self._authorized_session(session_id, actor)
        if command.name == "search" and not await self._resource_allowed(
            actor, session, _MEMORY_RESOURCE
        ):
            raise UnknownCommand("Command is unknown or unavailable. Use the command catalog.")
        prepared = await self._prepare(session, command)
        if prepared.expanded_text is not None:
            origin, turn = await self._start_template(session, actor, prepared)
            return AcceptedCommand(origin.invocation_id, prepared.info, turn)
        if self._workers is None:
            raise StorageError("Detached command execution is unavailable.")
        invocation = CommandInvocation(
            self._ids.new_id(),
            session.id,
            command.name,
            "system",
            self._clock.now().isoformat(),
            status="running",
            participant_id=(
                session.user_participant.id
                if actor.kind == HUMAN_KIND and session.user_participant is not None
                else None
            ),
        )

        async def execute() -> CommandResult | CommandEvent:
            current = await self._authorized_session(session_id, actor)
            return await self._system_result(
                current, actor, prepared.info.name, prepared.arguments, invocation=invocation
            )

        await self._workers.submit(invocation, execute)
        return AcceptedCommand(invocation.id, prepared.info)

    async def _invoke(
        self, session: Session, actor: Author, command: CommandInput
    ) -> Turn | CommandEvent:
        prepared = await self._prepare(session, command)
        if prepared.expanded_text is None:
            return await self._run_system_command(
                session, actor, prepared.info.name, prepared.arguments
            )
        _, turn = await self._start_template(session, actor, prepared)
        return turn

    async def _prepare(self, session: Session, command: CommandInput) -> PreparedCommand:
        name, arguments = command.name, command.arguments
        if name in _SYSTEM_COMMANDS:
            hint = _SYSTEM_COMMANDS[name].argument_hint
            if bool(arguments.strip()) != (hint is not None):
                usage = f"/{name} {hint}" if hint else f"/{name}"
                raise ValueError(f"Usage: {usage}")
            return PreparedCommand(_SYSTEM_COMMANDS[name], arguments)
        templates = await self._resolve_templates(session)
        template = templates.get(name)
        if template is None:
            raise UnknownCommand(f"Unknown command {name!r}. Use /help to list available commands.")
        command_line = command.command_line
        if command_line is None:
            command_line = f"/{name} {arguments}" if arguments else f"/{name}"
        expanded_text, display = expand_command_template(
            template.body, arguments, command_line=command_line
        )
        return PreparedCommand(_template_info(template), arguments, expanded_text, display)

    async def _start_template(
        self, session: Session, actor: Author, prepared: PreparedCommand
    ) -> tuple[CommandProvenance, Turn]:
        assert prepared.expanded_text is not None
        origin = CommandProvenance(
            self._ids.new_id(), prepared.info.name, prepared.info.origin, prepared.display
        )
        admission = asyncio.create_task(
            self._start_text_turn(session, actor, prepared.expanded_text, origin)
        )
        try:
            return origin, await asyncio.shield(admission)
        except asyncio.CancelledError:
            await asyncio.gather(admission, return_exceptions=True)
            raise

    async def _run_system_command(
        self, session: Session, actor: Author, name: str, arguments: str
    ) -> CommandEvent:
        history = self._history_store()
        result = await self._system_result(session, actor, name, arguments)
        if isinstance(result, CommandEvent):
            # A compaction publishes its success event atomically with the new
            # checkpoint, so the adapter must not append a second copy.
            return result
        event = CommandEvent(
            self._ids.new_id(), session.id, name, self._clock.now().isoformat(), result
        )
        await history.append_command_event(event)
        return event

    async def _system_result(
        self,
        session: Session,
        actor: Author,
        name: str,
        arguments: str,
        *,
        invocation: CommandInvocation | None = None,
    ) -> CommandResult | CommandEvent:
        match name:
            case "help":
                commands = await self._catalog(session, actor if invocation is not None else None)
                return CommandResult(
                    "ok",
                    "Commands available in this session.",
                    {
                        "commands": [
                            asdict(command) if invocation is None else command.catalog_entry()
                            for command in commands
                        ]
                    },
                )
            case "search":
                return await self._search(session, actor, arguments)
            case "compact":
                return await self._compaction.compact(
                    session.id,
                    user_id=actor.id,
                    workspace_id=self._workspace_id,
                    invocation=invocation,
                )
            case _:
                raise UnknownCommand(f"Unknown system command {name!r}.")

    async def _search(self, session: Session, actor: Author, query: str) -> CommandResult:
        if not await self._resource_allowed(actor, session, _MEMORY_RESOURCE):
            return CommandResult("forbidden", "Search requires access to memory.")
        if self._memory is None:
            return CommandResult("unavailable", "Memory search is unavailable.")
        with server_error_context(session_id=session.id):
            try:
                context = await resolve_session_memory_context(
                    self._store,
                    session,
                    self._workspace_id,
                    session.agent.id if session.agent is not None else session.agent_id,
                    actor.id,
                )
                records = await self._memory.search(
                    query, _SEARCH_LIMIT, query=MemoryQuery(context, MemoryMode.all)
                )
            except StorageError as error:
                report_server_error("runtime", "command_search", error=error)
                return CommandResult("failed", "Memory search failed.", resource=_MEMORY_RESOURCE)

        hits = [
            _memory_hit(record) for record in records[:_SEARCH_LIMIT] if record.deleted_at is None
        ]
        if not hits:
            return CommandResult(
                "empty", "No matches found.", {"hits": []}, resource=_MEMORY_RESOURCE
            )
        return CommandResult("ok", "Search results.", {"hits": hits}, resource=_MEMORY_RESOURCE)

    async def history(
        self, session_id: str, actor: Author, *, limit: int = 50, cursor: str | None = None
    ) -> Page[CommandEvent]:
        session = await self._authorized_session(session_id, actor)
        if not 1 <= limit <= 200:
            raise ValueError("Command history limit must be between 1 and 200.")
        page = await self._history_store().list_command_events(session_id, limit, cursor)
        events = []
        for event in page.items:
            resource = event.result.resource
            if resource is not None and not await self._resource_allowed(actor, session, resource):
                event = replace(
                    event, result=CommandResult("forbidden", "Command result is unavailable.")
                )
            events.append(event)
        return Page(tuple(events), page.cursor)

    async def invocations(
        self, session_id: str, actor: Author, *, limit: int = 50, cursor: str | None = None
    ) -> Page[CommandInvocation]:
        session = await self._authorized_session(session_id, actor)
        if not 1 <= limit <= 200:
            raise ValueError("Command invocation limit must be between 1 and 200.")
        page = await self._history_store().list_command_invocations(session_id, limit, cursor)
        items = []
        for invocation in page.items:
            resource = invocation.result.resource if invocation.result is not None else None
            if resource is not None and not await self._resource_allowed(actor, session, resource):
                result = CommandResult("forbidden", "Command result is unavailable.")
                invocation = replace(invocation, status="failed", result=result)
            items.append(invocation)
        return Page(tuple(items), page.cursor)

    async def _resource_allowed(self, actor: Author, session: Session, resource: str) -> bool:
        return self._can_read_resource is not None and await self._can_read_resource(
            actor, session, resource
        )

    def _history_store(self) -> CommandHistoryStore:
        if not isinstance(self._store, CommandHistoryStore):
            raise StorageError("Command history is unavailable.")
        return self._store


def _memory_hit(record: MemoryRecord) -> dict[str, Any]:
    text = record.text.encode("utf-8")
    excerpt = text[:_SEARCH_EXCERPT_BYTES].decode("utf-8", errors="ignore")
    return {
        "source": _MEMORY_RESOURCE,
        "id": record.id,
        "scope": {"kind": record.scope.kind.value, "binding_id": record.scope.binding_id},
        "text": excerpt,
        "truncated": len(text) > _SEARCH_EXCERPT_BYTES,
    }
