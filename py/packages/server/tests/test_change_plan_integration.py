"""End-to-end internal flow: scripted Agent proposes, human reviews and applies.

The proposer submits a plan through its turn (``submit_change_plan``), the bound
local human applies it, the databases are reopened, and the same approval is
repeated. Outcomes must be stable, the resources must be registered, and the
created Agents' Skill links must resolve.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from aodev_core.change_plans import ChangePlanStatus
from aodev_core.domain import (
    Agent,
    Capabilities,
    Done,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallChunk,
    ToolMode,
    UserMessage,
)
from aodev_core.runtime import Uuid4IdGenerator
from aodev_server.change_plan_application import ApplicationRequest
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_service import ChangePlanService
from aodev_server.config import ServerSettings
from aodev_server.runtime.turn_runner import TurnRunner
from aodev_store import SqliteSessionStore

REVIEWER = "local-human"


class _Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class _NoTools:
    def get(self, name):
        raise LookupError(name)

    def author_for(self, name):
        raise LookupError(name)

    def specs(self):
        return ()


class _Backend:
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    async def aclose(self) -> None:
        return None

    async def stream(self, request):  # pragma: no cover - unused
        if False:
            yield


class _SubmitBackend:
    """Submits the plan once, then replies with text."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(self, plan: dict) -> None:
        self._plan = plan
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        if len(self.requests) == 1:
            yield ToolCallChunk(
                ToolCall(id="submit-1", name="submit_change_plan", arguments=self._plan)
            )
        else:
            yield TextDelta("prepared")
        yield Done()


def _settings() -> ServerSettings:
    return ServerSettings(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=(),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=1000,
        max_events_per_turn=100_000,
        max_request_bytes=1_048_576,
        cancel_wait_seconds=5,
        shutdown_grace_seconds=10,
    )


def _plan() -> dict:
    return {
        "items": [
            {"kind": "workspace", "key": "W", "name": "Team", "directory": "teams/team"},
            {
                "kind": "project",
                "key": "P1",
                "name": "Alpha",
                "workspace": {"kind": "item", "key": "W"},
                "directory": "projects/alpha",
            },
            {
                "kind": "project",
                "key": "P2",
                "name": "Beta",
                "workspace": {"kind": "item", "key": "W"},
                "directory": "projects/beta",
            },
            {"kind": "skill", "key": "S", "name": "Guide", "body": "Use the guide."},
            {
                "kind": "agent",
                "key": "A1",
                "name": "Helper",
                "backend_id": "stub",
                "workspace": {"kind": "item", "key": "W"},
                "skills": [{"kind": "item", "key": "S"}],
            },
            {
                "kind": "agent",
                "key": "A2",
                "name": "Scout",
                "backend_id": "stub",
                "workspace": {"kind": "item", "key": "W"},
            },
        ]
    }


async def _terminal(runner: TurnRunner, turn_id: str) -> str:
    deadline = asyncio.get_event_loop().time() + 5.0
    while True:
        turn = await runner.get_turn(turn_id)
        if turn is not None and turn.status != "running":
            return turn.status
        if asyncio.get_event_loop().time() > deadline:
            raise AssertionError("turn did not finish")
        await asyncio.sleep(0.01)


def _service(store, parent: Path) -> ChangePlanService:
    return ChangePlanService(
        store=store,
        settings=ChangePlanSettings(
            workspace_parent=parent,
            global_proposer_ids=frozenset({"proposer"}),
        ),
        backends={"stub": _Backend()},
        backend_models={"stub": None},
        clock=_Clock(),
        ids=Uuid4IdGenerator(),
    )


