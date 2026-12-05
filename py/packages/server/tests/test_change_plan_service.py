"""Tests for reviewer-bound change plan read and approval operations."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.change_plans import ChangePlanApproval
from aodev_core.domain import AgentConfig, Capabilities, SkillContext, ToolCall, ToolMode
from aodev_core.errors import StorageError, ToolExecutionError
from aodev_core.runtime import Uuid4IdGenerator
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_service import (
    SUBMIT_CHANGE_PLAN_TOOL,
    ChangePlanService,
    SubmissionRequest,
)
from aodev_server.change_plan_tools import SubmitChangePlanTool
from aodev_store import SqliteSessionStore

REVIEWER = "local-human"


class _Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class _PlainBackend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    async def aclose(self) -> None:
        return None

    async def stream(self, request):  # pragma: no cover - unused
        if False:
            yield


def _service(store) -> ChangePlanService:
    return ChangePlanService(
        store=store,
        settings=ChangePlanSettings(
            workspace_parent=Path("/host/workspaces"),
            global_proposer_ids=frozenset({"agent"}),
        ),
        backends={"stub": _PlainBackend()},
        backend_models={},
        clock=_Clock(),
        ids=Uuid4IdGenerator(),
    )


def _request(session_id: str, *, reviewer: str = REVIEWER, turn_id: str = "turn-1"):
    return SubmissionRequest(
        session_id=session_id,
        turn_id=turn_id,
        agent=AgentConfig(
            id="agent",
            name="Agent",
            backend_id="stub",
            change_plans_enabled=True,
        ),
        reviewer_id=reviewer,
        skill_context=SkillContext(),
        workspace_roots={},
        registered_workspaces=(),
        visible_skills=(),
    )


def _plan() -> dict:
    return {"items": [{"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"}]}


async def _store_with_session(tmp_path) -> tuple[SqliteSessionStore, str]:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    session = await store.create(AgentConfig(id="agent", name="Agent", backend_id="stub"))
    return store, session.id


@pytest.mark.asyncio
async def test_pending_read_is_bound_to_session_and_reviewer(tmp_path):
    store, session_id = await _store_with_session(tmp_path)
    service = _service(store)
    result = await service.submit(_plan(), _request(session_id))
    assert result.accepted and result.plan_id is not None

    assert [plan.id for plan in await service.list_pending(session_id, REVIEWER)] == [
        result.plan_id
    ]
    assert await service.list_pending(session_id, "intruder") == ()
    assert await service.list_pending("other-session", REVIEWER) == ()


@pytest.mark.asyncio
async def test_foreign_or_synthetic_reviewer_cannot_approve(tmp_path):
    store, session_id = await _store_with_session(tmp_path)
    service = _service(store)
    result = await service.submit(_plan(), _request(session_id))
    assert result.plan_id is not None

    assert (
        await service.approve(result.plan_id, session_id=session_id, reviewer_id="intruder") is None
    )
    assert (
        await service.approve(result.plan_id, session_id="other-session", reviewer_id=REVIEWER)
        is None
    )
    assert (
        await service.approve("synthetic-plan", session_id=session_id, reviewer_id=REVIEWER) is None
    )

    approval = await service.approve(result.plan_id, session_id=session_id, reviewer_id=REVIEWER)
    assert isinstance(approval, ChangePlanApproval)
    assert approval.plan_id == result.plan_id
    assert approval.reviewer_id == REVIEWER


@pytest.mark.asyncio
async def test_approval_is_idempotent_and_keeps_the_stored_payload(tmp_path):
    store, session_id = await _store_with_session(tmp_path)
    service = _service(store)
    result = await service.submit(_plan(), _request(session_id))
    assert result.plan_id is not None
    stored_before = (await service.list_pending(session_id, REVIEWER))[0].payload_json

    first = await service.approve(result.plan_id, session_id=session_id, reviewer_id=REVIEWER)
    second = await service.approve(result.plan_id, session_id=session_id, reviewer_id=REVIEWER)
    assert first == second
    # Approval never accepts replacement items, so the stored payload is the
    # immutable plan that was reviewed.
    stored_after = (await service.list_pending(session_id, REVIEWER))[0].payload_json
    assert stored_after == stored_before


@pytest.mark.asyncio
async def test_pending_plan_survives_restart_during_review(tmp_path):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    session = await store.create(AgentConfig(id="agent", name="Agent", backend_id="stub"))
    result = await _service(store).submit(_plan(), _request(session.id))
    assert result.plan_id is not None

    reopened = SqliteSessionStore(path)
    service = _service(reopened)
    plans = await service.list_pending(session.id, REVIEWER)
    assert [plan.id for plan in plans] == [result.plan_id]
    approval = await service.approve(result.plan_id, session_id=session.id, reviewer_id=REVIEWER)
    assert approval is not None and approval.plan_id == result.plan_id


@pytest.mark.asyncio
async def test_submission_does_not_record_an_approval(tmp_path):
    store, session_id = await _store_with_session(tmp_path)
    service = _service(store)
    result = await service.submit(_plan(), _request(session_id))
    assert result.plan_id is not None

    # A first explicit approval is created with the timestamp supplied here; if
    # submission had already approved the plan, the stored timestamp would differ.
    approval = await store.record_change_plan_approval(
        ChangePlanApproval(
            plan_id=result.plan_id,
            reviewer_id=REVIEWER,
            approved_at="2000-01-01T00:00:00+00:00",
        )
    )
    assert approval is not None
    assert approval.approved_at == "2000-01-01T00:00:00+00:00"


def test_approval_is_not_an_agent_tool():
    # The only change-plan tool is submission; approval is a trusted human-facing
    # service operation with no tool registration.
    assert SubmitChangePlanTool.spec.name == SUBMIT_CHANGE_PLAN_TOOL
    assert "approve" not in SubmitChangePlanTool.spec.name


async def test_submit_tool_explains_a_storage_failure_without_echoing_details():
    async def fail_to_save(arguments):
        raise StorageError("private storage detail")

    tool = SubmitChangePlanTool(fail_to_save)
    with pytest.raises(ToolExecutionError) as error:
        await tool.invoke(ToolCall("call-1", SUBMIT_CHANGE_PLAN_TOOL, {"items": []}))
    assert error.value.explanation == "The change plan could not be saved."
