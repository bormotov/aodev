"""Agent membership, sparse settings and release defaults resolution."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Literal, NewType

from aodev_core.delegation import DelegationExecutor, DelegationSettings

RoleId = NewType("RoleId", str)
OPAQUE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
ORDERED_GROUPS = ("skills", "integrations", "delegation_executors")
_SETTING_GROUPS = (*ORDERED_GROUPS, "tools")


class AccessScope(StrEnum):
    everywhere = "everywhere"
    workspace = "workspace"
    project = "project"


@dataclass(frozen=True, slots=True)
class AgentSettingValues:
    """Choices that were explicitly stored at one layer."""

    skills: Mapping[str, bool] = field(default_factory=dict)
    integrations: Mapping[str, bool] = field(default_factory=dict)
    tools: Mapping[str, bool] = field(default_factory=dict)
    system_information: bool | None = None
    change_plans: bool | None = None
    memory_save_on_events: bool | None = None
    delegation_executors: Mapping[str, str | Literal[False]] = field(default_factory=dict)
    delegation_max_active: int | None = None
    delegation_max_depth: int | None = None
    access_scope: AccessScope | None = None

    def __post_init__(self) -> None:
        for group in _SETTING_GROUPS:
            values = dict(getattr(self, group))
            for key, value in values.items():
                if group == "skills":
                    if not key.startswith("/") or len(key) < 2:
                        raise ValueError("Skill keys must be absolute logical references")
                elif group == "tools":
                    if not key or any(char.isspace() for char in key):
                        raise ValueError("Tool names must be nonempty and contain no whitespace")
                elif not OPAQUE_ID.fullmatch(key):
                    raise ValueError(f"Invalid ID in {group}")
                if group == "delegation_executors":
                    if value is not False:
                        DelegationExecutor(key, value)
                elif type(value) is not bool:
                    raise ValueError(f"{group} choices must be booleans")
            object.__setattr__(self, group, MappingProxyType(values))
        for name in ("system_information", "change_plans", "memory_save_on_events"):
            value = getattr(self, name)
            if value is not None and type(value) is not bool:
                raise ValueError(f"{name} must be a boolean")
        for name in ("delegation_max_active", "delegation_max_depth"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"{name} must be a nonnegative integer")
        if self.access_scope is not None:
            object.__setattr__(self, "access_scope", AccessScope(self.access_scope))

    def to_dict(self) -> dict[str, Any]:
        values = {}
        for setting in fields(self):
            value = getattr(self, setting.name)
            if setting.name in _SETTING_GROUPS:
                if value:
                    values[setting.name] = dict(value)
            elif value is not None:
                values[setting.name] = value
        return values

    def patch(self, updates: Mapping[str, Any]) -> AgentSettingValues:
        values = self.to_dict()
        for name, value in updates.items():
            if name in _SETTING_GROUPS:
                if not isinstance(value, Mapping):
                    raise ValueError(f"{name} must be an object")
                group = values.setdefault(name, {})
                for key, item in value.items():
                    if item is None:
                        group.pop(key, None)
                    else:
                        group[key] = item
            else:
                values[name] = value
        return AgentSettingValues(**values)

    def overlay(self, layer: AgentSettingValues) -> AgentSettingValues:
        return self.patch(layer.to_dict())

    def enabled(self, group: str) -> tuple[str, ...]:
        return tuple(key for key, value in getattr(self, group).items() if value is not False)

    def delegation(self) -> DelegationSettings:
        return DelegationSettings(
            executors=tuple(
                DelegationExecutor(key, value)
                for key, value in self.delegation_executors.items()
                if isinstance(value, str)
            ),
            max_active=3 if self.delegation_max_active is None else self.delegation_max_active,
            max_depth=2 if self.delegation_max_depth is None else self.delegation_max_depth,
        )


@dataclass(frozen=True, slots=True)
class SettingOrder:
    """Retain explicit legacy ordering when it differs from release defaults."""

    skills: tuple[str, ...] = ()
    integrations: tuple[str, ...] = ()
    delegation_executors: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()

    def apply(self, values: AgentSettingValues) -> AgentSettingValues:
        ordered = {}
        for group in _SETTING_GROUPS:
            choices = getattr(values, group)
            preferred = getattr(self, group)
            ordered[group] = {
                key: choices[key] for key in dict.fromkeys((*preferred, *choices)) if key in choices
            }
        return replace(values, **ordered)

    def reset(self, updates: Mapping[str, Any]) -> SettingOrder:
        return replace(
            self,
            **{
                group: tuple(key for key in getattr(self, group) if key not in updates[group])
                for group in _SETTING_GROUPS
                if group in updates
            },
        )


@dataclass(frozen=True, slots=True)
class AgentRoleSettings:
    role_id: RoleId | None = None
    overrides: AgentSettingValues = AgentSettingValues()
    order: SettingOrder = SettingOrder()

    def __post_init__(self) -> None:
        if self.role_id is not None and not OPAQUE_ID.fullmatch(self.role_id):
            raise ValueError("Invalid role ID")


@dataclass(frozen=True, slots=True)
class AgentRole:
    id: RoleId
    name: str
    overrides: AgentSettingValues = AgentSettingValues()
    archived: bool = False

    def __post_init__(self) -> None:
        if not OPAQUE_ID.fullmatch(self.id):
            raise ValueError("Invalid role ID")
        name = self.name.strip()
        if not name:
            raise ValueError("Role name must not be blank")
        object.__setattr__(self, "name", name)


@dataclass(frozen=True, slots=True)
class AgentRoleReference:
    id: str
    name: str
    workspace_id: str | None
    archived: bool


@dataclass(frozen=True, slots=True)
class ResolvedAgentSettings:
    defaults: AgentSettingValues
    role_values: AgentSettingValues | None
    effective: AgentSettingValues

    @classmethod
    def capture(
        cls,
        defaults: AgentSettingValues,
        role: AgentRole | None,
        settings: AgentRoleSettings,
    ) -> ResolvedAgentSettings:
        role_values = defaults.overlay(role.overrides) if role is not None else None
        effective = settings.order.apply((role_values or defaults).overlay(settings.overrides))
        return cls(defaults, role_values, effective)
