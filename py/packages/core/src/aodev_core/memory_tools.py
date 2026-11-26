"""Context-bound tools for durable agent memory."""

from collections.abc import Mapping
from typing import Any

from aodev_core.domain import (
    MemoryContext,
    MemoryMode,
    MemoryQuery,
    MemoryScopeKind,
    MemoryToolName,
    Session,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from aodev_core.errors import MemoryNotFound, StorageError
from aodev_core.memory import MEMORY_RECALL_LIMIT, MemoryService, MemoryWriteContext, render_memory

_GUIDANCE = (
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
        description=f"{description} {_GUIDANCE}",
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
        "Defaults to relevant memory. Use all to widen this search.",
        {"query": {"type": "string"}, "mode": {"type": "string", "enum": list(MemoryMode)}},
        "query",
    ),
    MemoryToolName.read: _spec(
        MemoryToolName.read,
        "Read one live, relevant memory entry by ID.",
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
            raise ValueError("unexpected memory tool arguments")
        for key in self.spec.parameters["required"]:
            if key not in args:
                raise ValueError(f"missing memory tool argument: {key}")
        for key, value in args.items():
            field = properties[key]
            if (
                not isinstance(value, str)
                or ("enum" in field and value not in field["enum"])
                or (field.get("minLength") and not value)
            ):
                raise ValueError(f"invalid memory tool argument: {key}")
        try:
            content = await self._execute(args)
        except MemoryNotFound:
            raise ValueError("memory entry not found") from None
        except StorageError:
            raise StorageError("memory operation failed") from None
        return ToolResult(tool_call_id=call.id, content=content)

    async def _execute(self, args: Mapping[str, Any]) -> str:
        match self._name:
            case MemoryToolName.search:
                mode = MemoryMode(args.get("mode", MemoryMode.relevant))
                records = await self._service.search(
                    args["query"], MEMORY_RECALL_LIMIT, query=MemoryQuery(self._context, mode)
                )
                return render_memory(records)
            case MemoryToolName.read:
                record = await self._service.get(args["entry_id"], query=MemoryQuery(self._context))
                return render_memory((record,))
            case MemoryToolName.add:
                scope = MemoryScopeKind(args["scope"]) if "scope" in args else None
                result = await self._service.add(
                    args["text"], context=self._write_context, scope_kind=scope
                )
                status = (
                    "Memory entry created." if result.created else "Memory entry already exists."
                )
                return f"{status}\n{render_memory((result.record,))}"
            case MemoryToolName.update:
                record = await self._service.update(
                    args["entry_id"], text=args["text"], context=self._context
                )
                return render_memory((record,))
            case MemoryToolName.delete:
                await self._service.delete(args["entry_id"], context=self._context)
                return "Memory entry marked deleted."
