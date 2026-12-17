"""Apply an approved change plan item by item, durably and additively.

Execution follows prerequisite order (workspaces and Skills before the projects
and agents that reference them), but outcomes are reported in plan order. Each
item gets a deterministic resource identity derived from the plan and its key,
so a repeated or recovered approval can recognize its own earlier effect instead
of reporting a spurious conflict. Only creations run; a colliding existing
entity is a conflict and is left untouched.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

from aodev_core.change_plans import (
    DirectoryIdentity,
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
    StorageError,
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
    UnsafeDirectory,
    directory_identity,
    directory_target_exists,
    discard_staged_directory,
    publish_staged_directory,
    require_root_identity,
    stage_directory,
)
from aodev_server.change_plans import (
    ChangePlan,
    CreateAgent,
    CreateItem,
    CreateProject,
    CreateSkill,
    CreateWorkspace,
    ExistingRef,
    PlanItemRef,
    QualifiedSkillRef,
)
from aodev_server.filesystem_names import FilesystemNameError, validate_name
from aodev_server.projects import registered_workspace_roots

CREATED = PlanItemState.CREATED
CONFLICT = PlanItemState.CONFLICT
FAILED = PlanItemState.FAILED
SKIPPED = PlanItemState.SKIPPED_DEPENDENCY
IN_PROGRESS = PlanItemState.IN_PROGRESS


def _directory_naming_reason(root: Path, directory: str) -> str | None:
    """Return a naming failure reason for a directory value, or None when valid.

    Validates each component of the directory against the destination filesystem
    and reports the first naming violation without echoing the rejected value.
    """
    parts = [part for part in directory.split("/") if part not in ("", ".")]
    try:
        parent_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return None
    try:
        for part in parts:
            validate_name(part, parent_fd, field="directory", target="directory name")
    except FilesystemNameError:
        return "directory_name_invalid"
    finally:
        os.close(parent_fd)
    return None


@dataclass(frozen=True, slots=True)
class _DirectoryPublication:
    identity: DirectoryIdentity
    root_identity: DirectoryIdentity
    stage: str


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
    available_skill_refs: frozenset[SkillRef] | None = None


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


class ChangePlanPreviewItem(TypedDict):
    key: str
    state: Literal["no_conflict_detected", "conflict", "skipped_dependency", "unavailable"]
    reason: NotRequired[str]
    missing_dependencies: NotRequired[list[str]]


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


def _execution_order(items: Sequence[CreateItem]) -> list[CreateItem]:
    """Order items so every referenced item precedes its dependents."""
    remaining = list(items)
    placed: set[str] = set()
    ordered: list[CreateItem] = []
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
        self._workspaces: dict[str, tuple[str, Path, DirectoryIdentity]] = {}
        self._skills: dict[str, str] = {}

    def _resource_id(self, key: str, kind: str) -> str:
        raw = f"{self._plan_id}\x1f{kind}\x1f{key}".encode()
        return hashlib.sha256(raw).hexdigest()[:24]

    async def preview(
        self, plan: ChangePlan, request: ApplicationRequest
    ) -> list[ChangePlanPreviewItem]:
        """Assess currently visible targets without claiming or applying the plan."""
        results: dict[str, ChangePlanPreviewItem] = {}
        for item in _execution_order(plan.items):
            dependencies = _dependencies(item)
            missing = sorted(
                key
                for key in dependencies
                if results[key]["state"] in ("conflict", "skipped_dependency")
            )
            if missing:
                results[item.key] = {
                    "key": item.key,
                    "state": "skipped_dependency",
                    "missing_dependencies": missing,
                }
                continue
            if any(
                results[key]["state"] == "unavailable" for key in dependencies
            ) or not self._authorized(item, request):
                results[item.key] = {"key": item.key, "state": "unavailable"}
                continue
            results[item.key] = await self._preview_target(item, request)
        return [results[item.key] for item in plan.items]

    async def _preview_target(
        self, item: CreateItem, request: ApplicationRequest
    ) -> ChangePlanPreviewItem:
        key = item.key
        if isinstance(item, CreateWorkspace):
            workspaces = await self._store.list_registered_workspaces()
            if any(workspace.name.strip() == item.name for workspace in workspaces):
                return {"key": key, "state": "conflict", "reason": "workspace_name_conflict"}
            parent = self._settings.workspace_parent
            if parent is None:
                return {"key": key, "state": "unavailable"}
            return await self._preview_directory(key, parent, item.directory)

        if isinstance(item, CreateProject):
            if isinstance(item.workspace, PlanItemRef):
                # Its workspace has already been assessed and will start empty.
                return {"key": key, "state": "no_conflict_detected"}
            target = self._resolve_workspace(item.workspace, request)
            if target is None:
                return {"key": key, "state": "unavailable"}
            workspace_id, root, identity = target
            projects = await self._store.list_projects()
            if self._project_name_taken(projects, workspace_id, item.name):
                return {"key": key, "state": "conflict", "reason": "project_name_conflict"}
            if item.directory is not None:
                return await self._preview_directory(key, root, item.directory, identity)
            return {"key": key, "state": "no_conflict_detected"}

        if isinstance(item, CreateSkill):
            if await self._legacy_skill_selector(item.name):
                return {"key": key, "state": "conflict", "reason": "legacy_attachment_conflict"}
            if any(skill.name.strip() == item.name for skill in await self._store.list_skills()):
                return {"key": key, "state": "conflict", "reason": "skill_name_conflict"}
            return {"key": key, "state": "no_conflict_detected"}

        if (
            isinstance(item.workspace, ExistingRef)
            and self._resolve_workspace(item.workspace, request) is None
        ):
            return {"key": key, "state": "unavailable"}
        cursor = None
        while True:
            page = await self._store.list_agents(
                limit=200, cursor=cursor, workspace_id=request.skill_context.workspace_id
            )
            if any(not agent.archived and agent.name.strip() == item.name for agent in page.items):
                return {"key": key, "state": "conflict", "reason": "agent_conflict"}
            cursor = page.cursor
            if cursor is None:
                # Name uniqueness spans all workspaces. An absent visible match does not
                # authorize querying hidden scopes to distinguish absence from a collision.
                return {"key": key, "state": "unavailable"}

    @staticmethod
    async def _preview_directory(
        key: str, root: Path, relative: str, identity: DirectoryIdentity | None = None
    ) -> ChangePlanPreviewItem:
        def inspect() -> bool:
            expected = identity or require_root_identity(root)
            return directory_target_exists(root, relative, expected_root=expected)

        try:
            exists = await asyncio.to_thread(inspect)
        except (DirectoryPublicationError, OSError):
            return {"key": key, "state": "unavailable"}
        if exists:
            return {"key": key, "state": "conflict", "reason": "directory_exists"}
        return {"key": key, "state": "no_conflict_detected"}

    @staticmethod
    def _project_name_taken(projects: Sequence[Project], workspace_id: str, name: str) -> bool:
        return any(
            project.workspace_id == workspace_id and project.name.strip() == name
            for project in projects
        )

    async def apply(
        self,
        plan: ChangePlan,
        request: ApplicationRequest,
        *,
        check_backend: Callable[[CreateAgent], Awaitable[str | None]] | None = None,
    ) -> ChangePlanReport:
        journal = await self._store.list_change_plan_items(self._plan_id)
        terminal: dict[str, PlanJournalEntry] = {}
        publications: dict[str, _DirectoryPublication] = {}
        next_sequence: dict[str, int] = {}
        for entry in journal:
            next_sequence[entry.item_key] = max(
                next_sequence.get(entry.item_key, 0), entry.sequence + 1
            )
            if entry.state is IN_PROGRESS:
                details = json.loads(entry.details_json)
                if details.get("phase") == "staged":
                    publications[entry.item_key] = _DirectoryPublication(
                        DirectoryIdentity(details["device"], details["inode"]),
                        DirectoryIdentity(details["root_device"], details["root_inode"]),
                        details["stage"],
                    )
            else:
                terminal[entry.item_key] = entry

        by_key = {item.key: item for item in plan.items}
        results: dict[str, PlanItemResult] = {}

        for item in _execution_order(plan.items):
            key = item.key
            if key in terminal:
                state, details = terminal[key].state, json.loads(terminal[key].details_json)
                await self._remember_created(key, by_key[key], state, details)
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
            results[key] = await self._apply_item(
                item, request, publications.get(key), next_sequence, check_backend
            )
            await self._remember_created(key, item, results[key].state, results[key].details)

        return ChangePlanReport(
            plan_id=self._plan_id,
            items=tuple(results[item.key] for item in plan.items),
        )

    async def _remember_created(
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
            if parent is not None:
                records = await self._store.list_registered_workspaces()
                record = next((entry for entry in records if entry.id == resource_id), None)
                if record is not None:
                    root = registered_workspace_roots(parent, (record,)).get(resource_id)
                    if root is not None:
                        self._workspaces[key] = (resource_id, root, record.directory_identity)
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
        recorded = await self._store.append_change_plan_item(
            PlanJournalEntry(
                plan_id=self._plan_id,
                item_key=item.key,
                sequence=sequence,
                state=state,
                details_json=json.dumps(dict(details), ensure_ascii=False, sort_keys=True),
            )
        )
        if not recorded:
            raise StorageError("cannot record change plan item outcome")
        next_sequence[item.key] = sequence + 1
        return PlanItemResult(item.key, item.kind, state, details)

    async def _record_publication(
        self,
        item: CreateWorkspace | CreateProject,
        publication: _DirectoryPublication,
        next_sequence: dict[str, int],
    ) -> None:
        sequence = next_sequence.get(item.key, 0)
        recorded = await self._store.append_change_plan_item(
            PlanJournalEntry(
                plan_id=self._plan_id,
                item_key=item.key,
                sequence=sequence,
                state=IN_PROGRESS,
                details_json=json.dumps(
                    {
                        "phase": "staged",
                        "stage": publication.stage,
                        "device": publication.identity.device,
                        "inode": publication.identity.inode,
                        "root_device": publication.root_identity.device,
                        "root_inode": publication.root_identity.inode,
                    },
                    ensure_ascii=False,
                ),
            )
        )
        if not recorded:
            raise StorageError("cannot record change plan directory publication")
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
                    if request.available_skill_refs is not None:
                        if ref not in request.available_skill_refs:
                            return False
                        if ref.workspace_id is not None and workspace is not None:
                            target = self._resolve_workspace(workspace, request)
                            if target is None or target[0] != ref.workspace_id:
                                return False
                    elif not ref.built_in and not ref.matches_scope(request.skill_context):
                        return False
            return True
        return True

    async def _apply_item(
        self,
        item: object,
        request: ApplicationRequest,
        publication: _DirectoryPublication | None,
        next_sequence: dict[str, int],
        check_backend: Callable[[CreateAgent], Awaitable[str | None]] | None,
    ) -> PlanItemResult:
        if isinstance(item, CreateWorkspace):
            return await self._apply_workspace(item, publication, next_sequence)
        if isinstance(item, CreateProject):
            return await self._apply_project(item, request, publication, next_sequence)
        if isinstance(item, CreateSkill):
            return await self._apply_skill(item, next_sequence)
        assert isinstance(item, CreateAgent)
        return await self._apply_agent(item, request, next_sequence, check_backend)

    async def _publish_or_recover(
        self,
        item: CreateWorkspace | CreateProject,
        root: Path,
        root_identity: DirectoryIdentity,
        publication: _DirectoryPublication | None,
        next_sequence: dict[str, int],
    ) -> DirectoryIdentity:
        assert item.directory is not None
        if publication is not None and publication.root_identity != root_identity:
            raise UnsafeDirectory("trusted root changed since the directory was staged")
        target = root / item.directory
        existing = directory_identity(target)
        if existing is not None:
            if publication is None or publication.identity != existing:
                if publication is not None:
                    discard_staged_directory(
                        root,
                        item.directory,
                        expected_root=root_identity,
                        stage=publication.stage,
                        identity=publication.identity,
                    )
                raise DirectoryConflict("destination already exists")
            try:
                canonical = target.resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                raise UnsafeDirectory("published directory is unavailable") from exc
            if canonical != target or require_root_identity(root) != root_identity:
                raise UnsafeDirectory("published directory is no longer contained")
            return existing
        if publication is not None:
            try:
                return self._publish_stage(item.directory, root, root_identity, publication)
            except FileNotFoundError:
                # The staged entry disappeared. A new exclusive publication is safe.
                pass
        stage, identity = stage_directory(root, item.directory, expected_root=root_identity)
        publication = _DirectoryPublication(identity, root_identity, stage)
        try:
            await self._record_publication(item, publication, next_sequence)
        except BaseException:
            discard_staged_directory(
                root, item.directory, expected_root=root_identity, stage=stage, identity=identity
            )
            raise
        return self._publish_stage(item.directory, root, root_identity, publication)

    @staticmethod
    def _publish_stage(
        relative: str,
        root: Path,
        root_identity: DirectoryIdentity,
        publication: _DirectoryPublication,
    ) -> DirectoryIdentity:
        try:
            publish_staged_directory(
                root,
                relative,
                expected_root=root_identity,
                stage=publication.stage,
                identity=publication.identity,
            )
        except (DirectoryPublicationError, OSError):
            discard_staged_directory(
                root,
                relative,
                expected_root=root_identity,
                stage=publication.stage,
                identity=publication.identity,
            )
            raise
        return publication.identity

    async def _apply_workspace(
        self,
        item: CreateWorkspace,
        publication: _DirectoryPublication | None,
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
        naming_reason = _directory_naming_reason(parent, item.directory)
        if naming_reason is not None:
            return await self._record(item, FAILED, {"reason": naming_reason}, next_sequence)
        try:
            parent_identity = require_root_identity(parent)
            directory_identity_value = await self._publish_or_recover(
                item, parent, parent_identity, publication, next_sequence
            )
        except DirectoryConflict:
            return await self._record(item, CONFLICT, {"reason": "directory_exists"}, next_sequence)
        except (DirectoryPublicationError, OSError):
            return await self._record(
                item, FAILED, {"reason": "directory_unavailable"}, next_sequence
            )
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
        publication: _DirectoryPublication | None,
        next_sequence: dict[str, int],
    ) -> PlanItemResult:
        resource_id = self._resource_id(item.key, "project")
        resolved = self._resolve_workspace(item.workspace, request)
        if resolved is None:
            return await self._record(
                item, FAILED, {"reason": "workspace_unavailable"}, next_sequence
            )
        workspace_id, root, identity = resolved
        projects = await self._store.list_projects()
        if any(project.id == resource_id for project in projects):
            return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)
        if self._project_name_taken(projects, workspace_id, item.name):
            return await self._record(
                item, CONFLICT, {"reason": "project_name_conflict"}, next_sequence
            )
        directory: str | None = None
        if item.directory is not None:
            naming_reason = _directory_naming_reason(root, item.directory)
            if naming_reason is not None:
                return await self._record(item, FAILED, {"reason": naming_reason}, next_sequence)
            try:
                root_value = identity or require_root_identity(root)
                target = root / item.directory
                await self._publish_or_recover(item, root, root_value, publication, next_sequence)
                directory = str(target)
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
        description = item.description if item.description.strip() else item.name
        try:
            await self._store.create_managed_skill(
                Skill(resource_id, item.name, description, item.body)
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
        check_backend: Callable[[CreateAgent], Awaitable[str | None]] | None,
    ) -> PlanItemResult:
        resource_id = self._resource_id(item.key, "agent")
        try:
            await self._store.get_agent(resource_id)
        except AgentNotFound:
            pass
        else:
            return await self._record(item, CREATED, {"resource_id": resource_id}, next_sequence)
        if check_backend is not None and (issue := await check_backend(item)) is not None:
            return await self._record(item, FAILED, {"reason": issue}, next_sequence)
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
    ) -> tuple[str, Path, DirectoryIdentity | None] | None:
        if isinstance(reference, PlanItemRef):
            workspace = self._workspaces.get(reference.key)
            if workspace is None or directory_identity(workspace[1]) != workspace[2]:
                return None
            return workspace
        if isinstance(reference, ExistingRef):
            root = request.workspace_roots.get(reference.id)
            if root is None:
                return None
            record = next(
                (entry for entry in request.registered_workspaces if entry.id == reference.id), None
            )
            if record is not None and directory_identity(root) != record.directory_identity:
                return None
            return reference.id, root, None if record is None else record.directory_identity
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
