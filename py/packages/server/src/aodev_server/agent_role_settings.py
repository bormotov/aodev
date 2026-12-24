"""Layered settings, stable Skill keys and compatibility with v1 agent writes."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from aodev_core.agent_roles import (
    AgentRole,
    AgentRoleSettings,
    AgentSettingValues,
    ResolvedAgentSettings,
    SettingOrder,
)
from aodev_core.domain import Agent, AgentConfig, MemoryPermission, Project, Skill
from aodev_core.errors import RoleNotFound
from aodev_core.protocols import AgentRoleStore
from aodev_core.skill_refs import SkillAttachment, SkillRef, managed_skill_paths

from aodev_server.agent_defaults import AgentDefaultsCatalog


@dataclass(frozen=True, slots=True)
class SkillSettingKeys:
    """Use an identity-based storage key for managed Skills and logical paths for disk Skills."""

    paths: Mapping[str, str]
    ids: Mapping[str, str]

    @classmethod
    def from_skills(cls, skills: tuple[Skill, ...]) -> SkillSettingKeys:
        paths = managed_skill_paths(skills)
        return cls(paths, {path: key for key, path in paths.items()})

    def storage_key(self, path: str) -> str:
        ref = SkillRef.parse(path)
        skill_id = ref.managed_id or self.ids.get(path)
        return str(SkillRef("managed", managed_id=skill_id)) if skill_id is not None else path

    def display_key(self, path: str) -> str:
        ref = SkillRef.parse(path)
        return self.paths.get(ref.managed_id, path) if ref.managed_id is not None else path

    def normalize(self, values: AgentSettingValues) -> AgentSettingValues:
        return replace(
            values, skills={self.storage_key(key): value for key, value in values.skills.items()}
        )

    def display(self, values: AgentSettingValues) -> AgentSettingValues:
        return replace(
            values, skills={self.display_key(key): value for key, value in values.skills.items()}
        )

    def attachments(
        self,
        values: AgentSettingValues,
        existing: tuple[SkillAttachment, ...],
    ) -> tuple[SkillAttachment, ...]:
        retained = {item.managed_id: item for item in existing if item.managed_id is not None}
        attachments = []
        for path in values.enabled("skills"):
            ref = SkillRef.parse(path)
            skill_id = ref.managed_id or self.ids.get(path)
            if skill_id is not None:
                if skill_id in self.paths:
                    attachments.append(retained.get(skill_id, SkillAttachment(managed_id=skill_id)))
            elif ref.workspace_id is not None or ref.built_in or ref.legacy:
                attachments.append(SkillAttachment(ref=ref))
        return tuple(dict.fromkeys(attachments))


def capture_settings(
    defaults: AgentSettingValues,
    role: AgentRole | None,
    settings: AgentRoleSettings,
    keys: SkillSettingKeys,
    *,
    grants: AgentSettingValues | None = None,
) -> ResolvedAgentSettings:
    grants = AgentSettingValues() if grants is None else grants
    if role is not None:
        role = replace(role, overrides=keys.normalize(role.overrides))
    settings = replace(
        settings,
        overrides=keys.normalize(settings.overrides),
        order=replace(
            settings.order, skills=tuple(keys.storage_key(key) for key in settings.order.skills)
        ),
    )
    resolved = ResolvedAgentSettings.capture(keys.normalize(defaults), role, settings)
    if grants.skills or grants.integrations:
        base = resolved.role_values or resolved.defaults
        effective = settings.order.apply(base.overlay(grants).overlay(settings.overrides))
        resolved = replace(resolved, effective=effective)
    return resolved


def session_role_grants(roles: Iterable[AgentRole], keys: SkillSettingKeys) -> AgentSettingValues:
    """Union only positive Skill and integration choices from active session roles.

    Each role is resolved independently: a role omitting a choice or disabling it
    never revokes another role's grant, and unrelated permissions are ignored.
    """
    skills: dict[str, bool] = {}
    integrations: dict[str, bool] = {}
    for role in roles:
        values = keys.normalize(role.overrides)
        for key, enabled in values.skills.items():
            if enabled:
                skills.setdefault(key, True)
        for key, enabled in values.integrations.items():
            if enabled:
                integrations.setdefault(key, True)
    return AgentSettingValues(skills=skills, integrations=integrations)


async def resolve_session_roles(
    store: AgentRoleStore, role_ids: Sequence[str]
) -> tuple[AgentRole, ...]:
    """Resolve stored session references, ignoring missing or archived roles."""
    roles: list[AgentRole] = []
    for role_id in dict.fromkeys(role_ids):
        try:
            role = await store.get_role(role_id)  # type: ignore[arg-type]
        except RoleNotFound:
            continue
        if not role.archived:
            roles.append(role)
    return tuple(roles)


async def role_index(store: AgentRoleStore, role_ids: Iterable[str]) -> dict[str, AgentRole]:
    """Batch role lookups for one session page, including archived identities."""
    wanted = set(role_ids)
    found: dict[str, AgentRole] = {}
    cursor: str | None = None
    while wanted - found.keys():
        page = await store.list_roles(200, cursor, include_archived=True)
        for role in page.items:
            if role.id in wanted:
                found[role.id] = role
        if page.cursor is None:
            break
        cursor = page.cursor
    return found


def project_settings(
    values: AgentSettingValues,
    *,
    inherited_event_policy: bool,
) -> dict[str, Any]:
    """Common configured fields consumed by legacy reads and turn assembly."""
    return {
        "integration_ids": values.enabled("integrations"),
        "memory_tools": tuple(key for key in values.enabled("tools") if key in MemoryPermission),
        "memory_save_on_events": None if inherited_event_policy else values.memory_save_on_events,
        "system_information_enabled": values.system_information is True,
        "change_plans_enabled": values.change_plans is True,
        "delegation": values.delegation(),
    }


def legacy_skill_keys(agent: Agent, keys: SkillSettingKeys) -> tuple[str, ...]:
    return tuple(
        str(SkillRef("managed", managed_id=item.managed_id))
        if item.managed_id is not None
        else str(item.ref)
        for item in agent.ordered_skill_attachments
    )


def selections(
    parent: Mapping[str, bool],
    selected: Iterable[str],
    *,
    pin_matching: bool,
) -> dict[str, bool]:
    requested = dict.fromkeys(selected, True)
    requested.update((key, False) for key in parent if key not in requested)
    return {
        key: value
        for key, value in requested.items()
        if pin_matching or parent.get(key, False) != value
    }


def legacy_agent_settings(
    agent: Agent,
    defaults: AgentSettingValues,
    keys: SkillSettingKeys,
) -> AgentRoleSettings:
    """Translate admitted legacy selections against a single catalog baseline."""
    defaults = keys.normalize(defaults)
    skill_order = legacy_skill_keys(agent, keys)
    defaults_memory = {key: val for key, val in defaults.tools.items() if key in MemoryPermission}
    overrides = AgentSettingValues(
        skills=selections(defaults.skills, skill_order, pin_matching=False),
        integrations=selections(defaults.integrations, agent.integration_ids, pin_matching=False),
        tools=selections(defaults_memory, agent.memory_tools, pin_matching=False),
        system_information=(
            agent.system_information_enabled
            if agent.system_information_enabled != defaults.system_information
            else None
        ),
        change_plans=True if agent.change_plans_enabled else None,
        memory_save_on_events=agent.memory_save_on_events,
        delegation_executors={item.id: item.description for item in agent.delegation.executors},
        delegation_max_active=(
            agent.delegation.max_active
            if agent.delegation.max_active != defaults.delegation_max_active
            else None
        ),
        delegation_max_depth=(
            agent.delegation.max_depth
            if agent.delegation.max_depth != defaults.delegation_max_depth
            else None
        ),
    )
    values = defaults.overlay(overrides)
    return AgentRoleSettings(
        overrides=overrides,
        order=SettingOrder(
            skills=skill_order if values.enabled("skills") != skill_order else (),
            tools=(
                agent.memory_tools
                if tuple(key for key in values.enabled("tools") if key in MemoryPermission)
                != agent.memory_tools
                else ()
            ),
            integrations=(
                agent.integration_ids
                if values.enabled("integrations") != agent.integration_ids
                else ()
            ),
        ),
    )


async def migrate_role_settings(store, catalog: AgentDefaultsCatalog) -> None:
    """Resolve release baselines against the same records the store is converting."""
    migrate = getattr(store, "migrate_agent_role_settings", None)
    if migrate is None:
        return
    baselines: dict[str | None, AgentSettingValues] = {}

    async def resolve(
        agent: Agent, managed: tuple[Skill, ...], projects: tuple[Project, ...]
    ) -> AgentRoleSettings:
        if agent.workspace_id not in baselines:
            baselines[agent.workspace_id] = await asyncio.to_thread(
                catalog.values, agent.workspace_id, managed, projects, strict=True
            )
        return legacy_agent_settings(
            agent, baselines[agent.workspace_id], SkillSettingKeys.from_skills(managed)
        )

    await migrate(resolve)


def legacy_patch_settings(
    current: Agent,
    updated: Agent,
    settings: AgentRoleSettings,
    defaults: AgentSettingValues,
    keys: SkillSettingKeys,
    supplied: set[str],
    delegation: Mapping[str, Any],
) -> AgentRoleSettings:
    """Pin current catalog choices only within legacy groups the client supplied."""
    parent = capture_settings(defaults, current.role, settings, keys).effective
    update: dict[str, Any] = {}
    order: dict[str, tuple[str, ...]] = {}
    if supplied & {"skill_ids", "skill_refs"}:
        skill_order = legacy_skill_keys(updated, keys)
        applicable = parent.skills
        if "skill_refs" not in supplied:
            applicable = {
                key: value
                for key, value in applicable.items()
                if SkillRef.parse(key).managed_id is not None
            }
            skill_order = tuple(
                key for key in skill_order if SkillRef.parse(key).managed_id is not None
            )
        update["skills"] = selections(applicable, skill_order, pin_matching=True)
        order["skills"] = skill_order
        if "skill_refs" not in supplied:
            disk = tuple(key for key in parent.enabled("skills") if key not in applicable)
            order["skills"] = (*skill_order, *disk)
    if "integration_ids" in supplied:
        update["integrations"] = selections(
            parent.integrations, updated.integration_ids, pin_matching=True
        )
        order["integrations"] = updated.integration_ids
    if "memory_tools" in supplied:
        memory = {key: value for key, value in parent.tools.items() if key in MemoryPermission}
        update["tools"] = selections(memory, updated.memory_tools, pin_matching=True)
        order["tools"] = updated.memory_tools
    if "system_information_enabled" in supplied:
        update["system_information"] = updated.system_information_enabled
    if "memory_save_on_events" in supplied:
        update["memory_save_on_events"] = updated.memory_save_on_events
    if "executors" in delegation:
        granted = {executor.id: executor.description for executor in updated.delegation.executors}
        update["delegation_executors"] = {
            **granted,
            **{key: False for key in parent.delegation_executors if key not in granted},
        }
        order["delegation_executors"] = tuple(granted)
    for field in ("max_active", "max_depth"):
        if field in delegation:
            update[f"delegation_{field}"] = getattr(updated.delegation, field)
    return replace(
        settings, overrides=settings.overrides.patch(update), order=replace(settings.order, **order)
    )


def active_turn_role_ids(
    agent: AgentConfig, session_roles: Sequence[AgentRole] = ()
) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(role.id for role in (agent.role, *session_roles) if role is not None)
    )


async def capture_turn_role_settings(
    agent: AgentConfig,
    catalog: AgentDefaultsCatalog,
    *,
    captured: AgentSettingValues | None = None,
    session_roles: Sequence[AgentRole] = (),
) -> AgentConfig:
    if agent.role_settings is None and captured is None and not session_roles:
        return agent
    managed = await catalog.skills.list_skills()
    keys = SkillSettingKeys.from_skills(managed)
    if captured is None:
        settings = agent.role_settings or AgentRoleSettings()
        defaults = await catalog.read(agent.workspace_id, managed=managed)
        grants = session_role_grants(session_roles, keys)
        captured = capture_settings(
            defaults,
            agent.role,
            settings,
            keys,
            grants=grants,
        ).effective
        session_skill_grants = tuple(
            keys.display_key(key)
            for key in grants.enabled("skills")
            if captured.skills.get(key) is True
        )
    else:
        session_skill_grants = agent.session_skill_grants
    attachments = keys.attachments(captured, agent.skill_attachments)
    by_id = {skill.id: skill for skill in managed}
    skill_ids = dict.fromkeys(item.managed_id for item in attachments if item.managed_id in by_id)
    return replace(
        agent,
        skills=tuple(by_id[key] for key in skill_ids),
        skill_names=(),
        skill_attachments=attachments,
        captured_role_values=captured,
        session_skill_grants=session_skill_grants,
        access_scope=captured.access_scope,
        disabled_tools=frozenset(name for name, enabled in captured.tools.items() if not enabled),
        **project_settings(captured, inherited_event_policy=False),
    )
