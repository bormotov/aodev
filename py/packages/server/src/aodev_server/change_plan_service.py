"""Submission, review and approval operations for durable change plans.

The submit tool and the human-facing review entry points share this service.
It validates a proposed plan against the live Agent and session context, stores
an immutable pending record, lists the plans bound to one reviewer, and records
that reviewer's approval of an exact plan ID. Item application is a separate
concern; approval here only claims the stored plan for the bound human.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from aodev_core.change_plans import (
    ChangePlanApproval,
    PendingChangePlan,
    RegisteredWorkspace,
)
from aodev_core.domain import AgentConfig, EffectiveSkill, SkillContext
from aodev_core.protocols import ChangePlanStore, Clock, IdGenerator, InferenceBackend

from aodev_server.change_plan_application import (
    ApplicationRequest,
    ChangePlanApplication,
    ChangePlanReport,
)
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_validation import (
    SubmissionContext,
    validate_submission,
)
from aodev_server.change_plans import (
    ChangePlan,
    InvalidChangePlan,
    PlanDiagnostic,
)

SUBMIT_CHANGE_PLAN_TOOL = "submit_change_plan"


@dataclass(frozen=True, slots=True)
class SubmissionRequest:
    """The trusted turn context a submission is bound to."""

    session_id: str
    turn_id: str
    agent: AgentConfig
    reviewer_id: str
    skill_context: SkillContext
    workspace_roots: Mapping[str, Path]
    registered_workspaces: tuple[RegisteredWorkspace, ...]
    visible_skills: tuple[EffectiveSkill, ...]


@dataclass(frozen=True, slots=True)
class SubmissionResult:
    """A stored plan ID, or the safe diagnostics that blocked the submission."""

    plan_id: str | None
    diagnostics: tuple[PlanDiagnostic, ...] = ()

    @property
    def accepted(self) -> bool:
        return self.plan_id is not None

    def content(self) -> str:
        if self.diagnostics:
            return render_diagnostics(self.diagnostics)
        return json.dumps({"plan_id": self.plan_id, "status": "pending_review"}, ensure_ascii=True)


def render_diagnostics(diagnostics: tuple[PlanDiagnostic, ...]) -> str:
    """Render stable item/field diagnostics without echoing submitted data."""
    return json.dumps(
        [{"code": diagnostic.code, "path": list(diagnostic.path)} for diagnostic in diagnostics],
        ensure_ascii=True,
        separators=(",", ":"),
    )


class ChangePlanService:
    """Validates and persists submissions; lists and approves them by reviewer."""

    def __init__(
        self,
        *,
        store: ChangePlanStore,
        settings: ChangePlanSettings,
        backends: Mapping[str, InferenceBackend],
        backend_models: Mapping[str, str | None],
        clock: Clock,
        ids: IdGenerator,
    ) -> None:
        self._store = store
        self._settings = settings
        self._backends = backends
        self._backend_models = backend_models
        self._clock = clock
        self._ids = ids
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, plan_id: str) -> asyncio.Lock:
        lock = self._locks.get(plan_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[plan_id] = lock
        return lock

    async def submit(self, payload: object, request: SubmissionRequest) -> SubmissionResult:
        """Validate ``payload`` and store it as a pending plan when permitted."""
        try:
            plan = ChangePlan.parse(payload)
        except InvalidChangePlan as exc:
            return SubmissionResult(plan_id=None, diagnostics=exc.diagnostics)
        context = SubmissionContext(
            agent=request.agent,
            skill_context=request.skill_context,
            backends=self._backends,
            backend_models=self._backend_models,
            workspace_parent=self._settings.workspace_parent,
            workspace_roots=request.workspace_roots,
            registered_workspaces=request.registered_workspaces,
            visible_skills=request.visible_skills,
            global_proposer_ids=self._settings.global_proposer_ids,
        )
        diagnostics = await validate_submission(plan, context)
        if diagnostics:
            return SubmissionResult(plan_id=None, diagnostics=diagnostics)
        plan_id = self._ids.new_id()
        pending = PendingChangePlan(
            id=plan_id,
            session_id=request.session_id,
            turn_id=request.turn_id,
            proposer_id=request.agent.id,
            reviewer_id=request.reviewer_id,
            payload_json=canonical_payload(plan),
            created_at=self._clock.now().isoformat(),
        )
        await self._store.create_change_plan(pending)
        return SubmissionResult(plan_id=plan_id)

    async def list_pending(
        self, session_id: str, reviewer_id: str
    ) -> tuple[PendingChangePlan, ...]:
        """Return the session's plans bound to ``reviewer_id`` in creation order."""
        return await self._store.list_change_plans(session_id, reviewer_id)

    @staticmethod
    def review_text(plan: PendingChangePlan) -> str:
        """Render the stored immutable payload as an inert plain-text projection."""
        return ChangePlan.parse(json.loads(plan.payload_json)).review_text()

    async def approve(
        self, plan_id: str, *, session_id: str, reviewer_id: str
    ) -> ChangePlanApproval | None:
        """Record the bound reviewer's approval of an exact stored plan ID.

        Approval accepts no replacement items: the stored payload is the only
        thing that can ever be applied. A plan outside this session or reviewer
        returns ``None`` and records nothing.
        """
        plans = await self._store.list_change_plans(session_id, reviewer_id)
        if not any(plan.id == plan_id for plan in plans):
            return None
        approval = ChangePlanApproval(
            plan_id=plan_id,
            reviewer_id=reviewer_id,
            approved_at=self._clock.now().isoformat(),
        )
        return await self._store.record_change_plan_approval(approval)

    async def apply(self, plan_id: str, request: ApplicationRequest) -> ChangePlanReport | None:
        """Claim the reviewer's approval and apply the stored plan additively.

        Only the bound reviewer of the stored plan may apply it. Application is
        serialized per plan; a repeated call reuses the original approval, the
        terminal item outcomes already journaled, and the deterministic created
        resources, so it never duplicates an effect.
        """
        async with self._lock(plan_id):
            plans = await self._store.list_change_plans(request.session_id, request.reviewer_id)
            plan_record = next((plan for plan in plans if plan.id == plan_id), None)
            if plan_record is None:
                return None
            approval = await self._store.record_change_plan_approval(
                ChangePlanApproval(
                    plan_id=plan_id,
                    reviewer_id=request.reviewer_id,
                    approved_at=self._clock.now().isoformat(),
                )
            )
            if approval is None:
                return None
            plan = ChangePlan.parse(json.loads(plan_record.payload_json))
            application = ChangePlanApplication(
                store=self._store,
                settings=self._settings,
                clock=self._clock,
                plan_id=plan_id,
            )
            return await application.apply(plan, request)


def canonical_payload(plan: ChangePlan) -> str:
    """Serialize a validated plan to its canonical stored JSON."""
    return json.dumps(
        plan.model_dump(mode="json"),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
