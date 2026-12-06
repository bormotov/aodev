"""Tests for change plan submission validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from aodev_core.change_plans import DirectoryIdentity, RegisteredWorkspace
from aodev_core.domain import (
    AgentConfig,
    Capabilities,
    EffectiveSkill,
    Skill,
    SkillContext,
    ToolMode,
)
from aodev_server.change_plan_validation import (
    ChangePlanRejected,
    SubmissionContext,
    require_valid_submission,
    validate_submission,
)
from aodev_server.change_plans import ChangePlan, PlanDiagnostic


class _PlainBackend:
    """InferenceBackend double with no model catalog."""

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            tool_mode=ToolMode.client, stateful=False, reports_usage=False
        )

    async def aclose(self) -> None:
        return None

    async def stream(self, request: Any):  # pragma: no cover - unused
        if False:
            yield


class _CatalogBackend(_PlainBackend):
    """InferenceBackend double that lists an exact model catalog."""

    def __init__(self, models: tuple[str, ...] = (), *, catalog_fail: bool = False) -> None:
        super().__init__()
        self._models = models
        self._catalog_fail = catalog_fail

    async def list_models(self) -> tuple[str, ...]:
        if self._catalog_fail:
            raise RuntimeError("catalog down")
        return self._models


def _workspace(workspace_id: str, name: str, parent: Path) -> RegisteredWorkspace:
    return RegisteredWorkspace(
        id=workspace_id,
        name=name,
        directory=name,
        parent_path=str(parent),
        parent_identity=DirectoryIdentity(1, 1),
        directory_identity=DirectoryIdentity(2, 2),
    )


def _agent(
    *,
    change_plans_enabled: bool = True,
    workspace_id: str | None = None,
    agent_id: str = "Agent",
) -> AgentConfig:
    return AgentConfig(
        id=agent_id,
        name="Agent",
        backend_id="stub",
        workspace_id=workspace_id,
        change_plans_enabled=change_plans_enabled,
    )


def _skill(skill_id: str, name: str, origin: str) -> EffectiveSkill:
    return EffectiveSkill(Skill(id=skill_id, name=name, description="", body=""), origin)


def _context(
    *,
    agent: AgentConfig | None = None,
    workspace_id: str | None = None,
    backends: dict[str, Any] | None = None,
    backend_models: dict[str, str | None] | None = None,
    workspace_parent: Path | None = Path("/host/workspaces"),
    workspace_roots: dict[str, Path] | None = None,
    registered_workspaces: tuple[RegisteredWorkspace, ...] = (),
    visible_skills: tuple[EffectiveSkill, ...] = (),
    global_proposer_ids: frozenset[str] = frozenset(),
) -> SubmissionContext:
    if agent is None:
        agent = _agent(workspace_id=workspace_id)
    if backends is None:
        backends = {
            "stub": _PlainBackend(),
            "catalog": _CatalogBackend(("vendor/Exact", "vendor/Other")),
            "flaky": _CatalogBackend(("vendor/Exact",), catalog_fail=True),
        }
    if workspace_roots is None:
        workspace_roots = {}
        if workspace_parent is not None:
            workspace_roots["ws"] = workspace_parent / "ws"
    skill_context: SkillContext | None = None
    if workspace_id is not None:
        skill_context = SkillContext(
            workspace_id=workspace_id, workspace_root=str(workspace_parent / workspace_id)
        )
    return SubmissionContext(
        agent=agent,
        skill_context=skill_context or SkillContext(),
        backends=backends,
        backend_models=backend_models or {"stub": None, "catalog": "vendor/Exact", "flaky": None},
        workspace_parent=workspace_parent,
        workspace_roots=workspace_roots,
        registered_workspaces=registered_workspaces,
        visible_skills=visible_skills,
        global_proposer_ids=global_proposer_ids,
    )


def _item(plan: dict) -> ChangePlan:
    return ChangePlan.parse({"items": [plan]})


async def test_opted_out_agent_cannot_submit() -> None:
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "teams/w"})
    context = _context(
        agent=_agent(workspace_id=None, change_plans_enabled=False),
        global_proposer_ids=frozenset({"Agent"}),
    )
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (
        PlanDiagnostic("change_plans_disabled", ("agent", "change_plans_enabled")),
    )


async def test_global_proposer_can_create_workspace_when_parent_configured() -> None:
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "teams/w"})
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
    )
    assert await validate_submission(plan, context) == ()


async def test_workspace_bound_agent_cannot_create_workspace() -> None:
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "teams/w"})
    context = _context(
        agent=_agent(workspace_id="ws"),
        global_proposer_ids=frozenset({"Agent"}),
    )
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("global_creation_requires_grant", ("items", 0)),)


async def test_workspace_creation_requires_host_parent() -> None:
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "teams/w"})
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        workspace_parent=None,
    )
    diagnostics = await validate_submission(plan, context)
    assert [d.code for d in diagnostics] == ["workspace_parent_missing"]


async def test_existing_workspace_must_be_known() -> None:
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "nope"},
        }
    )
    context = _context(agent=_agent(workspace_id="ws"), workspace_id="ws")
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("unknown_workspace", ("items", 0, "workspace")),)


async def test_existing_workspace_must_match_eligible_session_workspace() -> None:
    ws = _workspace("ws", "ws", Path("/host/workspaces"))
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "ws"},
        }
    )
    context = _context(
        agent=_agent(workspace_id="ws"),
        workspace_id="other-ws",
        registered_workspaces=(ws,),
        workspace_roots={
            "ws": Path("/host/workspaces/ws"),
            "other-ws": Path("/host/workspaces/other-ws"),
        },
    )
    diagnostics = await validate_submission(plan, context)
    assert [d.code for d in diagnostics] == ["workspace_mismatch"]


async def test_eligible_existing_workspace_passes() -> None:
    ws = _workspace("ws", "ws", Path("/host/workspaces"))
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "ws"},
            "directory": "proj",
        }
    )
    context = _context(
        agent=_agent(workspace_id="ws"),
        workspace_id="ws",
        registered_workspaces=(ws,),
        workspace_roots={"ws": Path("/host/workspaces/ws")},
    )
    assert await validate_submission(plan, context) == ()


async def test_unknown_backend_is_rejected() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "not-configured",
            "workspace": None,
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("unknown_backend", ("items", 0, "backend_id")),)


async def test_explicit_model_must_be_in_catalog() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "catalog",
            "workspace": None,
            "model": "vendor/Missing",
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("unknown_model", ("items", 0, "model")),)


async def test_catalog_model_passes() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "catalog",
            "workspace": None,
            "model": "vendor/Exact",
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    assert await validate_submission(plan, context) == ()


async def test_unavailable_model_catalog_is_reported() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "flaky",
            "workspace": None,
            "model": "vendor/Exact",
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("model_catalog_unavailable", ("items", 0, "model")),)


async def test_backend_without_catalog_matches_configured_binding() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "model": "vendor/Exact",
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        backend_models={"stub": "vendor/Exact"},
    )
    assert await validate_submission(plan, context) == ()


async def test_backend_without_catalog_rejects_model_mismatch() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "model": "vendor/Other",
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        backend_models={"stub": "vendor/Exact"},
    )
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("unknown_model", ("items", 0, "model")),)


async def test_backend_without_catalog_and_no_binding_rejects_explicit_model() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "model": "vendor/Anything",
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("unknown_model", ("items", 0, "model")),)


async def test_agent_without_model_is_not_checked() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    assert await validate_submission(plan, context) == ()


async def test_global_agent_creating_global_agent_requires_grant() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset())
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("global_creation_requires_grant", ("items", 0)),)


async def test_global_proposer_can_create_global_agent() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset({"Agent"}))
    assert await validate_submission(plan, context) == ()


async def test_managed_skill_requires_grant() -> None:
    plan = _item(
        {
            "kind": "skill",
            "key": "S",
            "name": "S",
            "body": "instructions",
        }
    )
    context = _context(agent=_agent(workspace_id=None), global_proposer_ids=frozenset())
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("global_creation_requires_grant", ("items", 0)),)


async def test_plan_item_skill_reference_passes() -> None:
    plan = ChangePlan.parse(
        {
            "items": [
                {"kind": "skill", "key": "S", "name": "S", "body": "instructions"},
                {
                    "kind": "agent",
                    "key": "A",
                    "name": "A",
                    "backend_id": "stub",
                    "workspace": None,
                    "skills": [{"kind": "item", "key": "S"}],
                },
            ]
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
    )
    assert await validate_submission(plan, context) == ()


async def test_unknown_managed_skill_is_not_visible() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "skills": [{"kind": "existing", "id": "missing-id"}],
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        visible_skills=(_skill("known", "Known", "global"),),
    )
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("skill_not_visible", ("items", 0, "skills", 0)),)


async def test_visible_managed_skill_passes() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "skills": [{"kind": "existing", "id": "known"}],
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        visible_skills=(_skill("known", "Known", "global"),),
    )
    assert await validate_submission(plan, context) == ()


async def test_built_in_qualified_skill_is_visible() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "skills": [{"kind": "qualified", "path": "/!/Guide"}],
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
    )
    assert await validate_submission(plan, context) == ()


async def test_scoped_qualified_skill_outside_session_scope_is_not_visible() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "skills": [{"kind": "qualified", "path": "/other-ws/Guide"}],
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        workspace_id="ws",
        global_proposer_ids=frozenset({"Agent"}),
    )
    diagnostics = await validate_submission(plan, context)
    assert diagnostics == (PlanDiagnostic("skill_not_visible", ("items", 0, "skills", 0)),)


async def test_scoped_qualified_skill_inside_session_scope_passes() -> None:
    plan = _item(
        {
            "kind": "agent",
            "key": "A",
            "name": "A",
            "backend_id": "stub",
            "workspace": None,
            "skills": [{"kind": "qualified", "path": "/ws/Guide"}],
        }
    )
    context = _context(
        agent=_agent(workspace_id=None),
        workspace_id="ws",
        global_proposer_ids=frozenset({"Agent"}),
    )
    assert await validate_submission(plan, context) == ()


async def test_require_valid_submission_raises() -> None:
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "teams/w"})
    context = _context(agent=_agent(workspace_id="ws"))
    with pytest.raises(ChangePlanRejected) as caught:
        await require_valid_submission(plan, context)
    assert caught.value.diagnostics == (
        PlanDiagnostic("global_creation_requires_grant", ("items", 0)),
    )


async def test_require_valid_submission_passes_when_valid() -> None:
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "ws"},
        }
    )
    ws = _workspace("ws", "ws", Path("/host/workspaces"))
    context = _context(
        agent=_agent(workspace_id="ws"),
        workspace_id="ws",
        registered_workspaces=(ws,),
        workspace_roots={"ws": Path("/host/workspaces/ws")},
    )
    await require_valid_submission(plan, context)


async def test_workspace_directory_with_valid_multilevel_path_passes() -> None:
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "teams/team"})
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
    )
    assert await validate_submission(plan, context) == ()


async def test_project_directory_with_valid_path_passes() -> None:
    ws = _workspace("ws", "ws", Path("/host/workspaces"))
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "ws"},
            "directory": "projects/demo",
        }
    )
    context = _context(
        agent=_agent(workspace_id="ws"),
        workspace_id="ws",
        registered_workspaces=(ws,),
        workspace_roots={"ws": Path("/host/workspaces/ws")},
    )
    assert await validate_submission(plan, context) == ()


async def test_workspace_directory_overlong_component_is_rejected(tmp_path: Path) -> None:
    parent = tmp_path / "workspaces"
    parent.mkdir()
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "a" * 300})
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        workspace_parent=parent,
    )
    diagnostics = await validate_submission(plan, context)
    assert any(d.code == "directory_name_too_long" for d in diagnostics)


async def test_workspace_directory_at_limit_passes(tmp_path: Path) -> None:
    parent = tmp_path / "workspaces"
    parent.mkdir()
    plan = _item({"kind": "workspace", "key": "W", "name": "W", "directory": "a" * 255})
    context = _context(
        agent=_agent(workspace_id=None),
        global_proposer_ids=frozenset({"Agent"}),
        workspace_parent=parent,
    )
    assert await validate_submission(plan, context) == ()


async def test_project_directory_overlong_component_is_rejected(tmp_path: Path) -> None:
    parent = tmp_path / "workspaces"
    parent.mkdir()
    ws_dir = parent / "ws"
    ws_dir.mkdir()
    ws = _workspace("ws", "ws", str(parent))
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "ws"},
            "directory": "a" * 300,
        }
    )
    context = _context(
        agent=_agent(workspace_id="ws"),
        workspace_id="ws",
        registered_workspaces=(ws,),
        workspace_roots={"ws": ws_dir},
        workspace_parent=parent,
    )
    diagnostics = await validate_submission(plan, context)
    assert any(d.code == "directory_name_too_long" for d in diagnostics)


async def test_project_directory_at_limit_passes(tmp_path: Path) -> None:
    parent = tmp_path / "workspaces"
    parent.mkdir()
    ws_dir = parent / "ws"
    ws_dir.mkdir()
    ws = _workspace("ws", "ws", str(parent))
    plan = _item(
        {
            "kind": "project",
            "key": "P",
            "name": "P",
            "workspace": {"kind": "existing", "id": "ws"},
            "directory": "a" * 255,
        }
    )
    context = _context(
        agent=_agent(workspace_id="ws"),
        workspace_id="ws",
        registered_workspaces=(ws,),
        workspace_roots={"ws": ws_dir},
        workspace_parent=parent,
    )
    assert await validate_submission(plan, context) == ()
