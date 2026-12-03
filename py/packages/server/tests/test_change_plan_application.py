"""Tests for applying approved change plans additively and recoverably."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.change_plans import PlanItemState
from aodev_core.domain import Agent, AgentConfig, Capabilities, SkillContext, ToolMode
from aodev_core.runtime import Uuid4IdGenerator
from aodev_server.change_plan_application import ApplicationRequest
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_files import (
    DirectoryConflict,
    UnsafeDirectory,
    publish_directory,
    require_root_identity,
)
from aodev_server.change_plan_service import ChangePlanService, SubmissionRequest
from aodev_store import SqliteSessionStore

REVIEWER = "local-human"


class _Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class _Backend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    async def aclose(self) -> None:
        return None

    async def stream(self, request):  # pragma: no cover - unused
        if False:
            yield


def _service(store, parent: Path | None) -> ChangePlanService:
    return ChangePlanService(
        store=store,
        settings=ChangePlanSettings(
            workspace_parent=parent,
            global_proposer_ids=frozenset({"agent"}),
        ),
        backends={"stub": _Backend()},
        backend_models={"stub": None},
        clock=_Clock(),
        ids=Uuid4IdGenerator(),
    )


def _global_agent(*, enabled: bool = True, workspace_id: str | None = None) -> AgentConfig:
    return AgentConfig(
        id="agent",
        name="Agent",
        backend_id="stub",
        workspace_id=workspace_id,
        change_plans_enabled=enabled,
    )


def _submit_request(session_id: str, agent: AgentConfig) -> SubmissionRequest:
    return SubmissionRequest(
        session_id=session_id,
        turn_id="turn-1",
        agent=agent,
        reviewer_id=REVIEWER,
        skill_context=SkillContext(),
        workspace_roots={},
        registered_workspaces=(),
        visible_skills=(),
    )


def _apply_request(
    session_id: str,
    agent: AgentConfig,
    *,
    skill_context: SkillContext | None = None,
    workspace_roots: dict[str, Path] | None = None,
) -> ApplicationRequest:
    return ApplicationRequest(
        session_id=session_id,
        agent=agent,
        reviewer_id=REVIEWER,
        skill_context=skill_context or SkillContext(),
        workspace_roots=workspace_roots or {},
        registered_workspaces=(),
        visible_skills=(),
    )


def _full_plan() -> dict:
    return {
        "items": [
            {"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"},
            {
                "kind": "project",
                "key": "P",
                "name": "Demo",
                "workspace": {"kind": "item", "key": "W"},
                "directory": "projects/demo",
            },
            {"kind": "skill", "key": "S", "name": "Guide", "body": "instructions"},
            {
                "kind": "agent",
                "key": "A",
                "name": "Helper",
                "backend_id": "stub",
                "workspace": {"kind": "item", "key": "W"},
                "skills": [{"kind": "item", "key": "S"}],
            },
        ]
    }


async def _setup(tmp_path: Path, *, parent: bool = True):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    session = await store.create(AgentConfig(id="agent", name="Agent", backend_id="stub"))
    workspace_parent = tmp_path / "host"
    if parent:
        workspace_parent.mkdir()
    return store, session.id, workspace_parent


async def _submit(service: ChangePlanService, session_id: str, plan: dict) -> str:
    result = await service.submit(plan, _submit_request(session_id, _global_agent()))
    assert result.accepted and result.plan_id is not None
    return result.plan_id


def _states(report) -> dict[str, PlanItemState]:
    return {item.key: item.state for item in report.items}


@pytest.mark.asyncio
async def test_full_plan_creates_all_items(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan_id = await _submit(service, session_id, _full_plan())

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(report) == {
        "W": PlanItemState.CREATED,
        "P": PlanItemState.CREATED,
        "S": PlanItemState.CREATED,
        "A": PlanItemState.CREATED,
    }
    workspaces = await store.list_registered_workspaces()
    assert len(workspaces) == 1 and workspaces[0].name == "Team"
    root = parent / "teams/team"
    assert root.is_dir() and (root / "projects/demo").is_dir()
    projects = await store.list_projects()
    assert len(projects) == 1 and projects[0].name == "Demo"
    skills = await store.list_skills()
    assert [skill.name for skill in skills] == ["Guide"]
    helper_id = next(item.details["resource_id"] for item in report.items if item.key == "A")
    helper = await store.get_agent(helper_id)
    assert helper.name == "Helper"
    assert helper.workspace_id == workspaces[0].id
    assert helper.capability_ceiling == ("load_skill",)
    assert helper.skill_ids == (skills[0].id,)


@pytest.mark.asyncio
async def test_missing_parent_fails_workspace_and_skips_dependents(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan_id = await _submit(service, session_id, _full_plan())
    parent.rmdir()  # the host parent disappears after validation

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    states = _states(report)
    assert states["W"] is PlanItemState.FAILED
    assert states["P"] is PlanItemState.SKIPPED_DEPENDENCY
    assert states["A"] is PlanItemState.SKIPPED_DEPENDENCY


@pytest.mark.asyncio
async def test_revoked_authority_fails_and_skips_dependents(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan_id = await _submit(service, session_id, _full_plan())

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent(enabled=False)))

    states = _states(report)
    assert states["W"] is PlanItemState.FAILED
    assert states["S"] is PlanItemState.FAILED
    assert states["P"] is PlanItemState.SKIPPED_DEPENDENCY
    assert states["A"] is PlanItemState.SKIPPED_DEPENDENCY


@pytest.mark.asyncio
async def test_existing_workspace_name_is_a_conflict_and_untouched(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    from aodev_core.change_plans import DirectoryIdentity, RegisteredWorkspace

    identity = DirectoryIdentity(1, 2)
    await store.create_registered_workspace(
        RegisteredWorkspace("existing", "Team", "other/team", str(parent), identity, identity)
    )
    service = _service(store, parent)
    plan_id = await _submit(
        service,
        session_id,
        {"items": [{"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"}]},
    )

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(report) == {"W": PlanItemState.CONFLICT}
    workspaces = await store.list_registered_workspaces()
    assert [ws.name for ws in workspaces] == ["Team"]
    assert workspaces[0].id == "existing"
    assert not (parent / "teams/team").exists()


@pytest.mark.asyncio
async def test_existing_managed_skill_is_a_conflict_and_untouched(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    from aodev_core.domain import Skill

    await store.create_managed_skill(Skill("existing", "Guide", "", "original"))
    service = _service(store, parent)
    plan_id = await _submit(
        service,
        session_id,
        {"items": [{"kind": "skill", "key": "S", "name": "Guide", "body": "replacement"}]},
    )

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(report) == {"S": PlanItemState.CONFLICT}
    skill = await store.get_skill("existing")
    assert skill.body == "original"


@pytest.mark.asyncio
async def test_legacy_skill_selector_blocks_new_managed_skill(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    await store.create_agent(Agent("legacy", "Legacy", skill_names=("Guide",)))
    service = _service(store, parent)
    plan_id = await _submit(
        service,
        session_id,
        {"items": [{"kind": "skill", "key": "S", "name": "Guide", "body": "instructions"}]},
    )

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(report) == {"S": PlanItemState.CONFLICT}
    assert await store.list_skills() == ()


@pytest.mark.asyncio
async def test_repeated_application_reuses_outcomes_without_duplicates(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan_id = await _submit(service, session_id, _full_plan())

    first = await service.apply(plan_id, _apply_request(session_id, _global_agent()))
    second = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(first) == _states(second)
    assert len(await store.list_registered_workspaces()) == 1
    assert len(await store.list_projects()) == 1
    assert len(await store.list_skills()) == 1
    helper_id = next(item.details["resource_id"] for item in first.items if item.key == "A")
    assert (await store.get_agent(helper_id)).name == "Helper"


@pytest.mark.asyncio
async def test_concurrent_application_does_not_duplicate(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan_id = await _submit(service, session_id, _full_plan())

    first, second = await asyncio.gather(
        service.apply(plan_id, _apply_request(session_id, _global_agent())),
        service.apply(plan_id, _apply_request(session_id, _global_agent())),
    )

    assert _states(first) == _states(second)
    assert len(await store.list_registered_workspaces()) == 1
    assert len(await store.list_projects()) == 1


@pytest.mark.asyncio
async def test_concurrent_directory_collision_yields_one_conflict(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    first_id = await _submit(
        service,
        session_id,
        {"items": [{"kind": "workspace", "key": "W", "name": "One", "directory": "teams/shared"}]},
    )
    second_id = await _submit(
        service,
        session_id,
        {"items": [{"kind": "workspace", "key": "W", "name": "Two", "directory": "teams/shared"}]},
    )

    first, second = await asyncio.gather(
        service.apply(first_id, _apply_request(session_id, _global_agent())),
        service.apply(second_id, _apply_request(session_id, _global_agent())),
    )

    states = sorted([_states(first)["W"], _states(second)["W"]], key=lambda s: s.value)
    assert states == [PlanItemState.CONFLICT, PlanItemState.CREATED]
    assert len(await store.list_registered_workspaces()) == 1


@pytest.mark.asyncio
async def test_interrupted_publication_is_recovered_and_registered(tmp_path):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan = {"items": [{"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"}]}
    plan_id = await _submit(service, session_id, plan)
    await service.approve(plan_id, session_id=session_id, reviewer_id=REVIEWER)

    # Simulate a crash after directory publication but before registration: the
    # directory exists and an in-progress intent was journaled under the claim.
    (parent / "teams/team").mkdir(parents=True)
    from aodev_core.change_plans import PlanJournalEntry

    await store.append_change_plan_item(
        PlanJournalEntry(
            plan_id,
            "W",
            0,
            PlanItemState.IN_PROGRESS,
            json.dumps({"phase": "publishing"}),
        )
    )

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(report) == {"W": PlanItemState.CREATED}
    assert len(await store.list_registered_workspaces()) == 1


@pytest.mark.asyncio
async def test_registration_fault_after_publication_records_residual(tmp_path, monkeypatch):
    store, session_id, parent = await _setup(tmp_path)
    service = _service(store, parent)
    plan_id = await _submit(
        service,
        session_id,
        {"items": [{"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"}]},
    )

    async def fail_registration(workspace):
        return False

    monkeypatch.setattr(store, "create_registered_workspace", fail_registration)

    report = await service.apply(plan_id, _apply_request(session_id, _global_agent()))

    assert _states(report) == {"W": PlanItemState.FAILED}
    details = report.items[0].details
    assert details["reason"] == "workspace_registration_conflict"
    assert details["residual_directory"] == "teams/team"
    # The durable filesystem effect is reported and preserved.
    assert (parent / "teams/team").is_dir()
    # A terminal failure is not retried on the next approval.
    second = await service.apply(plan_id, _apply_request(session_id, _global_agent()))
    assert _states(second) == {"W": PlanItemState.FAILED}


# -- directory publication primitives --------------------------------------


def test_publish_directory_creates_missing_parents(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    identity = require_root_identity(root)

    publish_directory(root, "a/b/c", expected_root=identity)

    assert (root / "a/b/c").is_dir()


def test_publish_directory_rejects_symlink_component(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    identity = require_root_identity(root)

    with pytest.raises(UnsafeDirectory):
        publish_directory(root, "link/child", expected_root=identity)


def test_publish_directory_rejects_changed_root(tmp_path):
    from aodev_core.change_plans import DirectoryIdentity

    root = tmp_path / "root"
    root.mkdir()

    with pytest.raises(UnsafeDirectory):
        publish_directory(root, "child", expected_root=DirectoryIdentity(0, 0))


def test_publish_directory_conflicts_on_existing_leaf(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "child").mkdir()
    identity = require_root_identity(root)

    with pytest.raises(DirectoryConflict):
        publish_directory(root, "child", expected_root=identity)
