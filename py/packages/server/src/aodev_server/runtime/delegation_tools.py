"""Tools bound to a particular delegation-capable turn."""

from collections.abc import Awaitable, Callable

from aodev_core.delegation import (
    AssignmentDisposition,
    AssignmentStatus,
    DelegatedAssignment,
    DelegationExecutor,
)
from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.errors import ToolArgumentError
from aodev_core.memory_redaction import redact_memory_text

from aodev_server.config_redaction import redact_url_credentials


class DelegateTask:
    def __init__(
        self,
        executors: tuple[DelegationExecutor, ...],
        launch: Callable[[str, str, str], Awaitable[DelegatedAssignment]],
    ) -> None:
        self._launch = launch
        self.spec = ToolSpec(
            name="delegate_task",
            description=(
                "Start a separate worker session and receive its outcome asynchronously. "
                "Give the worker all context needed to do the assignment.\n"
                + "\n".join(f"{item.id}: {item.description}" for item in executors)
            ),
            parameters={
                "type": "object",
                "properties": {
                    "executor_id": {"type": "string", "enum": [item.id for item in executors]},
                    "task": {"type": "string", "minLength": 1},
                },
                "required": ["executor_id", "task"],
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        executor = call.arguments.get("executor_id")
        task = call.arguments.get("task")
        if (
            set(call.arguments) != {"executor_id", "task"}
            or not isinstance(executor, str)
            or not isinstance(task, str)
            or not task.strip()
        ):
            raise ToolArgumentError("provide an executor_id and a nonblank task")
        assignment = await self._launch(call.id, executor, task)
        return ToolResult(
            tool_call_id=call.id,
            content=f"Assignment {assignment.id} in session {assignment.child_session_id}.",
        )


class FinishAssignment:
    spec = ToolSpec(
        name="finish_assignment",
        description="Finish this assignment with a result or a reason it could not be completed.",
        parameters={
            "type": "object",
            "properties": {"result": {"type": "string"}, "reason": {"type": "string"}},
            "oneOf": [{"required": ["result"]}, {"required": ["reason"]}],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = dict(call.arguments)
        result = arguments.get("result")
        reason = arguments.get("reason")
        if set(arguments) == {"result"} and isinstance(result, str) and result.strip():
            disposition = AssignmentDisposition(AssignmentStatus.completed, result=result)
        elif set(arguments) == {"reason"} and isinstance(reason, str) and reason.strip():
            sanitized, _ = redact_memory_text(reason)
            disposition = AssignmentDisposition(
                AssignmentStatus.failed, reason=redact_url_credentials(sanitized)
            )
        else:
            raise ToolArgumentError("provide exactly one nonblank result or failure reason")
        return ToolResult(
            tool_call_id=call.id,
            content="Assignment disposition accepted.",
            assignment_disposition=disposition,
        )


class YieldAssignment:
    spec = ToolSpec(
        name="yield_assignment",
        description="Pause this assignment until an outstanding worker sends its result.",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
    )

    def __init__(self, has_pending: Callable[[], Awaitable[bool]]) -> None:
        self._has_pending = has_pending

    async def invoke(self, call: ToolCall) -> ToolResult:
        if call.arguments or not await self._has_pending():
            raise ToolArgumentError("can only yield with outstanding delegated work")
        return ToolResult(
            tool_call_id=call.id,
            content="Waiting for an assignment result.",
            assignment_disposition=AssignmentDisposition(None),
        )
