# Design

## Context

The web creation form preselects capabilities that existing v1 clients can omit to receive empty selections. An agent's existing workspace binding controls eligibility. Project membership belongs to the session. Archived agents can still run in existing sessions.

## Goals / Non-Goals

Share defaults and the resolution algorithm across clients. Preserve v1 clients, stable references, ordering and explicit choices. Exclude role composition, agent restoration, session overrides, changes to listing eligibility, execution isolation and system-supplied roles.

## Decisions

### Add an opt-in v1 representation

Advertise agent-roles. Add authenticated /roles collection and detail operations, /roles/{id}/agents, duplicate, archive and restore actions, and GET /agent-defaults under the existing API base. Use existing error envelopes and cursors. Require only name for role creation. Reuse typed strict schemas for overrides on both resources. Keep backend and name required on AgentCreate.

An empty settings object opts into inheritance. Its role_id is nullable and overrides are sparse. Absence of settings on an existing v1 create retains historical omissions because silently enabling tools would expand permissions. Existing clients read resolved legacy fields. Translate legacy replacement writes only for supplied groups into explicit choices for current items. Preserve unrelated pins and role membership. Never mix legacy selection fields with settings on one write. PATCH omission preserves, null at an override leaf removes, and false pins off. Distinguish null role_id from no patch. Return inherited values and sparse choices separately so a client can display provenance without comparing values. Refresh after saves and changes of role or context.

### Resolve individual settings

Keep immutable release rules on the server. Use catalog IDs, canonical qualified Skill references, tool names and executor IDs as keys. Preserve legacy managed-ID lookup, unresolved entries and ordered selection precedence with separate ordering metadata. Keep inherited order for retained items and append additions in saved order. A disabled integration stops its own contributions. Independently selected Skills retain their own source and existing collision rules.

Use current web creation defaults for supported catalogs. For settings with no web toggle, preserve existing registration behavior via runtime gates. Memory event saving inherits the existing server policy when neither layer pins it (shipped value false). Keep that existing policy separate from the read-only release defaults. Use workspace as the initial intended scope for existing workspace-bound agents and everywhere for global agents, matching existing binding labels. Scope does not grant additional visibility or filesystem access. Never infer project isolation from a starting directory. Document actual limits of command execution and file access.

### Persist links and sparse choices

Store global roles, stable references and overrides transactionally. Enforce active-name uniqueness and check all references in the archive transaction. Include archived agents even across workspace filters. An archived agent can indefinitely prevent role archival. Preserve that consequence. Restore a role with an optional replacement name in the same transaction. Duplicate copies explicit choices only.

Resolve a consistent snapshot at turn start across HTTP, CLI and delegated runs. Reuse existing context and readiness checks. Avoid materializing a copy on role edits because copies lose inheritance and require fan-out updates.

Check stored positive managed Skill selections on all agents and roles in the Skill deletion transaction. Use stable managed IDs for pins so renaming a Skill preserves its references. Validate new managed selections in the write transaction. A reset removes the reference, and an explicit exclusion or a release default alone permits deletion.

### Ship editors before the wider switch rollout

Build one controlled, labelled switch and a separate settings row with fixed reset space. Compute preview from the returned parent layers and unsaved changes. Never serialize untouched preview values. Keep multi-selection lists distinct from independent permission switches. The following change reuses this component elsewhere.

Use the same switch shape for every Boolean inheritance layer. System defaults and role values in the agent editor, and system defaults in the role editor, are disabled switches. The final layer (role or agent) is the editable switch and owns the adjacent Reset action. Label columns as System defaults, the selected role, and Agent value so the chain reads left to right without raw Boolean text.

The Roles page uses the shared catalog layout: a filter and role list in the left pane, with the selected role or Create role form in the right pane. Reuse the catalog list-entry style and keep actions out of the list. The page action starts creation; the list filter stays dedicated to finding roles. Put Duplicate and Archive/Restore at the bottom of the selected role's detail editor.

## Risks / Trade-offs

- Catalogs can be unavailable during upgrade. Preserve legacy selections until the applicable baseline can be resolved and avoid treating a failed lookup as empty.
- New enabled-by-default entries flow to existing agents. Show the source and explain this in release documentation.
- Workspace eligibility can hide a referencing agent. Provide the blocking identity and indicate the relevant workspace without bypassing normal edit checks.

## Migration Plan

1. Back up storage and introduce additive structures and a durable migration marker. Obtain the upgrade baseline for each binding, including archived agents.
2. Compare legacy configured choices against that baseline once, before runtime filtering. Carry forward exceptions in both directions, stable IDs, ordering and unresolved selections. Leave membership empty. Preserve inherited event-saving semantics.
3. Verify equivalent configured selections, restart idempotence and legacy request behavior before enabling the capability. Deploy the generated client after server support.
4. On failure roll back the transaction. For a deployed downgrade stop writes and restore the matching pre-upgrade backup and binary together. Reconcile later writes before downgrading.
