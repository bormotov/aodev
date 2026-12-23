"""Conditionally apply immutable configuration reviews with durable item outcomes."""

from __future__ import annotations

import json
from dataclasses import replace
from graphlib import TopologicalSorter

from aodev_core.agent_roles import RoleId
from aodev_core.change_plans import PlanItemState, PlanJournalEntry
from aodev_core.errors import (
    AgentConflict,
    ProjectConflict,
    RoleNameConflict,
    SkillConflict,
    StorageError,
)

from aodev_server.change_plan_application import ChangePlanApplication
from aodev_server.change_plans import InvalidChangePlan
from aodev_server.configuration_plan_review import project_configuration
from aodev_server.configuration_plans import ConfigurationPlan
from aodev_server.managed_config import ManagedRevisionConflict


def _remap(value, identities):
    if isinstance(value, str):
        if value.startswith("/"):
            from aodev_core.skill_refs import SkillRef

            try:
                ref = SkillRef.parse(value)
                if ref.managed_id in identities:
                    return str(replace(ref, managed_id=identities[ref.managed_id]))
            except ValueError:
                pass
        for old, new in identities.items():
            if value == old:
                return new
        return value
    if isinstance(value, dict):
        return {_remap(k, identities): _remap(v, identities) for k, v in value.items()}
    if isinstance(value, list):
        return [_remap(v, identities) for v in value]
    return value


def _agent_record(agent, identities):
    settings = agent.role_settings
    if settings is not None:
        settings = replace(
            settings,
            role_id=RoleId(identities.get(settings.role_id, settings.role_id))
            if settings.role_id is not None
            else None,
            overrides=type(settings.overrides)().patch(
                _remap(settings.overrides.to_dict(), identities)
            ),
        )
    role = agent.role
    if role is not None:
        role = replace(role, id=RoleId(identities.get(role.id, role.id)))
    return replace(
        agent,
        id=identities.get(agent.id, agent.id),
        workspace_id=identities.get(agent.workspace_id, agent.workspace_id),
        role_settings=settings,
        role=role,
    )


class _DirectoryApplication(ChangePlanApplication):
    async def _record(self, item, state, details, next_sequence):
        from aodev_server.change_plan_application import PlanItemResult

        return PlanItemResult(item.key, item.kind, state, details)


def _revision(revision):
    return {key: value for key, value in revision.items() if key != "advisory"}


class _TargetUnavailable(ValueError):
    pass


async def _project_available(plan, context, key):
    """Exclude stale targets and their dependents while revalidating independent items."""
    remaining = list(plan.items)
    while remaining:
        try:
            result = await project_configuration(ConfigurationPlan(tuple(remaining)), context)
            if key not in result[0].revisions:
                raise _TargetUnavailable()
            return result
        except InvalidChangePlan as exc:
            path = exc.diagnostics[0].path if exc.diagnostics else ()
            if len(path) < 2 or path[0] != "items" or not isinstance(path[1], int):
                raise
            if not 0 <= path[1] < len(remaining):
                raise
            removed = {remaining[path[1]].key}
            for item in remaining:
                if any(dep in removed for dep in item.dependencies):
                    removed.add(item.key)
            # Dependencies can appear later or earlier in proposal order.
            while True:
                expanded = removed | {
                    item.key
                    for item in remaining
                    if any(dep in removed for dep in item.dependencies)
                }
                if expanded == removed:
                    break
                removed = expanded
            if key in removed:
                raise _TargetUnavailable() from exc
            remaining = [item for item in remaining if item.key not in removed]
    raise _TargetUnavailable()


