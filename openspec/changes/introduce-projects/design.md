# Design

## Context

The Skill resolver already handles project candidates, qualified attachments, and workspace-bound agents. Today the CLI graph and server turn runner use a default or injected `SkillContext`. The project fields in that context require both an ID and a root. The startup catalog separately derives opaque scope IDs for configured project roots and uses the deepest configured workspace containing each root. Sessions store an agent reference, and SQLite is at schema version 11.

## Goals / Non-Goals

- Give internal callers a way to record a project and create a session associated with it. Keep the association across restarts and reuse the current turn resolver.
- Keep filesystem eligibility in server wiring and discovery. The domain and store carry opaque workspace and project IDs.
- Project reassignment, deletion, workspace discovery, and public project management are outside this change. The project directory serves as a Skill source. Workspace tool roots and working directories follow their existing configuration.

## Decisions

### Store project identity and session membership

Add a small `Project` value to core and internal store operations to create, read, and enumerate projects. Persist the opaque ID, existing workspace ID, display name, and optional directory. Use the existing workspace identity supplied by the host. The single-host implementation already recognizes the active configured workspace and additional configured catalog workspaces, so a separate workspace table is unnecessary here.

Store a nullable `project_id` on the session. Support it as an optional argument on internal creation paths, including creation by agent reference. The internal caller provides the workspace context, and the store validates project existence, workspace ownership, and any agent workspace binding before writing a session. Use a SQLite foreign key and transaction, with corresponding validation under the in-memory store lock. Titles, display names, and historical `project_label` fields can be duplicated and have no role in determining membership.

### Build the Skill context from each session

Use a shared server-layer helper from `wiring.build_graph` and `TurnRunner`. Resolve the stored project with its owning workspace identity and locate the workspace root through explicit host context or the existing canonical-root identity calculation for configured roots. For a projectless session use the existing workspace default. Treat any injected project context as input to workspace and catalog setup. Turn activation comes from the session's stored membership. With no available owning workspace context, only global definitions are eligible.

Allow `SkillContext` to carry a project ID with an absent root. At registration, canonicalize any supplied directory and verify it is an existing directory inside the owning workspace. At turn startup, recheck containment and eligibility before discovery, since a path can disappear or start resolving elsewhere. Reuse the current trust policy, scanner, and resolver. Build the effective configuration once per turn so file changes apply on the next turn. Legacy name-based attachments keep implicit overrides. Explicit qualified attachments keep their scope, and among eligible selected definitions the most local definition wins.

### Include stored projects in the catalog

Load stored projects before the regular server builds its startup snapshot. Use each project's recorded owner for qualification. Scan each canonical project root once and reuse its discovered metadata wherever that root has multiple scope identities. Keep configured legacy project roots as catalog entries. When a project is first registered for the same workspace and canonical root as a configured legacy scope, persist that scope as a compatibility alias on that project. Keep each legacy scope linked to at most one project, even if several projects share a directory. Use the stored project ID for canonical qualified references. This preserves existing attachments without rewriting agent records during migration.

The catalog already supports workspace eligibility for qualified attachments. Project entries supply the owning workspace ID to that check. A global agent can select definitions from multiple projects, while turn resolution admits the project scope of the stored session only. Catalog discovery retains its startup snapshot behavior, so a project recorded after startup participates in live session resolution immediately and appears in that snapshot after restart. Conformance retains its disk-free profile.

## Risks / Trade-offs

- Checked-out directories can move, disappear, or resolve outside the workspace. Recheck the registered root before either catalog or live discovery and fall back to eligible lower layers while retaining membership.
- An injected project previously applied to all turns in its graph or runner. Internal callers that need project Skills will supply a stored project association when creating the session.
- A legacy catalog root can overlap several configured workspaces. Preserve its existing qualified reference and apply compatibility only when both the workspace ID and canonical root match, so a nested workspace cannot widen visibility.

## Migration Plan

Add the project table and nullable session reference in the next ordered SQLite migration, using the existing verified versioned backup workflow. Existing sessions receive null memberships. Keep existing project-root configuration and attachment records, and start populating project records through internal callers. Roll back by stopping the server and restoring the verified backup with the matching older code. Restoring discards writes since the upgrade.