async def test_scripted_proposer_flow_is_stable_and_registers_resources(tmp_path):
    from aodev_core.domain import SkillContext

    path = tmp_path / "sessions.db"
    parent = tmp_path / "host"
    parent.mkdir()
    store = SqliteSessionStore(path)
    proposer = await store.create_agent(
        Agent("proposer", "Proposer", backend_id="stub", change_plans_enabled=True)
    )
    session = await store.create_for_agent(proposer.id)

    runner = TurnRunner(
        store=store,
        turn_store=store,
        backends={"stub": _SubmitBackend(_plan())},
        tools=_NoTools(),
        change_plan_settings=ChangePlanSettings(
            workspace_parent=parent,
            global_proposer_ids=frozenset({"proposer"}),
        ),
        change_plans_enabled=True,
        backend_models={"stub": None},
        clock=_Clock(),
        ids=Uuid4IdGenerator(),
        settings=_settings(),
    )
    turn = await runner.start_turn(
        session.id, UserMessage(id="msg-1", content=(TextPart("set it up"),))
    )
    assert await _terminal(runner, turn.id) == "finished"

    service = _service(store, parent)
    pending = await service.list_pending(session.id, REVIEWER)
    assert len(pending) == 1
    plan_id = pending[0].id
    # The reviewer can read the stored plan before approving.
    assert "Team" in service.review_text(pending[0])

    proposer_config = (await store.get(session.id)).agent
    request = ApplicationRequest(
        session_id=session.id,
        agent=proposer_config,
        reviewer_id=REVIEWER,
        skill_context=SkillContext(),
        workspace_roots={},
        registered_workspaces=(),
        visible_skills=(),
    )
    first = await service.apply(plan_id, request)
    assert {item.key: item.state.value for item in first.items} == {
        "W": "created",
        "P1": "created",
        "P2": "created",
        "S": "created",
        "A1": "created",
        "A2": "created",
    }

    workspaces = await store.list_registered_workspaces()
    assert len(workspaces) == 1 and workspaces[0].name == "Team"
    workspace_id = workspaces[0].id
    root = parent / "teams/team"
    assert root.is_dir()

    projects = {project.name: project for project in await store.list_projects()}
    assert set(projects) == {"Alpha", "Beta"}
    assert all(project.workspace_id == workspace_id for project in projects.values())
    assert (root / "projects/alpha").is_dir() and (root / "projects/beta").is_dir()

    skills = await store.list_skills()
    assert [skill.name for skill in skills] == ["Guide"]
    guide_id = skills[0].id

    a1 = next(item.details["resource_id"] for item in first.items if item.key == "A1")
    a2 = next(item.details["resource_id"] for item in first.items if item.key == "A2")
    helper = await store.get_agent(a1)
    scout = await store.get_agent(a2)
    for scoped in (helper, scout):
        assert scoped.workspace_id == workspace_id
        assert scoped.capability_ceiling == (("load_skill",) if scoped.skill_ids else ())
    # The Helper's managed Skill link is usable: it names the created Skill.
    assert helper.skill_ids == (guide_id,)
    assert (await store.get_skill(guide_id)).name == "Guide"

    # Reopen every database and repeat the same approval with the bound human.
    reopened = SqliteSessionStore(path)
    service2 = _service(reopened, parent)
    assert [plan.id for plan in await service2.list_pending(session.id, REVIEWER)] == [plan_id]
    request2 = replace(request, agent=(await reopened.get(session.id)).agent)
    second = await service2.apply(plan_id, request2)
    assert second.as_dict() == first.as_dict()
    events = await reopened.list_change_plan_events(session.id, REVIEWER, after=0)
    assert events is not None
    assert [(event.plan_id, event.status) for event in events] == [
        (plan_id, ChangePlanStatus.PENDING_REVIEW),
        (plan_id, ChangePlanStatus.APPLIED),
    ]

    # A foreign identity cannot apply the plan.
    assert await service2.apply(plan_id, replace(request2, reviewer_id="intruder")) is None

    # Stable resources: nothing was duplicated by the repeated approval.
    assert len(await reopened.list_registered_workspaces()) == 1
    assert len(await reopened.list_projects()) == 2
    assert len(await reopened.list_skills()) == 1
    assert len((await reopened.list_agents(limit=200, workspace_id=workspace_id)).items) == 3