async def apply_configuration(
    store, stored, plan: ConfigurationPlan, request, context_factory, settings
):
    """Recheck each item under a write lock and commit its outcome with the edit."""
    from aodev_core.change_plans import DirectoryIdentity

    from aodev_server.change_plan_application import _DirectoryPublication

    expected = json.loads(stored.revisions_json or "{}")
    items = {item.key: item for item in plan.items}
    order = tuple(TopologicalSorter({i.key: i.dependencies for i in plan.items}).static_order())
    application = _DirectoryApplication(
        store=store, settings=settings, clock=None, plan_id=stored.id
    )
    journal = await store.list_change_plan_items(stored.id)
    finished = {}
    identities = {}
    publications = {}
    managed_intents = {}
    sequences = {}
    checkpoint = -1
    for entry in journal:
        sequences[entry.item_key] = max(sequences.get(entry.item_key, 0), entry.sequence + 1)
        data = json.loads(entry.details_json)
        if entry.state is PlanItemState.IN_PROGRESS:
            if data.get("phase") == "staged":
                publications[entry.item_key] = _DirectoryPublication(
                    DirectoryIdentity(data["device"], data["inode"]),
                    DirectoryIdentity(data["root_device"], data["root_inode"]),
                    data["stage"],
                )
            elif data.get("phase") == "managed":
                managed_intents[entry.item_key] = data["intent"]
        else:
            finished[entry.item_key] = entry
            identities.update(data.get("identities", {}))
            if data.get("checkpoint", -1) > checkpoint:
                checkpoint = data["checkpoint"]
                expected = data.get("remaining_revisions", expected)
    for key, entry in finished.items():
        item = items[key]
        if entry.state is PlanItemState.CREATED and item.kind == "workspace":
            from aodev_server.change_plans import CreateWorkspace

            legacy = CreateWorkspace(key=key, kind="workspace", **item.fields)
            await application._remember_created(
                key, legacy, entry.state, json.loads(entry.details_json)
            )

    async def current_context(extra=()):
        context = await context_factory(stored, request)
        applied = {
            key
            for key, entry in finished.items()
            if entry.state in (PlanItemState.CREATED, PlanItemState.UPDATED)
        }
        return replace(context, applied_keys=frozenset(applied.union(extra)))

    for key in order:
        if key in finished:
            continue
        item = items[key]
        missing = [
            dep
            for dep in item.dependencies
            if dep not in finished
            or finished[dep].state not in (PlanItemState.CREATED, PlanItemState.UPDATED)
        ]
        state, details = PlanItemState.FAILED, {}
        prior_identities = identities.copy()
        if missing:
            state, details = PlanItemState.SKIPPED_DEPENDENCY, {"missing": missing}
        else:
            try:
                if item.kind in {"backend", "managed_config"}:
                    intent = managed_intents.get(key)
                    async with store.configuration_transaction():
                        context = await current_context((key,) if intent else ())
                        review, _ = await _project_available(plan, context, key)
                        actual = review.revisions[key]
                        if intent is None and _revision(actual) != _revision(expected[key]):
                            raise ValueError("stale_target")
                        managed = context.managed
                        if managed is None:
                            raise ValueError("managed configuration unavailable")
                        body = (
                            {"backends": [{"id": item.target_id, **item.fields}]}
                            if item.kind == "backend"
                            else item.fields
                        )
                        if intent is None:
                            import asyncio

                            intent = await asyncio.to_thread(
                                managed.prepare_plan_write, actual["managed"], body
                            )
                    if key not in managed_intents:
                        entry = PlanJournalEntry(
                            stored.id,
                            key,
                            sequences.get(key, 0),
                            PlanItemState.IN_PROGRESS,
                            json.dumps({"phase": "managed", "intent": intent}, ensure_ascii=False),
                        )
                        if not await store.append_change_plan_item(entry):
                            raise StorageError("cannot record managed publication intent")
                        sequences[key] = entry.sequence + 1
                    async with store.configuration_transaction():
                        context = await current_context((key,) if intent else ())
                        review, _ = await _project_available(plan, context, key)
                        if _revision(review.revisions[key]) != _revision(expected[key]):
                            # A recovered publication changes only the managed revision.
                            if key not in managed_intents:
                                raise ValueError("stale_target")
                        import asyncio

                        before = review.revisions
                        await asyncio.to_thread(managed.publish_plan_write, intent, body)
                        fresh = await current_context((key,))
                        refreshed, _ = await _project_available(plan, fresh, key)
                        for other in expected:
                            if (
                                other in refreshed.revisions
                                and other in before
                                and items[other].kind in {"backend", "managed_config"}
                                and _revision(before[other]) == _revision(expected[other])
                            ):
                                expected[other] = refreshed.revisions[other]
                        state = (
                            PlanItemState.CREATED
                            if item.operation == "create"
                            else PlanItemState.UPDATED
                        )
                        checkpoint += 1
                        details = {
                            "checkpoint": checkpoint,
                            "remaining_revisions": expected,
                            "identities": identities.copy(),
                        }
                        if item.target_id:
                            details["resource_id"] = item.target_id
                        entry = PlanJournalEntry(
                            stored.id,
                            key,
                            sequences.get(key, 0),
                            state,
                            json.dumps(details, ensure_ascii=False, sort_keys=True),
                        )
                        if not await store.append_change_plan_item(entry):
                            raise StorageError("cannot record managed outcome")
                        finished[key] = entry
                    continue
                # Directory publication has a durable staging record outside the DB transaction.
                if (
                    item.operation == "create"
                    and item.kind in {"workspace", "project"}
                    and item.fields.get("directory")
                ):
                    async with store.configuration_transaction():
                        context = await current_context()
                        review, _ = await _project_available(plan, context, key)
                        valid = _revision(review.revisions[key]) == _revision(expected[key])
                        advisory = review.revisions[key].get("advisory")
                    if valid and not advisory:
                        publications[key] = await _stage_directory(
                            application, item, request, publications.get(key), sequences
                        )
                async with store.configuration_transaction():
                    context = await current_context()
                    review, projector = await _project_available(plan, context, key)
                    actual = review.revisions[key]
                    advisory = actual.get("advisory")
                    if advisory == "directory_exists" and key in publications:
                        advisory = None
                    if advisory or _revision(actual) != _revision(expected[key]):
                        state, details = (
                            PlanItemState.CONFLICT,
                            {"reason": advisory or "stale_target"},
                        )
                    else:
                        before = review.revisions
                        async with store.configuration_transaction():
                            resource_id = await _apply_item(
                                store,
                                item,
                                projector,
                                identities,
                                application,
                                request,
                                publications.get(key),
                                sequences,
                            )
                            state = (
                                PlanItemState.CREATED
                                if item.operation == "create"
                                else PlanItemState.UPDATED
                            )
                            details = {"resource_id": resource_id} if resource_id else {}
                            fresh = await current_context((key,))
                            refreshed, _ = await _project_available(plan, fresh, key)
                            expected = {
                                k: refreshed.revisions[k]
                                if k in before
                                and k in refreshed.revisions
                                and _revision(before[k]) == _revision(expected[k])
                                else expected[k]
                                for k in expected
                            }
                            checkpoint += 1
                            details.update(
                                identities=identities.copy(),
                                checkpoint=checkpoint,
                                remaining_revisions=expected,
                            )
                    entry = PlanJournalEntry(
                        stored.id,
                        key,
                        sequences.get(key, 0),
                        state,
                        json.dumps(details, ensure_ascii=False, sort_keys=True),
                    )
                    if not await store.append_change_plan_item(entry):
                        raise StorageError("cannot record configuration outcome")
                    finished[key] = entry
                    continue
            except _TargetUnavailable:
                identities = prior_identities
                state, details = PlanItemState.CONFLICT, {"reason": "stale_target"}
            except (
                ManagedRevisionConflict,
                AgentConflict,
                ProjectConflict,
                RoleNameConflict,
                SkillConflict,
            ):
                identities = prior_identities
                state, details = PlanItemState.CONFLICT, {"reason": "stale_target"}
            except (InvalidChangePlan, ValueError, PermissionError):
                identities = prior_identities
                state, details = PlanItemState.FAILED, {"reason": "authority_revoked"}
        entry = PlanJournalEntry(
            stored.id,
            key,
            sequences.get(key, 0),
            state,
            json.dumps(details, ensure_ascii=False, sort_keys=True),
        )
        if not await store.append_change_plan_item(entry):
            raise StorageError("cannot record configuration outcome")
        finished[key] = entry


