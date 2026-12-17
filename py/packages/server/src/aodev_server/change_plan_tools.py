"""The ``submit_change_plan`` agent tool."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import Any

from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.errors import StorageError, ToolArgumentError, ToolExecutionError

from aodev_server.api.models.configuration_plan_submission import ConfigurationPlanSubmission
from aodev_server.change_plan_service import SUBMIT_CHANGE_PLAN_TOOL


class SubmitChangePlanTool:
    """Submit a declarative create plan for the bound human to review.

    The callback receives the model's arguments, validates them against the
    live turn context, stores a pending plan, and returns a safe acknowledgment
    or item-level diagnostics. The tool never creates the proposed resources.
    """

    spec = ToolSpec(
        name=SUBMIT_CHANGE_PLAN_TOOL,
        description=(
            "Submit a declarative change plan for the user to review and approve. "
            "Provide a bounded list of create items for workspaces, projects, "
            "agents and managed Skills, referring to existing resources by ID or "
            "to other items by their plan key. Validation returns item and field "
            "diagnostics; a valid plan is stored pending review and creates "
            "nothing yet."
        ),
        parameters={
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 64,
                    "items": {
                        "type": "object",
                        "properties": {
                            "kind": {
                                "type": "string",
                                "enum": ["workspace", "project", "agent", "skill"],
                            },
                            "key": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}$"},
                            "name": {"type": "string"},
                            "directory": {"type": "string"},
                            "description": {"type": "string"},
                            "body": {"type": "string"},
                            "backend_id": {"type": "string"},
                            "model": {"type": "string"},
                            "system_prompt": {"type": "string"},
                            "workspace": {
                                "type": ["object", "null"],
                                "properties": {
                                    "kind": {
                                        "type": "string",
                                        "enum": ["item", "existing"],
                                    },
                                    "key": {"type": "string"},
                                    "id": {"type": "string"},
                                },
                            },
                            "skills": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": ["item", "existing", "qualified"],
                                        },
                                        "key": {"type": "string"},
                                        "id": {"type": "string"},
                                        "path": {"type": "string"},
                                    },
                                },
                            },
                        },
                        "required": ["kind", "key", "name"],
                    },
                }
            },
            "required": ["items"],
            "additionalProperties": False,
        },
    )

    def __init__(
        self, submit: Callable[[Mapping[str, Any]], Awaitable[str]], *, configuration: bool = False
    ) -> None:
        self._submit = submit
        if configuration:
            typed = ConfigurationPlanSubmission.model_json_schema()
            legacy = self.spec.parameters["properties"]["items"]["items"]
            items = typed["properties"]["items"]
            items["items"] = {"anyOf": [items["items"], legacy]}
            self.spec = replace(
                self.spec,
                description=(
                    "Submit keyed creation and configuration edits for human review. "
                    "The tool stores a proposal and returns a receipt or safe field diagnostics. "
                    "Use typed operations for all items when proposing an edit."
                ),
                parameters=typed,
            )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = call.arguments
        if not isinstance(arguments, Mapping):
            raise ToolArgumentError("arguments must be an object")
        try:
            content = await self._submit(arguments)
        except StorageError as exc:
            raise ToolExecutionError(
                "The change plan could not be saved.", detail=str(exc)
            ) from exc
        return ToolResult(tool_call_id=call.id, content=content)
