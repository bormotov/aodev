"""HTTP operations and representations for the optional agent-roles capability."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, replace
from importlib.metadata import version
from typing import Any

from aodev_core.agent_roles import (
    OPAQUE_ID,
    ORDERED_GROUPS,
    AgentRole,
    AgentRoleSettings,
    AgentSettingValues,
    RoleId,
)
from aodev_core.domain import Agent, Skill
from aodev_core.errors import RoleArchived, RoleInUse, RoleNameConflict, RoleNotFound, SkillNotFound
from aodev_core.protocols import AgentRoleStore, IdGenerator
from aodev_store.mcp import McpRecordNotFound
from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from aodev_server.agent_defaults import AgentDefaultsCatalog
from aodev_server.agent_role_settings import (
    SkillSettingKeys,
    capture_settings,
    legacy_agent_settings,
    project_settings,
)
from aodev_server.api.models.agent_defaults import AgentDefaults
from aodev_server.api.models.agent_settings import AgentSettings
from aodev_server.api.models.role import Role
from aodev_server.api.models.role_agent_page import RoleAgentPage
from aodev_server.api.models.role_create import RoleCreate
from aodev_server.api.models.role_duplicate import RoleDuplicate
from aodev_server.api.models.role_page import RolePage
from aodev_server.api.models.role_patch import RolePatch
from aodev_server.api.models.role_restore import RoleRestore

ROLE_PROBLEMS = {
    RoleNotFound: (404, "role_not_found", "Role not found"),
    RoleArchived: (409, "role_archived", "Role archived"),
    RoleNameConflict: (409, "role_name_conflict", "Role name conflict"),
    RoleInUse: (409, "role_in_use", "Role in use"),
    SkillNotFound: (404, "skill_not_found", "Skill not found"),
}
ROLE_ERRORS = tuple(ROLE_PROBLEMS)
LEGACY_FIELDS = frozenset(
    {
        "skill_ids",
        "skill_refs",
        "memory_tools",
        "integration_ids",
        "memory_save_on_events",
        "system_information_enabled",
        "delegation",
    }
)


def dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_unset=True)


def validate_executor_leaves(raw: Mapping[str, Any]) -> None:
    overrides = raw.get("overrides")
    executors = overrides.get("delegation_executors") if isinstance(overrides, dict) else None
    if isinstance(executors, dict) and any(
        value is not False and value is not None and not isinstance(value, str)
        for value in executors.values()
    ):
        raise ValueError("Executor overrides must be descriptions, false or null")


def settings_patch(raw: Mapping[str, Any], keys: SkillSettingKeys) -> dict[str, Any]:
    """Normalize Skill identities while preserving individual reset leaves."""
    if "overrides" in raw and raw["overrides"] is None:
        raise ValueError("overrides must be an object")
    updates = dict(raw.get("overrides", {}))
    if isinstance(updates.get("skills"), dict):
        skills = {keys.storage_key(path): value for path, value in updates["skills"].items()}
        if len(skills) != len(updates["skills"]):
            raise ValueError("Skill references must identify distinct Skills")
        updates["skills"] = skills
    return updates


def apply_settings(
    base: AgentRoleSettings, raw: Mapping[str, Any], keys: SkillSettingKeys
) -> AgentRoleSettings:
    updates = settings_patch(raw, keys)
    role_id = raw.get("role_id", base.role_id)
    return AgentRoleSettings(
        role_id=RoleId(role_id) if role_id is not None else None,
        overrides=base.overrides.patch(updates),
        order=base.order.reset(updates),
    )


def setting_order(values: AgentSettingValues) -> dict[str, list[str]]:
    return {group: list(values.enabled(group)) for group in ORDERED_GROUPS}


def defaults_dto(values: AgentSettingValues, workspace_id: str | None) -> dict[str, Any]:
    return dump(
        AgentDefaults.model_validate(
            {
                "version": version("aodev-server"),
                "workspace_id": workspace_id,
                "values": values.to_dict(),
                "order": setting_order(values),
            }
        )
    )


def agent_configuration(
    agent: Agent, defaults: AgentSettingValues, managed: tuple[Skill, ...]
) -> tuple[Agent, dict[str, Any]]:
    """Project resolved legacy selections and generate the layered response."""
    keys = SkillSettingKeys.from_skills(managed)
    settings = agent.role_settings or legacy_agent_settings(agent, defaults, keys)
    role = agent.role
    snapshot = capture_settings(defaults, role, settings, keys)
    effective = keys.display(snapshot.effective)
    inherited_event_policy = settings.overrides.memory_save_on_events is None and (
        role is None or role.overrides.memory_save_on_events is None
    )
    if agent.role_settings is not None:
        agent = replace(
            agent.with_skill_attachments(
                keys.attachments(snapshot.effective, agent.ordered_skill_attachments)
            ),
            **project_settings(snapshot.effective, inherited_event_policy=inherited_event_policy),
        )
    result = AgentSettings.model_validate(
        {
            "role_id": settings.role_id,
            "role_name": role.name if role is not None else None,
            "defaults": defaults_dto(defaults, agent.workspace_id),
            "role_overrides": keys.display(role.overrides).to_dict() if role is not None else None,
            "role_values": keys.display(snapshot.role_values).to_dict()
            if snapshot.role_values is not None
            else None,
            "overrides": keys.display(settings.overrides).to_dict(),
            "effective": effective.to_dict(),
            "order": setting_order(effective),
        }
    )
    return agent, dump(result)


class RoleRoutes:
    def __init__(
        self,
        roles: AgentRoleStore,
        catalog: AgentDefaultsCatalog,
        ids: IdGenerator,
        active_workspace_id: str | None,
        json_response: Callable[..., Response],
        problem_response: Callable[..., Response],
        validation_problem: Callable[[Request, str, list[str]], Response],
    ) -> None:
        self.roles = roles
        self.catalog = catalog
        self.ids = ids
        self.active_workspace_id = active_workspace_id
        self.json = json_response
        self.problem = problem_response
        self.invalid = validation_problem
        self.ready = True

    def role_problem(self, request: Request, error: Exception) -> Response:
        status, code, title = ROLE_PROBLEMS[type(error)]
        return self.problem(
            request,
            typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
            status=status,
            code=code,
            title=title,
            detail=str(error),
        )

    def routes(self, retired: Callable[[Request], Awaitable[Response]]) -> list[Route]:
        def endpoint(handler: Callable[[Request], Awaitable[Response]]):
            async def invoke(request: Request) -> Response:
                if not self.ready:
                    return self.problem(
                        request,
                        typ="https://aodev.dev/problems/not-found",
                        status=404,
                        code="not_found",
                        title="Not found",
                    )
                try:
                    return await handler(request)
                except McpRecordNotFound:
                    return self.invalid(request, "Unknown integration", ["integrations"])
                except ROLE_ERRORS as exc:
                    return self.role_problem(request, exc)
                except (ValueError, TypeError) as exc:
                    return self.invalid(request, str(exc), [])

            return invoke

        detail = "/v1/roles/{role_id}"
        return [
            Route("/v1/roles", endpoint(self.list_roles), methods=["GET"]),
            Route("/v2/roles", endpoint(self.create_role), methods=["POST"]),
            Route("/v1/roles", retired, methods=["POST"]),
            Route(detail, endpoint(self.get_role), methods=["GET"]),
            Route("/v2/roles/{role_id}", endpoint(self.update_role), methods=["PATCH"]),
            Route(detail, retired, methods=["PATCH"]),
            Route(f"{detail}/agents", endpoint(self.list_agents), methods=["GET"]),
            Route(f"{detail}/duplicate", endpoint(self.duplicate), methods=["POST"]),
            Route(f"{detail}/archive", endpoint(self.archive), methods=["POST"]),
            Route(f"{detail}/restore", endpoint(self.restore), methods=["POST"]),
            Route("/v1/agent-defaults", endpoint(self.defaults), methods=["GET"]),
        ]

    def _workspace(self, request: Request) -> str | None:
        workspace = request.query_params.get("workspace_id")
        if workspace is not None and (
            workspace != self.active_workspace_id or not OPAQUE_ID.fullmatch(workspace)
        ):
            raise ValueError("workspace_id must match the active workspace")
        return workspace

    @staticmethod
    def _role_id(request: Request) -> RoleId:
        role_id = request.path_params["role_id"]
        if not OPAQUE_ID.fullmatch(role_id):
            raise ValueError("Invalid role ID")
        return RoleId(role_id)

    @staticmethod
    def _page(request: Request) -> tuple[int, str | None]:
        limit = int(request.query_params.get("limit", "50"))
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        cursor = request.query_params.get("cursor")
        if cursor is not None and not OPAQUE_ID.fullmatch(cursor):
            raise ValueError("Invalid cursor")
        return limit, cursor

    @staticmethod
    async def _payload(
        request: Request, model: type[BaseModel], *, optional: bool = False
    ) -> dict[str, Any]:
        raw = await request.body()
        if optional and not raw:
            return {}
        try:
            body = dump(model.model_validate_json(raw, strict=True))
            validate_executor_leaves(json.loads(raw))
        except ValidationError:
            raise ValueError("Invalid role request") from None
        if "name" in body and (body["name"] is None or not body["name"].strip()):
            raise ValueError("Role name must not be blank")
        return body

    async def _catalog(self, workspace: str | None) -> tuple[AgentSettingValues, SkillSettingKeys]:
        managed = await self.catalog.skills.list_skills()
        return await self.catalog.read(workspace, managed=managed), SkillSettingKeys.from_skills(
            managed
        )

    @staticmethod
    def _role(
        role: AgentRole, defaults: AgentSettingValues, keys: SkillSettingKeys, workspace: str | None
    ) -> dict[str, Any]:
        effective = keys.display(keys.normalize(defaults).overlay(keys.normalize(role.overrides)))
        return dump(
            Role.model_validate(
                {
                    "id": role.id,
                    "name": role.name,
                    "archived": role.archived,
                    "defaults": defaults_dto(defaults, workspace),
                    "overrides": keys.display(role.overrides).to_dict(),
                    "effective": effective.to_dict(),
                    "order": setting_order(effective),
                }
            )
        )

    async def _role_response(
        self,
        request: Request,
        role: AgentRole,
        workspace: str | None = None,
        *,
        created: bool = False,
    ) -> Response:
        defaults, keys = await self._catalog(workspace)
        return self.json(
            request,
            self._role(role, defaults, keys, workspace),
            status=201 if created else 200,
            headers={"location": f"/v1/roles/{role.id}"} if created else None,
        )

    async def defaults(self, request: Request) -> Response:
        workspace = self._workspace(request)
        return self.json(request, defaults_dto(await self.catalog.read(workspace), workspace))

    async def list_roles(self, request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return self.invalid(request, "Unsupported catalog sort", ["sort"])
        flag = request.query_params.get("include_archived", "false")
        if flag not in {"true", "false"}:
            raise ValueError("include_archived must be a boolean")
        page = await self.roles.list_roles(
            *self._page(request), include_archived=flag == "true", sort=sort
        )
        defaults, keys = await self._catalog(None)
        response = RolePage.model_validate(
            {
                "items": [self._role(role, defaults, keys, None) for role in page.items],
                "next_cursor": page.cursor,
            }
        )
        return self.json(request, dump(response))

    async def get_role(self, request: Request) -> Response:
        role = await self.roles.get_role(self._role_id(request))
        return await self._role_response(request, role, self._workspace(request))

    async def create_role(self, request: Request) -> Response:
        payload = await self._payload(request, RoleCreate)
        keys = SkillSettingKeys.from_skills(await self.catalog.skills.list_skills())
        overrides = AgentSettingValues().patch(settings_patch(payload, keys))
        role = await self.roles.create_role(
            AgentRole(RoleId(self.ids.new_id()), payload["name"], overrides)
        )
        return await self._role_response(request, role, created=True)

    async def update_role(self, request: Request) -> Response:
        payload = await self._payload(request, RolePatch)
        keys = SkillSettingKeys.from_skills(await self.catalog.skills.list_skills())
        updates = settings_patch(payload, keys)

        def update(role: AgentRole) -> AgentRole:
            return replace(
                role, name=payload.get("name", role.name), overrides=role.overrides.patch(updates)
            )

        role = await self.roles.patch_role(self._role_id(request), update)
        return await self._role_response(request, role)

    async def list_agents(self, request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return self.invalid(request, "Unsupported catalog sort", ["sort"])
        page = await self.roles.list_role_agents(
            self._role_id(request), *self._page(request), sort=sort
        )
        data = RoleAgentPage.model_validate(
            {
                "items": [asdict(agent) for agent in page.items],
                "next_cursor": page.cursor,
            }
        )
        return self.json(request, dump(data))

    async def duplicate(self, request: Request) -> Response:
        payload = await self._payload(request, RoleDuplicate)
        role = await self.roles.duplicate_role(
            self._role_id(request), RoleId(self.ids.new_id()), payload["name"]
        )
        return await self._role_response(request, role, created=True)

    async def archive(self, request: Request) -> Response:
        if await request.body():
            raise ValueError("Role archival does not accept a request body")
        role = await self.roles.archive_role(self._role_id(request))
        return await self._role_response(request, role)

    async def restore(self, request: Request) -> Response:
        payload = await self._payload(request, RoleRestore, optional=True)
        role = await self.roles.restore_role(self._role_id(request), payload.get("name"))
        return await self._role_response(request, role)