async def _stage_directory(application, item, request, publication, sequences):
    from aodev_server.change_plan_application import _DirectoryPublication
    from aodev_server.change_plan_files import require_root_identity
    from aodev_server.change_plans import CreateProject, CreateWorkspace, ExistingRef, PlanItemRef

    fields = item.fields
    if item.kind == "workspace":
        root = application._settings.workspace_parent
        if root is None:
            raise ValueError("workspace parent unavailable")
        identity = require_root_identity(root)
        legacy = CreateWorkspace(key=item.key, kind="workspace", **fields)
    else:
        ref = fields["workspace"]
        workspace = (
            PlanItemRef(kind="item", key=ref["key"])
            if ref["kind"] == "item"
            else ExistingRef(kind="existing", id=ref["id"])
        )
        legacy = CreateProject(
            key=item.key,
            kind="project",
            name=fields["name"],
            workspace=workspace,
            directory=fields["directory"],
        )
        resolved = application._resolve_workspace(workspace, request)
        if resolved is None:
            raise ValueError("workspace unavailable")
        _, root, identity = resolved
        identity = identity or require_root_identity(root)
    published = await application._publish_or_recover(
        legacy, root, identity, publication, sequences
    )
    # The durable staging entry contains the stage name used for recovery.
    journal = await application._store.list_change_plan_items(application._plan_id)
    staged = next(
        entry
        for entry in reversed(journal)
        if entry.item_key == item.key and entry.state is PlanItemState.IN_PROGRESS
    )
    return _DirectoryPublication(published, identity, json.loads(staged.details_json)["stage"])


