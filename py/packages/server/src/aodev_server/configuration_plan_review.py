"""Prepare an immutable human review of typed configuration changes."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Any

from aodev_core.agent_roles import (
    AccessScope,
    AgentRole,
    AgentRoleSettings,
    AgentSettingValues,
    RoleId,
)
from aodev_core.change_plans import ConfigurationSnapshot
from aodev_core.domain import Agent, Skill
from aodev_core.memory_redaction import redact_memory_text
from aodev_core.skill_refs import SkillRef, managed_skill_paths

from aodev_server.agent_defaults import AgentDefaultsCatalog
from aodev_server.agent_role_settings import (
    SkillSettingKeys,
    capture_settings,
    legacy_agent_settings,
)
from aodev_server.change_plan_files import (
    DirectoryPublicationError,
    directory_target_exists,
    require_root_identity,
)
from aodev_server.change_plan_validation import agent_backend_diagnostic
from aodev_server.change_plans import CreateAgent, InvalidChangePlan, PlanDiagnostic
from aodev_server.config_redaction import redact_url_credentials
from aodev_server.configuration_plans import ConfigurationOperation, ConfigurationPlan, _references
from aodev_server.managed_config import config_options, read_managed_revision
from aodev_server.managed_store import ManagedConfigurationStore


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _safe(value: Any) -> Any:
    if isinstance(value, str):
        return redact_url_credentials(redact_memory_text(value)[0])
    if isinstance(value, list):
        return [_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    return value


def _flatten(fields: Mapping[str, Any], prefix: tuple[str, ...] = ()):
    for name, value in fields.items():
        path = (*prefix, name)
        if isinstance(value, dict) and not {"kind", "operation"} & value.keys():
            yield from _flatten(value, path)
        else:
            yield path, value


def _value_at(fields: Mapping[str, Any], path: tuple[str, ...]) -> dict:
    value = fields
    for name in path:
        if not isinstance(value, Mapping) or name not in value:
            return {"source": "unset"}
        value = value[name]
    return {"source": "explicit", "value": _safe(value)}


def _changes(before: dict, proposed: dict) -> list[dict]:
    return [
        {
            "path": list(path),
            "before": [_value_at(before, path)],
            "after": [{"source": "explicit", "value": _safe(value)}],
        }
        for path, value in _flatten(proposed)
    ]


@dataclass(frozen=True, slots=True)
class ConfigurationReview:
    items: list[dict]
    revisions: dict[str, dict[str, str]]


@dataclass(slots=True)
class ReviewContext:
    snapshot: ConfigurationSnapshot
    defaults: AgentDefaultsCatalog
    proposer_id: str
    workspace_id: str | None
    project_id: str | None
    global_granted: bool
    visible_skill_refs: frozenset[str]
    backends: Mapping
    backend_models: Mapping
    integration_ids: tuple[str, ...]
    managed: ManagedConfigurationStore | None
    workspace_parent: Path | None
    applied_keys: frozenset[str] = frozenset()


async def prepare_review(plan: ConfigurationPlan, context: ReviewContext) -> ConfigurationReview:
    return await _Reviewer(plan, context).prepare()


async def project_configuration(plan: ConfigurationPlan, context: ReviewContext) -> tuple:
    """Return the validated review and projected records for conditional application."""
    projector = _Reviewer(plan, context)
    return await projector.prepare(), projector


class _Reviewer:
    def __init__(self, plan: ConfigurationPlan, context: ReviewContext) -> None:
        self.plan = plan
        self.context = context
        self.snapshot = context.snapshot
        self.mcp_ids = (
            context.snapshot.mcp_integration_ids if context.defaults.mcp_service is not None else ()
        )
        self.agents = {item.id: item for item in self.snapshot.agents}
        self.roles = {item.id: item for item in self.snapshot.roles}
        self.skills = {item.id: item for item in self.snapshot.skills}
        self.projects = {item.id: item for item in self.snapshot.projects}
        self.workspaces = {item.id: item for item in self.snapshot.workspaces}
        self.synthetic = {
            item.key: f"proposal-{item.key[:96]}-{_digest(item.key)[:16]}"
            for item in plan.items
            if item.operation == "create"
        }
        self.items = {item.key: item for item in plan.items}
        self.indices = {item.key: index for index, item in enumerate(plan.items)}
        self.keys = SkillSettingKeys.from_skills(self.snapshot.skills)
        self.defaults: dict[str | None, AgentSettingValues] = {}
        self.managed_revision: str | None = None
        self.managed_values: dict | None = None
        self.managed_candidate: dict | None = None
        self.staged_memory_events: bool | None = None
        self.skill_refs = managed_skill_paths(self.snapshot.skills)

    def reject(self, item: ConfigurationOperation, code: str = "target_unavailable") -> None:
        raise InvalidChangePlan((PlanDiagnostic(code, ("items", self.indices[item.key])),))

    def visible_agent(self, agent: Agent) -> bool:
        return agent.is_eligible_in_workspace(self.context.workspace_id)

    async def read_defaults(self, workspace: str | None) -> AgentSettingValues:
        if workspace not in self.defaults:
            self.defaults[workspace] = await asyncio.to_thread(
                self.context.defaults.values,
                workspace,
                self.snapshot.skills,
                self.snapshot.projects,
            )
            if self.mcp_ids:
                self.defaults[workspace] = self.defaults[workspace].patch(
                    {"integrations": dict.fromkeys(self.mcp_ids, False)}
                )
        return self.defaults[workspace]

    async def effective(
        self, agent: Agent, role: AgentRole | None, *, staged: bool = False
    ) -> AgentSettingValues:
        defaults = await self.read_defaults(agent.workspace_id)
        settings = agent.role_settings or legacy_agent_settings(agent, defaults, self.keys)
        if staged and self.staged_memory_events is not None:
            defaults = replace(defaults, memory_save_on_events=self.staged_memory_events)
        return capture_settings(defaults, role, settings, self.keys).effective

    def resolve_reference(self, item: ConfigurationOperation, kind: str, ref: dict) -> str:
        if ref["kind"] == "item":
            return self.synthetic[ref["key"]]
        if ref["kind"] == "qualified":
            name = ref["path"]
            if name not in self.context.visible_skill_refs and name not in self.keys.ids:
                self.reject(item)
            identity = SkillRef.parse(name).managed_id or self.keys.ids.get(name)
            if kind == "skill" and item.kind == "integration" and identity is None:
                self.reject(item)
            return identity or name
        identity = ref["id"]
        if kind == "role":
            if identity not in self.roles or self.roles[identity].archived:
                self.reject(item)
        elif kind == "workspace":
            if identity != self.context.workspace_id:
                self.reject(item)
        elif kind == "skill":
            if identity not in self.skills:
                self.reject(item)
        return identity

    async def prepare(self) -> ConfigurationReview:
        proposer = self.agents.get(self.context.proposer_id)
        if (
            proposer is None
            or proposer.archived
            or not self.visible_agent(proposer)
            or self.snapshot.session is None
            or self.snapshot.session.agent_id != self.context.proposer_id
        ):
            raise InvalidChangePlan((PlanDiagnostic("change_plans_disabled", ("items",)),))
        original_role = (
            self.roles.get(proposer.role_settings.role_id) if proposer.role_settings else None
        )
        values = await self.effective(proposer, original_role)
        self.proposer_scope = values.access_scope
        self.context.global_granted = self.context.global_granted and proposer.workspace_id is None
        if (
            values.change_plans is not True
            or values.tools.get("submit_change_plan") is False
            or proposer.capability_ceiling is not None
            and "submit_change_plan" not in proposer.capability_ceiling
        ):
            raise InvalidChangePlan((PlanDiagnostic("change_plans_disabled", ("items",)),))
        review, revisions = {}, {}
        order = TopologicalSorter({item.key: item.dependencies for item in self.plan.items})
        for key in order.static_order():
            item = self.items[key]
            referenced = self.reference_revisions(item)
            before, changes, restart = await self.project(item)
            review[key] = {
                "key": key,
                "operation": item.to_dict(),
                "dependencies": list(item.dependencies),
                "changes": changes,
                "affected_resources": [],
                "restart_required": restart,
            }
            revisions[key] = {"target": _digest(before), **referenced}
            if item.operation == "create" and (conflict := await self.creation_conflict(item)):
                revisions[key]["advisory"] = conflict
            if restart and self.managed_revision is not None:
                revisions[key]["managed"] = self.managed_revision
        for item in self.plan.items:
            if item.kind == "role":
                await self._role_effects(item, review[item.key], revisions[item.key])
            if item.kind == "agent":
                await self._agent_effects(item, review[item.key], revisions[item.key])
        await self.check_authority(proposer, values)
        return ConfigurationReview([review[item.key] for item in self.plan.items], revisions)

    def reference_revisions(self, item: ConfigurationOperation) -> dict[str, str]:
        revisions = {}
        for kind, reference in _references(item):
            identifier = self.resolve_reference(item, kind, reference)
            if reference["kind"] == "item":
                continue
            if kind == "role":
                role = next(role for role in self.snapshot.roles if role.id == identifier)
                value = (role.name, role.overrides.to_dict(), role.archived)
            elif kind == "skill":
                skill = next(
                    (skill for skill in self.snapshot.skills if skill.id == identifier), None
                )
                value = asdict(skill) if skill is not None else identifier
            else:
                workspace = self.workspaces.get(identifier)
                value = asdict(workspace) if workspace is not None else identifier
            revisions[f"{kind}:{identifier}"] = _digest(value)
        return revisions

    def validate_setting_references(
        self, item: ConfigurationOperation, overrides: Mapping[str, Any]
    ) -> None:
        for ref in overrides.get("skills", {}):
            self.resolve_reference(item, "skill", {"kind": "qualified", "path": ref})
        for executor_id in overrides.get("delegation_executors", {}):
            executor = self.agents.get(executor_id)
            if executor is None or executor.archived or not self.visible_agent(executor):
                self.reject(item)
        if set(overrides.get("integrations", {})) - set(
            (*self.context.integration_ids, *self.mcp_ids)
        ):
            self.reject(item)

    async def creation_conflict(self, item: ConfigurationOperation) -> str | None:
        kind = item.kind
        name = item.fields.get("name")
        root = None
        if kind == "workspace":
            if any(record.name == name for record in self.snapshot.workspaces):
                return "workspace_name_conflict"
            root = self.context.workspace_parent
        elif kind == "role":
            if any(record.name == name and not record.archived for record in self.snapshot.roles):
                return "role_name_conflict"
        elif kind == "skill":
            if any(record.name == name for record in self.snapshot.skills):
                return "skill_name_conflict"
        elif kind in {"project", "agent"}:
            ref = item.fields["workspace"]
            if ref is None or ref["kind"] != "item":
                workspace = self.resolve_reference(item, "workspace", ref) if ref else None
                if kind == "project":
                    if any(
                        record.name == name and record.workspace_id == workspace
                        for record in self.snapshot.projects
                    ):
                        return "project_name_conflict"
                    root = self.context.defaults.workspace_roots.get(workspace)
                elif any(
                    record.name == name and record.workspace_id == workspace and not record.archived
                    for record in self.snapshot.agents
                ):
                    return "agent_conflict"
        if root is not None and (directory := item.fields.get("directory")):
            try:
                identity = await asyncio.to_thread(require_root_identity, root)
                if await asyncio.to_thread(
                    directory_target_exists, root, directory, expected_root=identity
                ):
                    return "directory_exists"
            except (DirectoryPublicationError, OSError, ValueError):
                return "unavailable"
        return None

    async def project(self, item: ConfigurationOperation) -> tuple[dict, list[dict], bool]:
        kind, fields = item.kind, item.fields
        existing = item.operation == "update"
        identity = item.target_id or self.synthetic.get(item.key)
        global_granted = self.context.global_granted
        local_workspace = self.context.workspace_id
        if (
            kind in {"role", "skill", "backend", "integration", "managed_config"}
            and not global_granted
        ):
            self.reject(item)

        if kind == "role":
            role_id = RoleId(identity)
            current = self.roles.get(role_id)
            if existing and (current is None or current.archived):
                self.reject(item)
            before = (
                {"name": current.name, "overrides": current.overrides.to_dict()} if current else {}
            )
            updates = fields.get("overrides", {})
            self.validate_setting_references(item, updates)
            overrides = (current.overrides if current else AgentSettingValues()).patch(updates)
            self.roles[role_id] = AgentRole(
                role_id, fields.get("name", before.get("name")), self.keys.normalize(overrides)
            )
            changes = _changes(before, fields)
            defaults = await self.read_defaults(self.context.workspace_id)
            _render_resets(changes, defaults.to_dict(), prefix=("overrides",))
            return before, changes, False
        if kind == "agent":
            return await self.project_agent(item, identity, existing)
        if kind == "skill":
            current = self.skills.get(identity)
            if existing and current is None:
                self.reject(item)
            before = (
                {key: getattr(current, key) for key in ("name", "description", "body")}
                if current
                else {}
            )
            self.skills[identity] = Skill(id=identity, **(before | fields))
            return before, _changes(before, fields), False
        if kind == "workspace":
            current = self.workspaces.get(identity)
            if existing and (
                current is None
                or identity != local_workspace
                or self.proposer_scope is AccessScope.project
            ):
                self.reject(item)
            if not existing and (not global_granted or self.context.workspace_parent is None):
                self.reject(item)
            before = {"name": current.name} if current else {}
            return before, _changes(before, fields), False
        if kind == "project":
            current = self.projects.get(identity)
            if existing and (current is None or current.workspace_id != local_workspace):
                self.reject(item)
            if self.proposer_scope is AccessScope.project and (
                not existing or identity != self.context.project_id
            ):
                self.reject(item)
            if not existing:
                workspace = self.resolve_reference(item, "workspace", fields["workspace"])
                if workspace not in {local_workspace, *self.synthetic.values()}:
                    self.reject(item)
            before = (
                {
                    key: getattr(current, key)
                    for key in ("name", "board_enabled", "openspec_enabled")
                }
                if current
                else {}
            )
            if fields.get("openspec_enabled") and (
                (current is not None and current.directory is None)
                or (current is None and fields.get("directory") is None)
            ):
                self.reject(item, "project_directory_required")
            return before, _changes(before, fields), False
        if kind == "session":
            session = self.snapshot.session
            if session is None or identity != session.id:
                self.reject(item)
            before = {"title": session.title, "panel": asdict(session.panel)}
            return before, _changes(before, fields), False
        if kind == "integration":
            if identity not in self.context.integration_ids:
                self.reject(item)
            saved = self.snapshot.integrations.get(identity)
            before = {
                "skill": saved.skill_id if saved else None,
                "endpoint": saved.endpoint if saved else None,
                "credential_revision": hashlib.sha256(saved.credential).hexdigest()
                if saved and saved.credential
                else None,
            }
            return before, _changes(before, fields), False
        if kind == "backend" and existing and identity not in self.context.backends:
            self.reject(item)
        return await self.project_managed(item)

    async def project_agent(self, item: ConfigurationOperation, identity: str, existing: bool):
        fields = item.fields
        current = self.agents.get(identity)
        if existing and (current is None or current.archived or not self.visible_agent(current)):
            self.reject(item)
        reference = fields.get("workspace")
        workspace = (
            current.workspace_id
            if current
            else (self.resolve_reference(item, "workspace", reference) if reference else None)
        )
        if workspace is None and not self.context.global_granted:
            self.reject(item)
        before = _agent_state(current) if current else {}
        backend = fields.get("backend_id", before.get("backend_id"))
        model = fields.get("model", before.get("model"))
        if not existing or {"backend_id", "model"} & fields.keys():
            simulated = CreateAgent(
                key=item.key,
                kind="agent",
                name=fields.get("name", before.get("name")),
                backend_id=backend,
                model=model,
                workspace=None,
            )
            if await agent_backend_diagnostic(
                simulated, self.context.backends, self.context.backend_models
            ):
                self.reject(item, "backend_or_model_unavailable")
        defaults = await self.read_defaults(workspace)
        current_settings = (
            (current.role_settings or legacy_agent_settings(current, defaults, self.keys))
            if current
            else AgentRoleSettings()
        )
        edits = fields.get("settings", {})
        self.validate_setting_references(item, edits.get("overrides", {}))
        role_id = current_settings.role_id
        if "role" in edits:
            reference = edits["role"]
            role_id = RoleId(self.resolve_reference(item, "role", reference)) if reference else None
        overrides = self.keys.normalize(
            current_settings.overrides.patch(edits.get("overrides", {}))
        )
        if "skills" in fields:
            if "skills" in edits.get("overrides", {}):
                self.reject(item, "duplicate_skill_settings")
            choices = {key: False for key in overrides.skills}
            current_values = (
                await self.effective(current, self.roles.get(role_id)) if current else defaults
            )
            choices.update(dict.fromkeys(current_values.skills, False))
            for ref in fields["skills"]:
                target = self.resolve_reference(item, "skill", ref)
                path = self.skill_refs.get(target, target)
                if ref["kind"] == "item":
                    path = str(SkillRef("managed", managed_id=target))
                choices[path] = True
            overrides = overrides.patch({"skills": choices})
        setting = replace(current_settings, role_id=role_id, overrides=overrides)
        base = current or Agent(identity, fields["name"], workspace_id=workspace)
        self.agents[identity] = replace(
            base,
            backend_id=backend,
            model=model,
            role_settings=setting,
            role=self.roles.get(role_id),
            **{
                key: value
                for key, value in fields.items()
                if key in {"name", "max_steps", "system_prompt"}
            },
        )
        changes = _changes(before, fields)
        role = self.roles.get(role_id)
        inherits = defaults.overlay(role.overrides) if role is not None else defaults
        _render_resets(changes, inherits.to_dict(), prefix=("settings", "overrides"))
        return before, changes, False

    async def project_managed(self, item: ConfigurationOperation) -> tuple[dict, list[dict], bool]:
        store = self.context.managed
        if store is None or store.read_only:
            self.reject(item)
        if self.managed_revision is None:
            revision = await asyncio.to_thread(read_managed_revision, store.path)
            self.managed_revision = _digest(
                (repr(revision.identity), (revision.content or b"").hex())
            )
            self.managed_values = self.managed_candidate = revision.parse()
        if item.kind == "backend" and item.operation == "create":
            known = {
                entry["id"]
                for values in (store.startup.values, self.managed_candidate)
                for entry in values.get("backends", ())
            }
            if item.target_id in known and item.key not in self.context.applied_keys:
                self.reject(item, "target_conflict")
        patch = (
            {"backends": [{"id": item.target_id, **item.fields}]}
            if item.kind == "backend"
            else item.fields
        )
        candidate, effective = await asyncio.to_thread(
            store.validate_patch, self.managed_candidate, patch
        )
        if item.kind == "managed_config" and "save_on_events" in item.fields.get("memory", {}):
            self.staged_memory_events = effective["memory"]["save_on_events"]
        running = dict(config_options(store.startup.values))
        before = dict(config_options(self.managed_values))
        after = dict(config_options(candidate))
        entries = (
            [(("backends", item.target_id, key), value) for key, value in item.fields.items()]
            if item.kind == "backend"
            else list(_flatten(item.fields))
        )
        changes = [
            {
                "path": list(path),
                "before": _config_values(path, running, before),
                "after": _config_values(path, running, after),
            }
            for path, _ in entries
        ]
        self.managed_candidate = candidate
        return {"managed_revision": self.managed_revision}, changes, True

    async def _role_effects(
        self, item: ConfigurationOperation, review: dict, revision: dict
    ) -> None:
        if item.target_id is None:
            return
        old = next(role for role in self.snapshot.roles if role.id == item.target_id)
        new = self.roles[old.id]
        assignments = tuple(
            agent
            for agent in self.snapshot.agents
            if agent.role_settings and agent.role_settings.role_id == old.id
        )
        revision["role_membership"] = _digest([_agent_state(agent) for agent in assignments])
        modified = {path for path, _ in _flatten(item.fields.get("overrides", {}))}
        for agent in assignments:
            if not self.visible_agent(agent):
                self.reject(item)
            before, after = await self.effective(agent, old), await self.effective(agent, new)
            if _scope_expanded(before.access_scope, after.access_scope):
                self.reject(item, "authority_expansion")
            changes = _setting_diffs(before, after)
            review["affected_resources"].append(
                {
                    "kind": "agent",
                    "id": agent.id,
                    "changes": changes,
                    "pinned_exception": any(
                        path in modified
                        for path, _ in _flatten(agent.role_settings.overrides.to_dict())
                    ),
                }
            )

    async def _agent_effects(
        self, item: ConfigurationOperation, review: dict, revision: dict
    ) -> None:
        if item.target_id is None:
            return
        current = next(agent for agent in self.snapshot.agents if agent.id == item.target_id)
        proposed = self.agents[current.id]
        before = await self.effective(current, current.role)
        after = await self.effective(proposed, proposed.role)
        if _scope_expanded(before.access_scope, after.access_scope):
            self.reject(item, "authority_expansion")
        revision["effective_settings"] = _digest(before.to_dict())
        defaults = await self.read_defaults(current.workspace_id)
        original_role = next(
            (
                role
                for role in self.snapshot.roles
                if current.role_settings and role.id == current.role_settings.role_id
            ),
            None,
        )
        revision["inheritance"] = _digest(
            (
                defaults.to_dict(),
                original_role.overrides.to_dict() if original_role else None,
            )
        )
        review["affected_resources"].append(
            {
                "kind": "agent",
                "id": current.id,
                "changes": _setting_diffs(before, after),
                "pinned_exception": False,
            }
        )

    async def check_authority(self, proposer: Agent, baseline: AgentSettingValues) -> None:
        """Check both pre-edit and projected roles for each reachable executor."""
        originals = {agent.id: agent for agent in self.snapshot.agents}
        original_roles = {role.id: role for role in self.snapshot.roles}
        visited = set()
        candidates = [proposer.id]
        while candidates:
            identity = candidates.pop()
            if identity in visited:
                continue
            visited.add(identity)
            original = originals.get(identity)
            proposed = self.agents.get(identity)
            if original is None or proposed is None:
                raise InvalidChangePlan((PlanDiagnostic("authority_expansion", ("items",)),))
            original_values = (
                baseline
                if original.id == proposer.id
                else await self.effective(original, original.role)
            )
            candidates.extend(original_values.enabled("delegation_executors"))
            for variant in (original, proposed):
                role_id = variant.role_settings.role_id if variant.role_settings else None
                for role in (original_roles.get(role_id), self.roles.get(role_id)):
                    for staged in (False, True):
                        projected = await self.effective(variant, role, staged=staged)
                        if _authority_expanded(original_values, projected):
                            raise InvalidChangePlan(
                                (PlanDiagnostic("authority_expansion", ("items",)),)
                            )
            if (proposed.backend_id, proposed.model) != (original.backend_id, original.model):
                raise InvalidChangePlan((PlanDiagnostic("authority_expansion", ("items",)),))
            if proposed.max_steps > original.max_steps:
                raise InvalidChangePlan((PlanDiagnostic("authority_expansion", ("items",)),))


def _agent_state(agent: Agent) -> dict:
    return {
        "id": agent.id,
        "name": agent.name,
        "backend_id": agent.backend_id,
        "model": agent.model,
        "system_prompt": agent.system_prompt,
        "max_steps": agent.max_steps,
        "workspace_id": agent.workspace_id,
        "archived": agent.archived,
        "settings": {
            "role": {"kind": "existing", "id": agent.role_settings.role_id}
            if agent.role_settings and agent.role_settings.role_id
            else None,
            "overrides": agent.role_settings.overrides.to_dict() if agent.role_settings else {},
        },
        "capability_ceiling": agent.capability_ceiling,
    }


def _setting_diffs(before: AgentSettingValues, after: AgentSettingValues) -> list[dict]:
    old, new = dict(_flatten(before.to_dict())), dict(_flatten(after.to_dict()))
    return [
        {
            "path": list(path),
            "before": [_setting_value(old, path)],
            "after": [_setting_value(new, path)],
        }
        for path in sorted(old.keys() | new.keys())
        if old.get(path) != new.get(path)
    ]


def _setting_value(values: dict, path: tuple[str, ...]) -> dict:
    return (
        {"source": "inherited", "value": _safe(values[path])}
        if path in values
        else {"source": "unset"}
    )


def _render_resets(changes: list[dict], inherited: dict, *, prefix: tuple[str, ...]) -> None:
    for change in changes:
        path = tuple(change["path"])
        if path[: len(prefix)] != prefix or change["after"][0].get("value") is not None:
            continue
        resolved = _value_at(inherited, path[len(prefix) :])
        if resolved["source"] != "unset":
            resolved["source"] = "inherited"
        change["after"] = [resolved]


def _config_values(path: tuple[str, ...], runtime: dict, managed: dict) -> list[dict]:
    return [
        {"source": source, "value": _safe(options[path])}
        if path in options
        else {"source": "unset"}
        for source, options in (("running", runtime), ("staged", managed))
    ]


def _authority_expanded(before: AgentSettingValues, after: AgentSettingValues) -> bool:
    for group in ("skills", "integrations", "tools", "delegation_executors"):
        if set(after.enabled(group)) - set(before.enabled(group)):
            return True
    for name in ("system_information", "change_plans", "memory_save_on_events"):
        if getattr(after, name) is True and getattr(before, name) is not True:
            return True
    for name in ("max_active", "max_depth"):
        if getattr(after.delegation(), name) > getattr(before.delegation(), name):
            return True
    return _scope_expanded(before.access_scope, after.access_scope)


def _scope_expanded(before: AccessScope | None, after: AccessScope | None) -> bool:
    order = (AccessScope.project, AccessScope.workspace, AccessScope.everywhere)
    return order.index(after or AccessScope.everywhere) > order.index(
        before or AccessScope.everywhere
    )
