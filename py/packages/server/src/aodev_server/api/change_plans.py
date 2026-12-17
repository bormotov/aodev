"""Safe HTTP projections and cursor binding for change plan review."""

from __future__ import annotations

import hmac
import json
import re
import secrets
from datetime import UTC, datetime

from aodev_core.change_plans import (
    PLAN_ITEM_KEY,
    ChangePlanDetail,
    ChangePlanMetadata,
    PlanItemState,
    relative_directory,
)
from aodev_core.errors import StorageError

from aodev_server.change_plans import ChangePlan

_ID = re.compile(PLAN_ITEM_KEY)
_CURSOR = re.compile(r"([1-9][0-9]{0,18})-([0-9a-f]{32})")
_REASONS = frozenset(
    {
        "agent_conflict",
        "authority_revoked",
        "backend_unavailable",
        "directory_exists",
        "directory_name_invalid",
        "directory_unavailable",
        "legacy_attachment_conflict",
        "model_unavailable",
        "project_conflict",
        "project_name_conflict",
        "skill_name_conflict",
        "skill_unavailable",
        "workspace_name_conflict",
        "workspace_parent_missing",
        "workspace_registration_conflict",
        "workspace_unavailable",
    }
)


class ChangePlanPageCursor:
    """Sign compact store positions for one reviewer, session and status filter."""

    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)

    def encode(self, position: str, binding: tuple[str | None, ...]) -> str:
        data = json.dumps((position, binding), ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        return f"{position}-{hmac.digest(self._key, data, 'sha256')[:16].hex()}"

    def decode(self, cursor: str, binding: tuple[str | None, ...]) -> str:
        match = _CURSOR.fullmatch(cursor)
        if match is None or not hmac.compare_digest(cursor, self.encode(match[1], binding)):
            raise ValueError("invalid change plan cursor")
        return match[1]


def _timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def plan_metadata(plan: ChangePlanMetadata) -> dict:
    return {
        "id": plan.id,
        "session_id": plan.session_id,
        "turn_id": plan.turn_id,
        "proposer_id": plan.proposer_id,
        "created_at": _timestamp(plan.created_at),
        "validation_state": "validated",
        "status": plan.status.value,
    }


def configuration_plan_detail(detail: ChangePlanDetail) -> dict:
    stored = detail.plan
    if stored.review_json is None:
        raise StorageError("configuration plan review is missing")
    result = plan_metadata(
        ChangePlanMetadata(
            stored.id,
            stored.session_id,
            stored.turn_id,
            stored.proposer_id,
            stored.created_at,
            detail.status,
        )
    )
    result["review"] = json.loads(stored.review_json)
    if detail.approval is not None:
        result["approver_id"] = detail.approval.reviewer_id
        result["approved_at"] = _timestamp(detail.approval.approved_at)
    if detail.items:
        operations = {entry["key"]: entry["operation"] for entry in result["review"]}
        outcomes = []
        for entry in detail.items:
            operation = operations[entry.item_key]
            fields = json.loads(entry.details_json)
            outcome = {
                "key": entry.item_key,
                "kind": operation["kind"],
                "state": entry.state.value,
            }
            if isinstance(fields.get("resource_id"), str) and _ID.fullmatch(fields["resource_id"]):
                outcome["resource_id"] = fields["resource_id"]
            if entry.state is PlanItemState.SKIPPED_DEPENDENCY:
                outcome["dependency_keys"] = fields.get("missing", [])
            elif isinstance(fields.get("reason"), str):
                outcome["reason"] = fields["reason"]
            outcomes.append(outcome)
        result["items"] = outcomes
    return result


def plan_detail(detail: ChangePlanDetail, plan: ChangePlan | None = None) -> dict:
    stored = detail.plan
    if plan is None:
        plan = ChangePlan.parse(json.loads(stored.payload_json))
    result = plan_metadata(
        ChangePlanMetadata(
            stored.id,
            stored.session_id,
            stored.turn_id,
            stored.proposer_id,
            stored.created_at,
            detail.status,
        )
    )
    result["summary"] = plan.review_text()
    result["proposed_items"] = [item.model_dump(mode="json") for item in plan.items]
    if detail.approval is not None:
        result["approver_id"] = detail.approval.reviewer_id
        result["approved_at"] = _timestamp(detail.approval.approved_at)
    if detail.items:
        proposed = {item.key: item for item in plan.items}
        items = []
        for entry in detail.items:
            item = proposed[entry.item_key]
            fields = json.loads(entry.details_json)
            outcome = {"key": item.key, "kind": item.kind, "state": entry.state.value}
            if entry.state is PlanItemState.CREATED:
                resource_id = fields.get("resource_id", fields.get("id"))
                if not isinstance(resource_id, str) or _ID.fullmatch(resource_id) is None:
                    raise StorageError("invalid created resource in change plan journal")
                outcome["resource_id"] = resource_id
            elif entry.state is PlanItemState.SKIPPED_DEPENDENCY:
                missing = fields.get("missing")
                if (
                    not isinstance(missing, list)
                    or not missing
                    or not all(isinstance(key, str) and key in proposed for key in missing)
                ):
                    raise StorageError("invalid dependencies in change plan journal")
                outcome["missing_dependencies"] = missing
            else:
                reason = fields.get("reason")
                fallback = (
                    "target_conflict"
                    if entry.state is PlanItemState.CONFLICT
                    else "operation_failed"
                )
                outcome["reason"] = (
                    reason if isinstance(reason, str) and reason in _REASONS else fallback
                )
                residual = fields.get("residual_directory")
                if isinstance(residual, str) and residual == getattr(item, "directory", None):
                    outcome["residual_directory"] = relative_directory(residual)
            items.append(outcome)
        result["items"] = items
    return result
