"""Command-aware session input for trusted harness adapters."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from aodev_core.command_history import CommandEvent, CommandHistoryStore, CommandResult
from aodev_core.compaction import DEFAULT_SUMMARY_BUDGET_BYTES, CompactionService
from aodev_core.domain import Author, MemoryMode, MemoryQuery, MemoryRecord, Page, Session, Turn
from aodev_core.error_reporting import report_server_error, server_error_context
from aodev_core.errors import SessionNotFound, StorageError
from aodev_core.memory import MemoryService, resolve_session_memory_context
from aodev_core.protocols import Clock, IdGenerator, SessionStore

from aodev_server.command_templates import CommandTemplate, expand_command_template

_SEARCH_LIMIT = 20
_SEARCH_EXCERPT_BYTES = 1024
_MEMORY_RESOURCE = "memory"


@dataclass(frozen=True, slots=True)
class CommandInfo:
    name: str
    kind: Literal["system", "template"]
    origin: Literal["system", "built-in", "global", "workspace", "project"]
    description: str = ""


_SYSTEM_COMMANDS = {
    "compact": CommandInfo("compact", "system", "system", "Reduce the active session context."),
    "help": CommandInfo("help", "system", "system", "List commands available in this session."),
    "search": CommandInfo("search", "system", "system", "Search available data."),
}


class UnknownCommand(ValueError):
    """A submitted name has no effective command in the session."""


type SessionAccess = Callable[[Author, Session], Awaitable[bool]]
type ResourceAccess = Callable[[Author, Session, str], Awaitable[bool]]
type ResolveTemplates = Callable[[Session], Awaitable[Mapping[str, CommandTemplate]]]
type StartTextTurn = Callable[[Session, Author, str], Awaitable[Turn]]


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
        settle_memory_saves: Callable[[str], Awaitable[None]] | None = None,
        compaction_summary_budget_bytes: int = DEFAULT_SUMMARY_BUDGET_BYTES,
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
        self._compaction = CompactionService(
            store,
            memory,
            clock,
            ids,
            summary_budget_bytes=compaction_summary_budget_bytes,
            settle_memory_saves=settle_memory_saves,
        )

    async def _authorized_session(self, session_id: str, actor: Author) -> Session:
        session = await self._store.get(session_id)
        if not await self._can_access_session(actor, session):
            raise SessionNotFound(session_id)
        return session

    async def catalog(self, session_id: str, actor: Author) -> tuple[CommandInfo, ...]:
        session = await self._authorized_session(session_id, actor)
        return await self._catalog(session)

    async def _catalog(self, session: Session) -> tuple[CommandInfo, ...]:
        templates = await self._resolve_templates(session)
        entries = [
            CommandInfo(item.name, "template", item.origin, item.description)
            for item in templates.values()
        ]
        return tuple(sorted((*_SYSTEM_COMMANDS.values(), *entries), key=lambda entry: entry.name))

    async def submit(self, session_id: str, actor: Author, text: str) -> Turn | CommandEvent:
        session = await self._authorized_session(session_id, actor)
        if text.startswith("//"):
            text = text[1:]
        elif text.startswith("/") and len(text) > 1 and not text[1].isspace():
            parts = text[1:].split(maxsplit=1)
            name = parts[0]
            arguments = parts[1] if len(parts) == 2 else ""
            return await self._invoke(session, actor, name, arguments)
        return await self._start_text_turn(session, actor, text)

    async def invoke(
        self, session_id: str, actor: Author, name: str, arguments: str = ""
    ) -> Turn | CommandEvent:
        session = await self._authorized_session(session_id, actor)
        return await self._invoke(session, actor, name, arguments)

    async def _invoke(
        self, session: Session, actor: Author, name: str, arguments: str
    ) -> Turn | CommandEvent:
        if name in _SYSTEM_COMMANDS:
            return await self._run_system_command(session, actor, name, arguments)
        templates = await self._resolve_templates(session)
        template = templates.get(name)
        if template is None:
            raise UnknownCommand(f"Unknown command {name!r}. Use /help to list available commands.")
        prompt = expand_command_template(template.body, arguments)
        return await self._start_text_turn(session, actor, prompt)

    async def _run_system_command(
        self, session: Session, actor: Author, name: str, arguments: str
    ) -> CommandEvent:
        history = self._history_store()
        match name:
            case "help":
                if arguments.strip():
                    raise ValueError("Usage: /help")
                commands = await self._catalog(session)
                result = CommandResult(
                    "ok",
                    "Commands available in this session.",
                    {"commands": [asdict(command) for command in commands]},
                )
            case "search":
                if not arguments.strip():
                    raise ValueError("Usage: /search <query>")
                result = await self._search(session, actor, arguments)
            case "compact":
                if arguments.strip():
                    raise ValueError("Usage: /compact")
                result = await self._compaction.compact(
                    session.id,
                    user_id=actor.id,
                    workspace_id=self._workspace_id,
                )
            case _:
                raise UnknownCommand(f"Unknown system command {name!r}.")
        if isinstance(result, CommandEvent):
            # A compaction publishes its success event atomically with the new
            # checkpoint, so the adapter must not append a second copy.
            return result
        event = CommandEvent(
            self._ids.new_id(), session.id, name, self._clock.now().isoformat(), result
        )
        await history.append_command_event(event)
        return event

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
