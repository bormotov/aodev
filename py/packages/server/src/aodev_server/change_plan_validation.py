"""Runtime validation for declarative change plan submissions.

A plan that passes :func:`ChangePlan.parse` is structurally valid. This module
adds the contextual submission decision: the proposer's Agent opt-in and scope,
the eligible session workspace, Skill visibility, known roots, and exact
backend and model references. It returns item- and field-scoped diagnostics so
the agent can correct and resubmit; no resource is created by validation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from aodev_core.change_plans import RegisteredWorkspace
from aodev_core.domain import AgentConfig, EffectiveSkill, SkillContext
from aodev_core.protocols import BackendModelCatalog, InferenceBackend
from aodev_core.skill_refs import SkillRef

from aodev_server.change_plans import (
    ChangePlan,
    CreateAgent,
    CreateProject,
    CreateSkill,
    CreateWorkspace,
    ExistingRef,
    PlanDiagnostic,
    PlanItemRef,
)

_NOT_ELIGIBLE = "change_plans_disabled"
_GLOBAL_GRANT_REQUIRED = "global_creation_requires_grant"
_WORKSPACE_PARENT_MISSING = "workspace_parent_missing"
_UNKNOWN_WORKSPACE = "unknown_workspace"
_WORKSPACE_MISMATCH = "workspace_mismatch"
_UNKNOWN_BACKEND = "unknown_backend"
_UNKNOWN_MODEL = "unknown_model"
_MODEL_CATALOG_UNAVAILABLE = "model_catalog_unavailable"
_SKILL_NOT_VISIBLE = "skill_not_visible"


class ChangePlanRejected(Exception):
    """A submission failed contextual validation."""

    def __init__(self, diagnostics: tuple[PlanDiagnostic, ...]) -> None:
        super().__init__("change plan submission is not permitted")
        self.diagnostics = diagnostics


@dataclass(frozen=True, slots=True)
class SubmissionContext:
    """Runtime context used to validate a change plan submission."""

    agent: AgentConfig
    skill_context: SkillContext
    backends: Mapping[str, InferenceBackend]
    backend_models: Mapping[str, str | None]
    workspace_parent: Path | None
    workspace_roots: Mapping[str, Path]
    registered_workspaces: tuple[RegisteredWorkspace, ...]
    visible_skills: tuple[EffectiveSkill, ...]
    global_proposer_ids: frozenset[str]


async def validate_submission(
    plan: ChangePlan,
    context: SubmissionContext,
) -> tuple[PlanDiagnostic, ...]:
    """Return contextual diagnostics for a structurally valid plan.

    An empty tuple means the submission is permitted. Diagnostics name the
    failing item and field so the proposer can correct and resubmit.
    """
    agent = context.agent
    eligible_workspace = context.skill_context.workspace_id
    agent_workspace = agent.workspace_id

    # A workspace-bound agent may only use its own workspace; a scope mismatch
    # grants no workspace usage at all.
    scope_usable = eligible_workspace is not None and (
        agent_workspace is None or agent_workspace == eligible_workspace
    )

    global_grant = agent_workspace is None and agent.id in context.global_proposer_ids

    known_workspace_ids = {workspace.id for workspace in context.registered_workspaces}
    known_workspace_ids |= set(context.workspace_roots)
    visible_skill_ids = {skill.skill.id for skill in context.visible_skills}

    diagnostics: list[PlanDiagnostic] = []

    if not agent.change_plans_enabled:
        diagnostics.append(PlanDiagnostic(_NOT_ELIGIBLE, ("agent", "change_plans_enabled")))

    for index, item in enumerate(plan.items):
        base = ("items", index)

        if isinstance(item, CreateWorkspace):
            # New workspaces, global agents, and managed global Skills require a
            # global proposer holding the host-managed grant.
            if not global_grant:
                diagnostics.append(PlanDiagnostic(_GLOBAL_GRANT_REQUIRED, (*base,)))
            # The host-configured parent must exist before a workspace can be
            # registered beneath it.
            if context.workspace_parent is None:
                diagnostics.append(PlanDiagnostic(_WORKSPACE_PARENT_MISSING, (*base,)))

        elif isinstance(item, CreateProject):
            workspace = item.workspace
            if isinstance(workspace, ExistingRef):
                wid = workspace.id
                if wid not in known_workspace_ids:
                    diagnostics.append(PlanDiagnostic(_UNKNOWN_WORKSPACE, (*base, "workspace")))
                elif not scope_usable or wid != eligible_workspace:
                    diagnostics.append(PlanDiagnostic(_WORKSPACE_MISMATCH, (*base, "workspace")))
            # A plan-item workspace reference targets a new workspace created by
            # the same plan; its kind was already validated structurally.

        elif isinstance(item, CreateAgent):
            backend = context.backends.get(item.backend_id)
            if backend is None:
                diagnostics.append(PlanDiagnostic(_UNKNOWN_BACKEND, (*base, "backend_id")))
            elif item.model is not None:
                await _validate_model(item, backend, context, base, diagnostics)

            for link_index, link in enumerate(item.skills):
                link_path = (*base, "skills", link_index)
                if isinstance(link, PlanItemRef):
                    # References a skill item created by the same plan.
                    continue
                if isinstance(link, ExistingRef):
                    if link.id not in visible_skill_ids:
                        diagnostics.append(PlanDiagnostic(_SKILL_NOT_VISIBLE, link_path))
                    continue
                ref = SkillRef.parse(link.path)
                if ref.built_in:
                    continue
                if not ref.matches_scope(context.skill_context):
                    diagnostics.append(PlanDiagnostic(_SKILL_NOT_VISIBLE, link_path))

            workspace = item.workspace
            if workspace is None:
                # A global agent requires the creation grant.
                if not global_grant:
                    diagnostics.append(PlanDiagnostic(_GLOBAL_GRANT_REQUIRED, (*base,)))
            elif isinstance(workspace, ExistingRef):
                wid = workspace.id
                if wid not in known_workspace_ids:
                    diagnostics.append(PlanDiagnostic(_UNKNOWN_WORKSPACE, (*base, "workspace")))
                elif not scope_usable or wid != eligible_workspace:
                    diagnostics.append(PlanDiagnostic(_WORKSPACE_MISMATCH, (*base, "workspace")))
            # A plan-item workspace reference targets a new workspace.

        elif isinstance(item, CreateSkill):
            # Managed global Skills require the creation grant.
            if not global_grant:
                diagnostics.append(PlanDiagnostic(_GLOBAL_GRANT_REQUIRED, (*base,)))

    return tuple(diagnostics)


async def _validate_model(
    item: CreateAgent,
    backend: InferenceBackend,
    context: SubmissionContext,
    base: tuple[str | int, ...],
    diagnostics: list[PlanDiagnostic],
) -> None:
    """Check that an explicit model names an eligible exact model."""
    model_path = (*base, "model")
    if isinstance(backend, BackendModelCatalog):
        try:
            catalog = await backend.list_models()
        except Exception:
            diagnostics.append(PlanDiagnostic(_MODEL_CATALOG_UNAVAILABLE, model_path))
            return
        if item.model not in catalog:
            diagnostics.append(PlanDiagnostic(_UNKNOWN_MODEL, model_path))
        return
    binding = context.backend_models.get(item.backend_id)
    if binding is None or item.model != binding:
        diagnostics.append(PlanDiagnostic(_UNKNOWN_MODEL, model_path))


async def require_valid_submission(
    plan: ChangePlan,
    context: SubmissionContext,
) -> None:
    """Validate ``plan`` and raise :class:`ChangePlanRejected` on any diagnostic."""
    diagnostics = await validate_submission(plan, context)
    if diagnostics:
        raise ChangePlanRejected(tuple(diagnostics))
