"""Session-bound read models for the optional system information tools.

The reader is deliberately small and read-only. It resolves one scope from the
running session and the turn's durable Agent, then narrows every list and
lookup to global records plus the one workspace that scope may see.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from aodev_core.agent_roles import AgentRole, RoleId
from aodev_core.domain import (
    Agent,
    AgentConfig,
    BackendConfig,
    MemoryContext,
    Project,
    Session,
    Skill,
    SkillContext,
)
from aodev_core.errors import AgentNotFound, BackendError, ProjectNotFound, RoleNotFound
from aodev_core.memory import ContextualMemoryCounts, MemoryService
from aodev_core.protocols import (
    AgentRoleStore,
    BackendModelCatalog,
    ManagedSkillStore,
    ProjectManagementStore,
    SessionStore,
)
from aodev_core.skill_context import SkillCandidate, visible_in_context
from aodev_core.skill_refs import SkillRef, built_in_skill_path

from aodev_server.config_redaction import redact_url_credentials
from aodev_server.integrations import IntegrationView
from aodev_server.kanban_tools import BOARD_GUIDES
from aodev_server.projects import _available_workspace, resolve_project_directory
from aodev_server.skill_discovery import discover_built_in_skills, discover_skills

GUIDE_SKILL_NAMES = frozenset(
    {
        *BOARD_GUIDES,
        "using-memory",
        "asking-the-user",
        "using-linear",
        "using-blender",
        "understanding-aodev",
        "configuring-agents-and-skills",
        "working-with-projects-and-workspaces",
        "configuring-memory",
        "configuring-integrations-and-capabilities",
    }
)


@dataclass(frozen=True, slots=True)
class InspectionScope:
    """The single workspace and optional project an inspection turn may read."""

    agent_id: str
    workspace_id: str | None = None
    workspace_root: Path | None = None
    project_id: str | None = None
    project_root: Path | None = None
    project_alias_id: str | None = None
    user_id: str = "local-human"

    @property
    def skill_context(self) -> SkillContext:
        return SkillContext(
            self.workspace_id,
            str(self.workspace_root) if self.workspace_root is not None else None,
            self.project_id,
            str(self.project_root) if self.project_root is not None else None,
            self.project_alias_id,
        )


@dataclass(frozen=True, slots=True)
class PageView:
    items: tuple[Any, ...]
    next_cursor: str | None

    def __bool__(self) -> bool:
        return bool(self.items)


@dataclass(frozen=True, slots=True)
class WorkspaceView:
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class SkillView:
    skill: Skill
    skill_ref: str
    origin: str
    effective: bool
    available: bool
    legacy_scope: bool = False


async def build_inspection_scope(
    store: SessionStore,
    session: Session,
    agent: Agent,
    default: SkillContext,
    workspace_roots: Mapping[str, Path],
    *,
    user_id: str = "local-human",
) -> InspectionScope:
    """Resolve the session's workspace and project, or fall back to global-only.

    A project session owns its workspace through the stored project. A
    directoryless or unavailable project keeps its identity when the owning
    workspace is still available, matching the live Skill fallback. A missing
    project or unavailable workspace never inherits another workspace.
    """

    project: Project | None = None
    if session.project_id is not None:
        if not isinstance(store, ProjectManagementStore):
            return InspectionScope(agent.id, user_id=user_id)
        try:
            project = await store.get_project(session.project_id)
        except ProjectNotFound:
            return InspectionScope(agent.id, user_id=user_id)

    if project is not None:
        workspace_id = project.workspace_id
        project_id = project.id
        project_alias = project.legacy_scope_id
        directory = project.directory
    else:
        workspace_id = default.workspace_id
        project_id = None
        project_alias = None
        directory = None

    if agent.workspace_id is not None and agent.workspace_id != workspace_id:
        return InspectionScope(agent.id, user_id=user_id)
    root = workspace_roots.get(workspace_id) if workspace_id is not None else None
    if workspace_id is None or root is None or not _available_workspace(root):
        return InspectionScope(agent.id, user_id=user_id)

    project_root = None
    if directory is not None:
        try:
            project_root = resolve_project_directory(directory, root)
        except ValueError:
            # The association survives a disappearing directory.
            project_root = None
    return InspectionScope(
        agent_id=agent.id,
        workspace_id=workspace_id,
        workspace_root=root,
        project_id=project_id,
        project_root=project_root,
        project_alias_id=project_alias,
        user_id=user_id,
    )


class SystemInspectionReader:
    """Scoped, paginated reads used by the system information tools."""

    def __init__(
        self,
        store: SessionStore,
        scope: InspectionScope,
        *,
        built_in_roots: tuple[Path, ...] = (),
        memory: MemoryService | None = None,
    ) -> None:
        self._store = store
        self.scope = scope
        self._built_in_roots = built_in_roots
        self._memory = memory

    # -- Agents ---------------------------------------------------------

    async def list_agents(self, *, limit: int = 20, cursor: str | None = None) -> PageView[Agent]:
        page = await self._store.list_agents(
            limit=limit, cursor=cursor, workspace_id=self.scope.workspace_id
        )
        return PageView(page.items, page.cursor)

    async def get_agent(self, agent_id: str) -> Agent | None:
        try:
            agent = await self._store.get_agent(agent_id)
        except AgentNotFound:
            return None
        if not agent.is_eligible_in_workspace(self.scope.workspace_id):
            return None
        return agent

    async def list_roles(
        self, *, limit: int, cursor: str | None, include_archived: bool
    ) -> PageView[AgentRole]:
        if not isinstance(self._store, AgentRoleStore):
            return PageView((), None)
        page = await self._store.list_roles(limit, cursor, include_archived=include_archived)
        return PageView(page.items, page.cursor)

    async def get_role(self, role_id: str) -> AgentRole | None:
        if not isinstance(self._store, AgentRoleStore):
            return None
        try:
            return await self._store.get_role(RoleId(role_id))
        except RoleNotFound:
            return None

    async def role_assignments(self, role_id: RoleId, cursor: str | None) -> PageView:
        if not isinstance(self._store, AgentRoleStore):
            return PageView((), None)
        visible = []
        while len(visible) <= 20:
            page = await self._store.list_role_agents(role_id, 50, cursor)
            for agent in page.items:
                if agent.workspace_id in {None, self.scope.workspace_id}:
                    visible.append(agent)
            if page.cursor is None:
                break
            cursor = page.cursor
        items = tuple(visible[:20])
        return PageView(items, items[-1].id if len(visible) > len(items) else None)

    # -- Workspaces -----------------------------------------------------

    async def list_workspaces(
        self, *, limit: int = 20, cursor: str | None = None
    ) -> PageView[WorkspaceView]:
        if self.scope.workspace_id is None or self.scope.workspace_root is None:
            return PageView((), None)
        workspace = WorkspaceView(
            id=self.scope.workspace_id,
            label=self.scope.workspace_root.name or self.scope.workspace_id,
        )
        return _page_by_key((workspace,), limit=limit, cursor=cursor, key=lambda item: item.id)

    async def get_workspace(self, workspace_id: str) -> WorkspaceView | None:
        page = await self.list_workspaces(limit=1, cursor=None)
        return next((item for item in page.items if item.id == workspace_id), None)

    # -- Projects -------------------------------------------------------

    async def list_projects(
        self, *, limit: int = 20, cursor: str | None = None
    ) -> PageView[Project]:
        if self.scope.workspace_id is None or not isinstance(self._store, ProjectManagementStore):
            return PageView((), None)
        page = await self._store.list_projects_page(
            self.scope.workspace_id, limit=limit, cursor=cursor
        )
        return PageView(page.items, page.cursor)

    async def get_project(self, project_id: str) -> Project | None:
        if self.scope.workspace_id is None or not isinstance(self._store, ProjectManagementStore):
            return None
        try:
            return await self._store.get_project(project_id, workspace_id=self.scope.workspace_id)
        except ProjectNotFound:
            return None

    # -- Skills ---------------------------------------------------------

    async def list_skills(
        self, *, limit: int = 20, cursor: str | None = None
    ) -> PageView[SkillView]:
        candidates = await self._skill_candidates()
        views = _skill_views(candidates)
        return _page_by_key(
            tuple(sorted(views, key=lambda item: item.skill_ref)),
            limit=limit,
            cursor=cursor,
            key=lambda item: item.skill_ref,
        )

    async def get_skill(self, skill_ref: str) -> SkillView | None:
        try:
            reference = SkillRef.parse(skill_ref)
        except ValueError:
            return None
        if reference.workspace_id is not None and (
            reference.workspace_id != self.scope.workspace_id
        ):
            return None
        if reference.project_id is not None and (
            reference.project_id not in {self.scope.project_id, self.scope.project_alias_id}
        ):
            return None
        page = await self.list_skills(limit=200, cursor=None)
        # A larger catalog may need more than one internal page.
        while page.next_cursor is not None:
            if found := next((item for item in page.items if item.skill_ref == skill_ref), None):
                return found
            page = await self.list_skills(limit=200, cursor=page.next_cursor)
        return next((item for item in page.items if item.skill_ref == skill_ref), None)

    async def _skill_candidates(self) -> tuple[SkillCandidate, ...]:
        context = self.scope.skill_context
        candidates: list[SkillCandidate] = []
        if isinstance(self._store, ManagedSkillStore):
            managed = await self._store.list_skills()
            candidates.extend(
                SkillCandidate(skill, "global") for skill in managed if skill.name.strip()
            )

        if self.scope.workspace_root is not None:
            candidates.extend(
                discover_skills(
                    self.scope.workspace_root,
                    origin="workspace",
                    workspace_id=self.scope.workspace_id,
                )
            )
            if self.scope.project_root is not None:
                candidates.extend(
                    discover_skills(
                        self.scope.project_root,
                        origin="project",
                        workspace_id=self.scope.workspace_id,
                        project_id=self.scope.project_id,
                        within=self.scope.workspace_root,
                    )
                )
        if self._built_in_roots:
            candidates.extend(
                candidate
                for candidate in await asyncio.to_thread(
                    discover_built_in_skills, self._built_in_roots
                )
                if candidate.skill.name.strip() not in GUIDE_SKILL_NAMES
            )

        visible = tuple(
            candidate for candidate in candidates if visible_in_context(candidate, context)
        )
        return visible

    def managed_ref(self, skill: Skill) -> str:
        return str(SkillRef(skill.name.strip(), managed_id=skill.id))

    # -- Memory ---------------------------------------------------------

    async def memory_counts(self) -> ContextualMemoryCounts | None:
        if self._memory is None:
            return None
        return await self._memory.contextual_counts(
            MemoryContext(
                workspace_id=self.scope.workspace_id,
                project_id=self.scope.project_id,
                agent_id=self.scope.agent_id,
                user_id=self.scope.user_id,
            )
        )


def _skill_views(candidates: tuple[SkillCandidate, ...]) -> tuple[SkillView, ...]:
    by_name: dict[str, list[SkillCandidate]] = {}
    for candidate in candidates:
        by_name.setdefault(candidate.skill.name.strip(), []).append(candidate)
    rank = {"built-in": 0, "global": 1, "workspace": 2, "project": 3}
    winners: dict[int, SkillCandidate] = {}
    for name_candidates in by_name.values():
        winner = min(
            name_candidates,
            key=lambda item: (-rank[item.origin], item.skill.id),
        )
        winners[id(winner)] = winner

    views: list[SkillView] = []
    for candidate in candidates:
        skill = candidate.skill
        if candidate.origin == "global":
            skill_ref = str(SkillRef(skill.name.strip(), managed_id=skill.id))
        elif candidate.origin == "built-in":
            skill_ref = built_in_skill_path(skill.name.strip())
        elif candidate.origin == "workspace":
            skill_ref = str(SkillRef(skill.name.strip(), workspace_id=candidate.workspace_id))
        else:
            skill_ref = str(
                SkillRef(
                    skill.name.strip(),
                    workspace_id=candidate.workspace_id,
                    project_id=candidate.project_id,
                )
            )
        views.append(
            SkillView(
                skill=skill,
                skill_ref=skill_ref,
                origin=candidate.origin,
                effective=winners.get(id(candidate)) is candidate,
                available=True,
            )
        )
    return tuple(views)


def setting_path(path: tuple[str, ...]) -> str:
    return ".".join(path)


def _page_by_key(items: tuple[Any, ...], *, limit: int, cursor: str | None, key) -> PageView:
    if not 1 <= limit <= 200:
        raise ValueError("page limit must be between 1 and 200")
    ordered = tuple(sorted(items, key=key))
    start = 0
    if cursor is not None:
        start = next(
            (index for index, item in enumerate(ordered) if key(item) > cursor),
            len(ordered),
        )
    page = ordered[start : start + limit]
    next_cursor = key(page[-1]) if len(ordered) > start + limit else None
    return PageView(page, next_cursor)


class IntegrationReader(Protocol):
    async def list(self) -> list[IntegrationView]: ...


@dataclass(frozen=True, slots=True)
class IntegrationProjection:
    id: str
    name: str
    status: Literal["needs_api_key", "ready", "credential_unavailable"]
    has_api_key: bool


@dataclass(frozen=True, slots=True)
class BackendProjection:
    id: str
    kind: str
    model: str | None
    enabled: bool
    supports_model_catalog: bool


@dataclass(frozen=True, slots=True)
class CapabilityProjection:
    server: tuple[str, ...]
    agent_integrations: tuple[str, ...]
    agent_memory_tools: tuple[str, ...]


ModelCatalogStatus = Literal["ok", "empty", "unsupported", "disabled", "unavailable"]


@dataclass(frozen=True, slots=True)
class ModelCatalogProjection:
    backend_id: str
    status: ModelCatalogStatus
    models: tuple[str, ...]
    configured_model: str | None = None


class SystemCatalogReader:
    """Safe global projections over existing backend and integration services."""

    def __init__(
        self,
        *,
        backends: Mapping[str, object],
        configs: Mapping[str, BackendConfig],
        catalog_backend_ids: set[str] | frozenset[str],
        capabilities: tuple[str, ...],
        agent: AgentConfig | None = None,
        integrations: IntegrationReader | None = None,
    ) -> None:
        self._backends = backends
        self._configs = configs
        self._catalog_backend_ids = set(catalog_backend_ids)
        self._capabilities = capabilities
        self._agent = agent
        self._integrations = integrations

    async def list_backends(self) -> tuple[BackendProjection, ...]:
        return tuple(
            BackendProjection(
                id=config.id,
                kind=config.kind,
                model=_safe_model(config.params.get("model")),
                enabled=config.enabled,
                supports_model_catalog=config.id in self._catalog_backend_ids,
            )
            for config in sorted(self._configs.values(), key=lambda item: item.id)
        )

    async def get_backend(self, backend_id: str) -> BackendProjection | None:
        return next((item for item in await self.list_backends() if item.id == backend_id), None)

    async def list_integrations(self) -> tuple[IntegrationProjection, ...]:
        if self._integrations is None:
            return ()
        return tuple(
            IntegrationProjection(
                id=view.id,
                name=view.name,
                status=view.status,
                has_api_key=view.has_api_key,
            )
            for view in sorted(await self._integrations.list(), key=lambda item: item.id)
        )

    async def get_integration(self, integration_id: str) -> IntegrationProjection | None:
        return next(
            (item for item in await self.list_integrations() if item.id == integration_id),
            None,
        )

    def capabilities(self) -> CapabilityProjection:
        agent = self._agent
        return CapabilityProjection(
            server=self._capabilities,
            agent_integrations=agent.integration_ids if agent is not None else (),
            agent_memory_tools=agent.memory_tools if agent is not None else (),
        )

    async def list_models(
        self, backend_id: str, *, deadline_seconds: float = 5.0
    ) -> ModelCatalogProjection:
        config = self._configs.get(backend_id)
        if config is None or backend_id not in self._catalog_backend_ids:
            return ModelCatalogProjection(backend_id, "unsupported", ())
        configured_model = _safe_model(config.params.get("model"))
        if not config.enabled:
            return ModelCatalogProjection(
                backend_id, "disabled", (), configured_model=configured_model
            )
        backend = self._backends.get(backend_id)
        if backend is None:
            return ModelCatalogProjection(backend_id, "unavailable", ())
        if not isinstance(backend, BackendModelCatalog):
            return ModelCatalogProjection(backend_id, "unsupported", ())
        try:
            models = await asyncio.wait_for(backend.list_models(), timeout=deadline_seconds)
        except (TimeoutError, BackendError):
            return ModelCatalogProjection(backend_id, "unavailable", ())
        except Exception:  # noqa: BLE001 - bounded status without diagnostics
            return ModelCatalogProjection(backend_id, "unavailable", ())
        safe = tuple(
            sorted(
                {
                    item
                    for item in models
                    if isinstance(item, str)
                    and item
                    and not _has_control_characters(item)
                    and _safe_identifier(item) == item
                }
            )
        )
        return ModelCatalogProjection(
            backend_id,
            "ok" if safe else "empty",
            safe,
            configured_model=configured_model,
        )


def _has_control_characters(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def _safe_identifier(value: str) -> str:
    from aodev_core.memory_redaction import redact_memory_text

    redacted, _ = redact_memory_text(value)
    return redact_url_credentials(redacted)


def _safe_model(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value if _safe_identifier(value) == value else None
