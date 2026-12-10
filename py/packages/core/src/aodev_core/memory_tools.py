"""Context-bound tools for durable agent memory."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aodev_core.domain import (
    MemoryAudience,
    MemoryContext,
    MemoryMode,
    MemoryOrigin,
    MemoryQuery,
    MemoryScopeKind,
    MemoryToolName,
    Session,
    ToolCall,
    ToolMode,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import (
    MemoryNotFound,
    MemoryReadOnly,
    StorageError,
    ToolArgumentError,
    ToolExecutionError,
)
from aodev_core.memory import MEMORY_RECALL_LIMIT, MemoryService, MemoryWriteContext, render_memory
from aodev_core.tools import ToolRegistry

MEMORY_SKILL_NAME = "using-memory"
MEMORY_TOOL_GUIDANCE = (
    "Use durable memory for decisions and their reasons, user preferences and agreements, "
    "project facts unavailable from the repository, pitfalls, and the durable status of "
    "unfinished work. Exclude information available in code or docs, transcripts, secrets, "
    "and temporary task state."
)
_ENTRY_ID = {"type": "string", "minLength": 1, "description": "Opaque memory entry ID."}
_TEXT = {"type": "string", "description": "Text of the durable memory entry."}


def _spec(
    name: MemoryToolName,
    description: str,
    properties: dict[str, Any],
    *required: str,
) -> ToolSpec:
    return ToolSpec(
        name=name.value,
        description=f"{description} {MEMORY_TOOL_GUIDANCE}",
        parameters={
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
    )


_SPECS = {
    MemoryToolName.search: _spec(
        MemoryToolName.search,
        "Search live memory by plain text. Returns up to three entries. "
        "Defaults to relevant memory. Use all to widen this search. "
        "Set audience to user, developer or all to search built-in documentation instead.",
        {
            "query": {"type": "string"},
            "mode": {"type": "string", "enum": list(MemoryMode)},
            "audience": {"type": "string", "enum": ["user", "developer", "all"]},
        },
        "query",
    ),
    MemoryToolName.read: _spec(
        MemoryToolName.read,
        "Read one live stored memory entry or built-in documentation chunk by ID.",
        {"entry_id": _ENTRY_ID},
        "entry_id",
    ),
    MemoryToolName.add: _spec(
        MemoryToolName.add,
        "Save a durable fact or return an exact active duplicate in the same scope. "
        "The default scope is the session's project, or system for a projectless session.",
        {"text": _TEXT, "scope": {"type": "string", "enum": list(MemoryScopeKind)}},
        "text",
    ),
    MemoryToolName.update: _spec(
        MemoryToolName.update,
        "Replace the text of one live, relevant memory entry by ID.",
        {"entry_id": _ENTRY_ID, "text": _TEXT},
        "entry_id",
        "text",
    ),
    MemoryToolName.delete: _spec(
        MemoryToolName.delete,
        "Mark one relevant memory entry deleted by ID.",
        {"entry_id": _ENTRY_ID},
        "entry_id",
    ),
}


def memory_tools_available(
    selected: tuple[str, ...], service: MemoryService | None, mode: ToolMode
) -> bool:
    return bool(
        selected
        and service is not None
        and service.supports_agent_tools
        and mode is not ToolMode.none
    )


def session_memory_tools(
    selected: tuple[str, ...],
    service: MemoryService | None,
    session: Session,
    context: MemoryContext,
    mode: ToolMode,
) -> ToolRegistry:
    if service is None or not memory_tools_available(selected, service, mode):
        return ToolRegistry()
    return ToolRegistry(
        MemoryTool(MemoryToolName(name), service, session, context) for name in selected
    )


@dataclass(frozen=True, slots=True)
class MemoryToolResult(ToolResult):
    duplicate: bool = False


class MemoryTool:
    """Invoke a built-in operation with the turn's captured memory context."""

    def __init__(
        self,
        name: MemoryToolName,
        service: MemoryService,
        session: Session,
        context: MemoryContext,
    ) -> None:
        self.spec = _SPECS[name]
        self._name = name
        self._service = service
        self._context = context
        self._write_context = MemoryWriteContext(
            session=session,
            workspace_id=context.workspace_id,
            user_id=context.user_id,
            agent_id=context.agent_id,
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        args = call.arguments
        properties = self.spec.parameters["properties"]
        if not isinstance(args, Mapping) or not args.keys() <= properties.keys():
            raise ToolArgumentError("unexpected memory tool arguments")
        for key in self.spec.parameters["required"]:
            if key not in args:
                raise ToolArgumentError(f"missing memory tool argument: {key}")
        for key, value in args.items():
            field = properties[key]
            if (
                not isinstance(value, str)
                or ("enum" in field and value not in field["enum"])
                or (field.get("minLength") and not value)
            ):
                if "enum" in field:
                    choices = ", ".join(field["enum"])
                    raise ToolArgumentError(
                        f"{key} must be one of: {choices}.",
                        detail=f"invalid memory tool argument: {key}",
                    )
                required_form = "nonempty text" if field.get("minLength") else "text"
                raise ToolArgumentError(
                    f"{key} must be {required_form}.", detail=f"invalid memory tool argument: {key}"
                )
        try:
            content, duplicate = await self._execute(args)
        except MemoryNotFound:
            raise ToolArgumentError("memory entry not found") from None
        except MemoryReadOnly:
            raise ToolArgumentError("built-in documentation is read-only.") from None
        except StorageError:
            raise ToolExecutionError(
                "The memory store could not complete the operation.",
                detail="storage error: memory operation failed",
            ) from None
        return MemoryToolResult(tool_call_id=call.id, content=content, duplicate=duplicate)

    async def _execute(self, args: Mapping[str, Any]) -> tuple[str, bool]:
        match self._name:
            case MemoryToolName.search:
                mode = MemoryMode(args.get("mode", MemoryMode.relevant))
                query = MemoryQuery(self._context, mode)
                if "audience" in args:
                    audience = (
                        None if args["audience"] == "all" else MemoryAudience(args["audience"])
                    )
                    query = MemoryQuery(
                        context=self._context,
                        mode=mode,
                        origin=MemoryOrigin.built_in,
                        audience=audience,
                    )
                records = await self._service.search(
                    args["query"], MEMORY_RECALL_LIMIT, query=query
                )
                return render_memory(records), False
            case MemoryToolName.read:
                record = await self._service.get(args["entry_id"], query=MemoryQuery(self._context))
                return render_memory((record,)), False
            case MemoryToolName.add:
                scope = MemoryScopeKind(args["scope"]) if "scope" in args else None
                result = await self._service.add(
                    args["text"], context=self._write_context, scope_kind=scope
                )
                status = (
                    "Memory entry created." if result.created else "Memory entry already exists."
                )
                notice = _redaction_notice(result.redacted_kinds)
                return f"{status}{notice}\n{render_memory((result.record,))}", not result.created
            case MemoryToolName.update:
                result = await self._service.update(
                    args["entry_id"], text=args["text"], context=self._context
                )
                notice = _redaction_notice(result.redacted_kinds)
                return (
                    f"{notice.lstrip()}\n{render_memory((result.record,))}"
                    if notice
                    else render_memory((result.record,)),
                    False,
                )
            case MemoryToolName.delete:
                await self._service.delete(args["entry_id"], context=self._context)
                return "Memory entry marked deleted.", False


def _redaction_notice(kinds: tuple[str, ...]) -> str:
    if not kinds:
        return ""
    return (
        f"\nMemory text was redacted ({', '.join(kinds)}). "
        "Use the returned entry and do not resubmit the original text."
    )
