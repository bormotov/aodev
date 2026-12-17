"""Submission, review and approval operations for durable change plans.

The submit tool and human-facing decisions share this service. It validates
proposals against the live context, stores immutable submissions, and
coordinates approval and application for the bound reviewer.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from weakref import WeakValueDictionary

from aodev_core.change_plans import (
    ChangePlanApproval,
    ChangePlanDetail,
    ChangePlanStatus,
    PendingChangePlan,
    RegisteredWorkspace,
)
from aodev_core.domain import AgentConfig, Author, EffectiveSkill, SkillContext
from aodev_core.errors import StorageError
from aodev_core.protocols import (
    AgentStore,
    ChangePlanStore,
    Clock,
    ConfigurationPlanSnapshotStore,
    IdGenerator,
    InferenceBackend,
    ProjectStore,
    RegisteredWorkspaceStore,
    SkillStore,
)

from aodev_server.agent_defaults import AgentDefaultsCatalog
from aodev_server.change_plan_application import (
    ApplicationRequest,
    ChangePlanApplication,
    ChangePlanPreviewItem,
    ChangePlanReport,
)
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_validation import (
    SubmissionContext,
    agent_backend_diagnostic,
    validate_submission,
)
from aodev_server.change_plans import (
    ChangePlan,
    CreateAgent,
    InvalidChangePlan,
    PlanDiagnostic,
)
from aodev_server.configuration_plan_review import (
    ConfigurationReview,
    ReviewContext,
    prepare_review,
)
from aodev_server.configuration_plans import ConfigurationPlan
from aodev_server.errors import ConfigError
from aodev_server.managed_store import ManagedConfigurationStore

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
    visible_skill_refs: frozenset[str] = frozenset()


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
        return json.dumps({"plan_id": self.plan_id, "status": "pending_review"}, ensure_ascii=False)


def render_diagnostics(diagnostics: tuple[PlanDiagnostic, ...]) -> str:
    """Render stable item/field diagnostics without echoing submitted data."""
    return json.dumps(
        [{"code": diagnostic.code, "path": list(diagnostic.path)} for diagnostic in diagnostics],
        ensure_ascii=False,
        separators=(",", ":"),
    )


class ChangePlanService:
    """Validates and persists submissions; lists and approves them by reviewer."""

    @classmethod
    def for_store(
        cls,
        store: object,
        *,
        enabled: bool,
        settings: ChangePlanSettings,
        backends: Mapping[str, InferenceBackend],
        backend_models: Mapping[str, str | None],
        clock: Clock,
        ids: IdGenerator,
    ) -> ChangePlanService | None:
        if not (
            enabled
            and isinstance(store, ChangePlanStore)
            and isinstance(store, AgentStore)
            and isinstance(store, ProjectStore)
            and isinstance(store, SkillStore)
            and isinstance(store, RegisteredWorkspaceStore)
        ):
            return None
        return cls(
            store=store,
            settings=settings,
            backends=backends,
            backend_models=backend_models,
            clock=clock,
            ids=ids,
        )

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
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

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
        if not await self._store.create_change_plan(pending):
            raise StorageError("change plan identifier already exists")
        return SubmissionResult(plan_id=plan_id)

    async def submit_configuration(
        self,
        payload: object,
        request: SubmissionRequest,
        *,
        defaults: AgentDefaultsCatalog,
        integration_ids: tuple[str, ...],
        managed: ManagedConfigurationStore | None,
    ) -> SubmissionResult:
        if not isinstance(self._store, ConfigurationPlanSnapshotStore):
            return SubmissionResult(
                None, (PlanDiagnostic("configuration_unavailable", ("items",)),)
            )
        try:
            plan = ConfigurationPlan.parse(payload)
            review = await self.configuration_review(
                plan, request, defaults=defaults, integration_ids=integration_ids, managed=managed
            )
        except InvalidChangePlan as exc:
            return SubmissionResult(None, exc.diagnostics)
        except (ConfigError, ValueError, OSError):
            return SubmissionResult(
                None, (PlanDiagnostic("configuration_unavailable", ("items",)),)
            )
        plan_id = self._ids.new_id()
        pending = PendingChangePlan(
            id=plan_id,
            session_id=request.session_id,
            turn_id=request.turn_id,
            proposer_id=request.agent.id,
            reviewer_id=request.reviewer_id,
            payload_json=json.dumps(plan.to_dict(), ensure_ascii=False, sort_keys=True),
            created_at=self._clock.now().isoformat(),
            review_json=json.dumps(review.items, ensure_ascii=False, sort_keys=True),
            revisions_json=json.dumps(review.revisions, ensure_ascii=False, sort_keys=True),
        )
        if not await self._store.create_change_plan(pending):
            raise StorageError("change plan identifier already exists")
        return SubmissionResult(plan_id)

    async def configuration_review(
        self,
        plan: ConfigurationPlan,
        request: SubmissionRequest,
        *,
        defaults: AgentDefaultsCatalog,
        integration_ids: tuple[str, ...],
        managed: ManagedConfigurationStore | None,
    ) -> ConfigurationReview:
        context = await self.configuration_context(
            request, defaults=defaults, integration_ids=integration_ids, managed=managed
        )
        return await prepare_review(plan, context)

    async def configuration_context(
        self,
        request: SubmissionRequest,
        *,
        defaults: AgentDefaultsCatalog,
        integration_ids: tuple[str, ...],
        managed: ManagedConfigurationStore | None,
    ) -> ReviewContext:
        if not isinstance(self._store, ConfigurationPlanSnapshotStore):
            raise ValueError("configuration plan snapshot unavailable")
        snapshot = await self._store.configuration_plan_snapshot(request.session_id)
        return ReviewContext(
            snapshot=snapshot,
            defaults=defaults,
            proposer_id=request.agent.id,
            workspace_id=request.skill_context.workspace_id,
            project_id=request.skill_context.project_id,
            global_granted=(
                request.agent.workspace_id is None
                and request.agent.id in self._settings.global_proposer_ids
            ),
            visible_skill_refs=request.visible_skill_refs,
            backends=self._backends,
            backend_models=self._backend_models,
            integration_ids=integration_ids,
            managed=managed,
            workspace_parent=self._settings.workspace_parent,
        )

    async def list_pending(
        self, session_id: str, reviewer_id: str
    ) -> tuple[PendingChangePlan, ...]:
        """Return the session's plans bound to ``reviewer_id`` in creation order."""
        return await self._store.list_change_plans(session_id, reviewer_id)

    @staticmethod
    def review_text(plan: PendingChangePlan) -> str:
        """Render the stored immutable payload as an inert plain-text projection."""
        return ChangePlan.parse(json.loads(plan.payload_json)).review_text()

    async def preview(
        self, stored: PendingChangePlan, plan: ChangePlan, request: ApplicationRequest
    ) -> list[ChangePlanPreviewItem]:
        """Read advisory conflicts using the same scope rules as application."""
        application = ChangePlanApplication(
            store=self._store,
            settings=self._settings,
            clock=self._clock,
            plan_id=stored.id,
        )
        return await application.preview(plan, request)

    async def approve(
        self, plan_id: str, *, session_id: str, reviewer_id: str
    ) -> ChangePlanApproval | None:
        """Record the bound reviewer's approval of an exact stored plan ID.

        Approval accepts no replacement items: the stored payload is the only
        thing that can ever be applied. A plan outside this session or reviewer
        returns ``None`` and records nothing.
        """
        detail = await self._store.get_change_plan(plan_id, reviewer_id)
        if detail is None or detail.plan.session_id != session_id:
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
            detail = await self._store.get_change_plan(plan_id, request.reviewer_id)
            if detail is None or detail.plan.session_id != request.session_id:
                return None
            return await self._apply(detail.plan, request, allow_applied=True)

    async def apply_reviewed(
        self,
        plan_id: str,
        reviewer: Author,
        context: Callable[[PendingChangePlan], Awaitable[ApplicationRequest]],
        *,
        configuration: bool = False,
        configuration_context=None,
    ) -> ChangePlanDetail | None:
        if reviewer.kind != "human":
            return None
        reviewer_id = reviewer.id
        lock = self._lock(plan_id)
        joined = lock.locked()
        async with lock:
            detail = await self._store.get_change_plan(
                plan_id, reviewer_id, configuration=configuration
            )
            if detail is None or detail.status is ChangePlanStatus.DECLINED:
                return None
            if detail.status is ChangePlanStatus.APPLIED:
                return detail if joined else None
            request = await context(detail.plan)
            if configuration:
                if configuration_context is None:
                    return None
                return await self._apply_configuration(detail.plan, request, configuration_context)
            if await self._apply(detail.plan, request, allow_applied=False) is None:
                return None
            return await self._store.get_change_plan(plan_id, reviewer_id)

    async def _apply_configuration(
        self, stored: PendingChangePlan, request: ApplicationRequest, context
    ) -> ChangePlanDetail | None:
        from aodev_server.configuration_plan_application import apply_configuration

        if not isinstance(self._store, ConfigurationPlanSnapshotStore):
            return None
        try:
            plan = ConfigurationPlan.parse(json.loads(stored.payload_json))
        except InvalidChangePlan:
            return None
        approval = await self._store.record_change_plan_approval(
            ChangePlanApproval(stored.id, stored.reviewer_id, self._clock.now().isoformat()),
            allow_applied=False,
            configuration=True,
        )
        if approval is None:
            return None
        await apply_configuration(self._store, stored, plan, request, context, self._settings)
        if not await self._store.finalize_change_plan(stored.id, stored.reviewer_id):
            raise StorageError("cannot finalize configuration plan with incomplete outcomes")
        return await self._store.get_change_plan(stored.id, stored.reviewer_id, configuration=True)

    async def _apply(
        self, stored: PendingChangePlan, request: ApplicationRequest, *, allow_applied: bool
    ) -> ChangePlanReport | None:
        approval = await self._store.record_change_plan_approval(
            ChangePlanApproval(stored.id, stored.reviewer_id, self._clock.now().isoformat()),
            allow_applied=allow_applied,
        )
        if approval is None:
            return None
        plan = ChangePlan.parse(json.loads(stored.payload_json))
        application = ChangePlanApplication(
            store=self._store,
            settings=self._settings,
            clock=self._clock,
            plan_id=stored.id,
        )
        report = await application.apply(
            plan,
            request,
            check_backend=self._application_backend_issue if not allow_applied else None,
        )
        if not await self._store.finalize_change_plan(stored.id, stored.reviewer_id):
            raise StorageError("cannot finalize change plan with incomplete outcomes")
        return report

    async def _application_backend_issue(self, item: CreateAgent) -> str | None:
        issue = await agent_backend_diagnostic(item, self._backends, self._backend_models)
        if issue == "unknown_backend":
            return "backend_unavailable"
        return "model_unavailable" if issue else None


def canonical_payload(plan: ChangePlan) -> str:
    """Serialize a validated plan to its canonical stored JSON."""
    return json.dumps(
        plan.model_dump(mode="json"),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