async def _apply_item(
    store, item, projector, identities, application, request, publication, sequences
):
    """Write one projected resource. The caller holds the configuration transaction."""
    from aodev_server.change_plans import CreateProject, CreateWorkspace, ExistingRef, PlanItemRef

    kind, operation, fields = item.kind, item.operation, item.fields
    if operation == "create" and kind not in {"backend"}:
        synthetic = projector.synthetic[item.key]
        identities[synthetic] = application._resource_id(item.key, kind)
    identity = identities.get(item.target_id, item.target_id)
    if operation == "create" and kind != "backend":
        identity = identities[projector.synthetic[item.key]]
    if kind == "role":
        role = projector.roles[
            projector.synthetic[item.key] if operation == "create" else item.target_id
        ]
        role = replace(
            role,
            id=RoleId(identity),
            overrides=type(role.overrides)().patch(_remap(role.overrides.to_dict(), identities)),
        )
        if operation == "create":
            await store.create_role(role)
        else:
            await store.patch_role(RoleId(identity), lambda current: role)
    elif kind == "agent":
        agent = projector.agents[
            projector.synthetic[item.key] if operation == "create" else item.target_id
        ]
        agent = _agent_record(agent, identities)
        if operation == "create":
            await store.create_agent(agent)
        else:
            await store.patch_agent(
                identity,
                lambda current: replace(
                    current,
                    name=agent.name,
                    system_prompt=agent.system_prompt,
                    backend_id=agent.backend_id,
                    model=agent.model,
                    max_steps=agent.max_steps,
                    role_settings=agent.role_settings,
                    role=agent.role,
                ),
            )
    elif kind == "skill":
        skill = projector.skills[
            projector.synthetic[item.key] if operation == "create" else item.target_id
        ]
        skill = replace(skill, id=identity)
        if operation == "create":
            await store.create_managed_skill(skill)
        else:
            await store.patch_skill(
                identity,
                lambda current: replace(
                    current, name=skill.name, description=skill.description, body=skill.body
                ),
            )
    elif kind in {"workspace", "project"} and operation == "create":
        if kind == "workspace":
            legacy = CreateWorkspace(
                key=item.key, kind=kind, name=fields["name"], directory=fields["directory"]
            )
            result = await application._apply_workspace(legacy, publication, sequences)
        else:
            ref = fields["workspace"]
            workspace = (
                PlanItemRef(kind="item", key=ref["key"])
                if ref["kind"] == "item"
                else ExistingRef(kind="existing", id=ref["id"])
            )
            legacy = CreateProject(
                key=item.key,
                kind=kind,
                name=fields["name"],
                workspace=workspace,
                directory=fields.get("directory"),
            )
            result = await application._apply_project(legacy, request, publication, sequences)
        if result.state is not PlanItemState.CREATED:
            raise ValueError(result.details.get("reason", "creation_failed"))
        await application._remember_created(item.key, legacy, result.state, result.details)
        if kind == "project":
            workspace_id = application._resolve_workspace(legacy.workspace, request)[0]
            await store.patch_project(
                workspace_id,
                identity,
                lambda current: replace(
                    current,
                    board_enabled=fields.get("board_enabled", False),
                    openspec_enabled=fields.get("openspec_enabled", False),
                ),
            )
    elif kind == "workspace":
        # Registered workspace names are immutable in the original store.
        await store.rename_registered_workspace(identity, fields["name"])
    elif kind == "project":
        current = await store.get_project(identity)
        await store.patch_project(
            current.workspace_id, identity, lambda value: replace(value, **fields)
        )
    elif kind == "session":
        if set(fields) - {"title", "panel"}:
            raise ValueError("session assignment fields are not configurable")
        if "title" in fields:
            await store.set_title(identity, fields["title"])
        if "panel" in fields:
            panel = await store.get_session_panel(identity)
            await store.set_session_panel(identity, replace(panel, **fields["panel"]))
    elif kind == "integration":
        from aodev_core.integrations import IntegrationSettings

        def update(current):
            current = current or IntegrationSettings(endpoint="")
            skill = fields.get("skill")
            if "skill" in fields:
                skill_id = (
                    None
                    if skill is None
                    else (
                        identities.get(projector.synthetic[skill["key"]])
                        if skill["kind"] == "item"
                        else skill.get("id", skill.get("path"))
                    )
                )
                current = replace(current, skill_id=skill_id)
            return current

        await store.patch_integration(identity, update)
    elif kind in {"backend", "managed_config"}:
        raise ValueError("managed publication unavailable")
    else:
        raise ValueError("unsupported operation")
    return identity
