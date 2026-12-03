"""Apply an approved change plan item by item, durably and additively.

Execution follows prerequisite order (workspaces and Skills before the projects
and agents that reference them), but outcomes are reported in plan order. Each
item gets a deterministic resource identity derived from the plan and its key,
so a repeated or recovered approval can recognize its own earlier effect instead
of reporting a spurious conflict. Only creations run; a colliding existing
entity is a conflict and is left untouched.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aodev_core.change_plans import (
    PlanItemState,
    PlanJournalEntry,
    RegisteredWorkspace,
)
from aodev_core.domain import (
    Agent,
    AgentConfig,
    EffectiveSkill,
    Project,
    Skill,
    SkillContext,
)
from aodev_core.errors import (
    AgentConflict,
    AgentNotFound,
    ProjectConflict,
    SkillNameConflict,
)
from aodev_core.protocols import (
    AgentStore,
    ChangePlanStore,
    ProjectStore,
    RegisteredWorkspaceStore,
    SkillStore,
)
from aodev_core.skill_refs import SkillAttachment, SkillRef

from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_files import (
    DirectoryConflict,
    DirectoryPublicationError,
    directory_identity,
    publish_directory,
    require_root_identity,
)
from aodev_server.change_plans import (
    ChangePlan,
    CreateAgent,
    CreateProject,
    CreateSkill,
    CreateWorkspace,
    ExistingRef,
    PlanItemRef,
    QualifiedSkillRef,
)

CREATED = PlanItemState.CREATED
CONFLICT = PlanItemState.CONFLICT
FAILED = PlanItemState.FAILED
SKIPPED = PlanItemState.SKIPPED_DEPENDENCY
IN_PROGRESS = PlanItemState.IN_PROGRESS


@dataclass(frozen=True, slots=True)
class ApplicationRequest:
    """The trusted context used to apply an approved plan."""

    session_id: str
    agent: AgentConfig
    reviewer_id: str
    skill_context: SkillContext
    workspace_roots: Mapping[str, Path]
    registered_workspaces: tuple[RegisteredWorkspace, ...]
    visible_skills: tuple[EffectiveSkill, ...]


@dataclass(frozen=True, slots=True)
class PlanItemResult:
    key: str
    kind: str
    state: PlanItemState
    details: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class ChangePlanReport:
    plan_id: str
    items: tuple[PlanItemResult, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "items": [
                {
                    "key": item.key,
                    "kind": item.kind,
                    "state": item.state.value,
                    "details": dict(item.details),
                }
                for item in self.items
            ],
        }


def _dependencies(item: object) -> set[str]:
    deps: set[str] = set()
    workspace = getattr(item, "workspace", None)
    if isinstance(workspace, PlanItemRef):
        deps.add(workspace.key)
    if isinstance(item, CreateAgent):
        for link in item.skills:
            if isinstance(link, PlanItemRef):
                deps.add(link.key)
    return deps


def _execution_order(items: Sequence[object]) -> list[object]:
    """Order items so every referenced item precedes its dependents."""
    remaining = list(items)
    placed: set[str] = set()
    ordered: list[object] = []
    while remaining:
        progressed = False
        for item in list(remaining):
            if _dependencies(item) <= placed:
                ordered.append(item)
                placed.add(item.key)
                remaining.remove(item)
                progressed = True
        if not progressed:
            # Structural validation rejects invalid references, so a cycle
            # cannot occur; preserve plan order rather than looping forever.
            ordered.extend(remaining)
            break
    return ordered


class ChangePlanApplication:
    """Applies one approved plan into the store and host filesystem."""

    def __init__(
        self,
        *,
        store: ChangePlanStore,
        settings: ChangePlanSettings,
        clock,
        plan_id: str,
    ) -> None:
        if not isinstance(store, ProjectStore) or not isinstance(store, AgentStore):
            raise ValueError("the store cannot apply change plans")
        if not isinstance(store, SkillStore) or not isinstance(store, RegisteredWorkspaceStore):
            raise ValueError("the store cannot apply change plans")
        self._store = store
        self._settings = settings
        self._clock = clock
        self._plan_id = plan_id
        self._created_keys: set[str] = set()
        self._workspaces: dict[str, tuple[str, Path]] = {}
        self._skills: dict[str, str] = {}

    def _resource_id(self, key: str, kind: str) -> str:
        raw = f"{self._plan_id}\x1f{kind}\x1f{key}".encode()
        return hashlib.sha256(raw).hexdigest()[:24]

    async def apply(self, plan: ChangePlan, request: ApplicationRequest) -> ChangePlanReport:
        journal = await self._store.list_change_plan_items(self._plan_id)
        terminal: dict[str, PlanJournalEntry] = {}
        in_progress: set[str] = set()
        next_sequence: dict[str, int] = {}
        for entry in journal:
            next_sequence[entry.item_key] = max(
                next_sequence.get(entry.item_key, 0), entry.sequence + 1
            )
            if entry.state is IN_PROGRESS:
                in_progress.add(entry.item_key)
            else:
                terminal[entry.item_key] = entry

        by_key = {item.key: item for item in plan.items}
        results: dict[str, PlanItemResult] = {}

        for item in _execution_order(plan.items):
            key = item.key
            if key in terminal:
                state, details = terminal[key].state, json.loads(terminal[key].details_json)
                self._remember_created(key, by_key[key], state, details)
                results[key] = PlanItemResult(key, item.kind, state, details)
                continue
            missing = [dep for dep in _dependencies(item) if dep not in self._created_keys]
            if missing:
                results[key] = await self._record(
                    item,
                    SKIPPED,
                    {"missing": sorted(missing)},
                    next_sequence,
                )
                continue
            if not self._authorized(item, request):
                results[key] = await self._record(
                    item, FAILED, {"reason": "authority_revoked"}, next_sequence
                )
                continue
            recovering = key in in_progress
            if isinstance(item, (CreateWorkspace, CreateProject)) and not recovering:
                await self._record_in_progress(item, next_sequence)
            results[key] = await self._apply_item(item, request, recovering, next_sequence)
            self._remember_created(key, item, results[key].state, results[key].details)

        return ChangePlanReport(
            plan_id=self._plan_id,
            items=tuple(results[item.key] for item in plan.items),
        )

    def _remember_created(
        self,
        key: str,
        item: object,
        state: PlanItemState,
        details: Mapping[str, Any],
    ) -> None:
        if state is not CREATED:
            return
        self._created_keys.add(key)
        resource_id = details.get("resource_id")
        if isinstance(item, CreateWorkspace) and isinstance(resource_id, str):
            parent = self._settings.workspace_parent
            root = parent / item.directory if parent is not None else None
            if root is not None:
                self._workspaces[key] = (resource_id, root)
        if isinstance(item, CreateSkill) and isinstance(resource_id, str):
            self._skills[key] = resource_id

    async def _record(
        self,
        item: object,
        state: PlanItemState,
        details: Mapping[str, Any],
        next_sequence: dict[str, int],
    ) -> PlanItemResult:
        sequence = next_sequence.get(item.key, 0)
        await self._store.append_change_plan_item(
            PlanJournalEntry(
                plan_id=self._plan_id,
                item_key=item.key,
                sequence=sequence,
                state=state,
                details_json=json.dumps(dict(details), ensure_ascii=True, sort_keys=True),
            )
        )
        next_sequence[item.key] = sequence + 1
        return PlanItemResult(item.key, item.kind, state, details)

    async def _record_in_progress(self, item: object, next_sequence: dict[str, int]) -> None:
        sequence = next_sequence.get(item.key, 0)
        await self._store.append_change_plan_item(
            PlanJournalEntry(
                plan_id=self._plan_id,
                item_key=item.key,
                sequence=sequence,
                state=IN_PROGRESS,
                details_json=json.dumps({"phase": "publishing"}),
            )
        )
        next_sequence[item.key] = sequence + 1

    def _authorized(self, item: object, request: ApplicationRequest) -> bool:
        agent = request.agent
        if not agent.change_plans_enabled:
            return False
        global_grant = agent.workspace_id is None and agent.id in self._settings.global_proposer_ids
        eligible = request.skill_context.workspace_id
        scope_ok = eligible is not None and (
            agent.workspace_id is None or agent.workspace_id == eligible
        )

        def workspace_ok(workspace_id: str) -> bool:
            return scope_ok and workspace_id == eligible

        if isinstance(item, (CreateWorkspace, CreateSkill)):
            return global_grant
        if isinstance(item, CreateProject):
            workspace = item.workspace
            if isinstance(workspace, PlanItemRef):
                return True
            return isinstance(workspace, ExistingRef) and workspace_ok(workspace.id)
        if isinstance(item, CreateAgent):
            workspace = item.workspace
            if workspace is None:
                if not global_grant:
                    return False
            elif isinstance(workspace, ExistingRef):
                if not workspace_ok(workspace.id):
                    return False
            visible_ids = {skill.skill.id for skill in request.visible_skills}
            for link in item.skills:
                if isinstance(link, ExistingRef) and link.id not in visible_ids:
                    return False
                if isinstance(link, QualifiedSkillRef):
                    ref = SkillRef.parse(link.path)
                    if not ref.built_in and not ref.matches_scope(request.skill_context):
                        return False
            return True
        return True

    async def _apply_item(
        self,
        item: object,
        request: ApplicationRequest,
        recovering: bool,
        next_sequence: dict[str, int],
    ) -> PlanItemResult:
        if isinstance(item, CreateWorkspace):
            return await self._apply_workspace(item, request, recovering, next_sequence)
        if isinstance(item, CreateProject):
            return await self._apply_project(item, request, recovering, next_sequence)
        if isinstance(item, CreateSkill):
            return await self._apply_skill(item, next_sequence)
        assert isinstance(item, CreateAgent)
        return await self._apply_agent(item, request, next_sequence)

    async def _apply_workspace(
        self,
        item: CreateWorkspace,
        request: ApplicationRequest,
        recovering: bool,
        next_sequence: dict[str, int],
    ) -> PlanItemResult:
        resource_id = self._resource_id(item.key, "workspace")
        existings = await self._store.list_registered_workspaces()
        if any(workspace.id == resource_id for workspace in existings):
            return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)
        if any(workspace.name.strip() == item.name for workspace in existings):
            return await self._record(
                item, CONFLICT, {"reason": "workspace_name_conflict"}, next_sequence
            )
        parent = self._settings.workspace_parent
        if parent is None:
            return await self._record(
                item, FAILED, {"reason": "workspace_parent_missing"}, next_sequence
            )
        try:
            parent_identity = require_root_identity(parent)
            target = parent / item.directory
            existing_identity = directory_identity(target)
            if existing_identity is not None and not recovering:
                return await self._record(
                    item, CONFLICT, {"reason": "directory_exists"}, next_sequence
                )
            if existing_identity is not None:
                directory_identity_value = existing_identity
            else:
                directory_identity_value = publish_directory(
                    parent, item.directory, expected_root=parent_identity
                )
        except DirectoryConflict:
            return await self._record(item, CONFLICT, {"reason": "directory_exists"}, next_sequence)
        except DirectoryPublicationError as exc:
            return await self._record(item, FAILED, {"reason": exc.reason}, next_sequence)
        if not await self._store.create_registered_workspace(
            RegisteredWorkspace(
                id=resource_id,
                name=item.name,
                directory=item.directory,
                parent_path=str(parent),
                parent_identity=parent_identity,
                directory_identity=directory_identity_value,
            )
        ):
            return await self._record(
                item,
                FAILED,
                {
                    "reason": "workspace_registration_conflict",
                    "residual_directory": item.directory,
                },
                next_sequence,
            )
        return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)

    async def _apply_project(
        self,
        item: CreateProject,
        request: ApplicationRequest,
        recovering: bool,
        next_sequence: dict[str, int],
    ) -> PlanItemResult:
        resource_id = self._resource_id(item.key, "project")
        resolved = self._resolve_workspace(item.workspace, request)
        if resolved is None:
            return await self._record(
                item, FAILED, {"reason": "workspace_unavailable"}, next_sequence
            )
        workspace_id, root = resolved
        projects = await self._store.list_projects()
        if any(project.id == resource_id for project in projects):
            return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)
        if any(
            project.workspace_id == workspace_id and project.name.strip() == item.name
            for project in projects
        ):
            return await self._record(
                item, CONFLICT, {"reason": "project_name_conflict"}, next_sequence
            )
        directory: str | None = None
        if item.directory is not None:
            try:
                root_value = require_root_identity(root)
                target = root / item.directory
                existing_identity = directory_identity(target)
                if existing_identity is not None and not recovering:
                    return await self._record(
                        item, CONFLICT, {"reason": "directory_exists"}, next_sequence
                    )
                if existing_identity is None:
                    publish_directory(root, item.directory, expected_root=root_value)
                directory = str(target.resolve(strict=True))
            except DirectoryConflict:
                return await self._record(
                    item, CONFLICT, {"reason": "directory_exists"}, next_sequence
                )
            except (DirectoryPublicationError, OSError):
                return await self._record(
                    item, FAILED, {"reason": "directory_unavailable"}, next_sequence
                )
        try:
            await self._store.create_project(
                Project(resource_id, workspace_id, item.name, directory)
            )
        except ProjectConflict:
            return await self._record(
                item,
                CONFLICT,
                {
                    "reason": "project_conflict",
                    "residual_directory": item.directory,
                },
                next_sequence,
            )
        return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)

    async def _apply_skill(
        self, item: CreateSkill, next_sequence: dict[str, int]
    ) -> PlanItemResult:
        resource_id = self._resource_id(item.key, "skill")
        if any(skill.id == resource_id for skill in await self._store.list_skills()):
            return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)
        if await self._legacy_skill_selector(item.name):
            return await self._record(
                item, CONFLICT, {"reason": "legacy_attachment_conflict"}, next_sequence
            )
        try:
            await self._store.create_managed_skill(
                Skill(resource_id, item.name, item.description, item.body)
            )
        except SkillNameConflict:
            return await self._record(
                item, CONFLICT, {"reason": "skill_name_conflict"}, next_sequence
            )
        return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)

    async def _apply_agent(
        self,
        item: CreateAgent,
        request: ApplicationRequest,
        next_sequence: dict[str, int],
    ) -> PlanItemResult:
        resource_id = self._resource_id(item.key, "agent")
        try:
            await self._store.get_agent(resource_id)
        except AgentNotFound:
            pass
        else:
            return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)
        workspace_id: str | None = None
        if item.workspace is not None:
            resolved = self._resolve_workspace(item.workspace, request)
            if resolved is None:
                return await self._record(
                    item, FAILED, {"reason": "workspace_unavailable"}, next_sequence
                )
            workspace_id = resolved[0]
        attachments = self._attachments(item)
        if attachments is None:
            return await self._record(item, FAILED, {"reason": "skill_unavailable"}, next_sequence)
        agent = Agent(
            id=resource_id,
            name=item.name,
            system_prompt=item.system_prompt,
            backend_id=item.backend_id,
            model=item.model,
            workspace_id=workspace_id,
            capability_ceiling=("load_skill",) if attachments else (),
        ).with_skill_attachments(tuple(attachments))
        try:
            await self._store.create_agent(agent)
        except (AgentConflict, AgentNotFound):
            return await self._record(item, CONFLICT, {"reason": "agent_conflict"}, next_sequence)
        return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)

    def _attachments(self, item: CreateAgent) -> list[SkillAttachment] | None:
        attachments: list[SkillAttachment] = []
        for link in item.skills:
            if isinstance(link, PlanItemRef):
                managed_id = self._skills.get(link.key)
                if managed_id is None:
                    return None
                attachments.append(SkillAttachment(managed_id=managed_id))
            elif isinstance(link, ExistingRef):
                attachments.append(SkillAttachment(managed_id=link.id))
            else:
                attachments.append(SkillAttachment(ref=SkillRef.parse(link.path)))
        return attachments

    def _resolve_workspace(
        self, reference: object, request: ApplicationRequest
    ) -> tuple[str, Path] | None:
        if isinstance(reference, PlanItemRef):
            return self._workspaces.get(reference.key)
        if isinstance(reference, ExistingRef):
            root = request.workspace_roots.get(reference.id)
            if root is None:
                return None
            return reference.id, root
        return None

    async def _legacy_skill_selector(self, name: str) -> bool:
        names = {name.strip()}
        cursor: str | None = None
        while True:
            page = await self._store.list_agents(limit=200, cursor=cursor)
            for agent in page.items:
                if any(item.strip() in names for item in agent.skill_names):
                    return True
                if any(
                    attachment.ref is not None
                    and attachment.ref.legacy
                    and attachment.ref.name.strip() in names
                    for attachment in agent.ordered_skill_attachments
                ):
                    return True
            cursor = page.cursor
            if cursor is None:
                return False
