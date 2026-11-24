# Design

## Context

Agents store ordered managed links and a separate ordered list of disk names. At turn start the runtime adds the current names of linked managed Skills after the disk names, takes the first occurrence of each name, and selects among the active project, active workspace, and linked managed candidates. The HTTP Agent form currently edits managed IDs. Startup disk catalog records carry a scope ID and display label. Project catalog records currently lack a workspace relationship.

## Goals / Non-Goals

**Goals.** Make the scope of each new attachment explicit, preserve existing agent behavior on upgrade, and keep catalog paths consistent with live turn resolution.

**Non-Goals.** Session response shape, Skill tool input by name, managed CRUD, disk discovery layouts, and filesystem trust remain under their existing contracts.

## Decisions

### Use logical paths and stable scope IDs

Use `/<name>`, `/<workspace-id>/<name>`, and `/<workspace-id>/<project-id>/<name>`. Existing workspace and project IDs identify scopes and display labels name them in the UI. A basename can repeat and change, so it cannot identify a workspace. Physical paths would expose machine-specific configuration and conflate attachment lookup with file access.

Trim Skill names using the current comparison rule. Encode segments from UTF-8 with uppercase percent escapes. Leave ASCII letters, digits, hyphens, underscores, and dots literal, with complete dot-only segments encoded when they are `.` or `..`. Escape literal slashes, percent signs, stars, and tildes. Validate by decoding and canonical re-encoding once. Scope segments also have to satisfy the applicable opaque-ID constraints. Match logical values as data and continue reading files through the existing discovery and trust checks.

Managed records sharing a legacy comparison name each use a `/<name>~<id>` discriminator while the collision exists. Their resource IDs give the references distinct identities. If multiple attached managed records still match a name at global precedence, use existing opaque-ID ordering to break that tie. Managed attachments store the selected record ID. Responses derive the current path from that record so an attached Skill follows a rename or a change in its duplicate group and continues to prevent deletion.

### Align catalog scopes with live scopes

Use the existing configured-root scope ID derivation for the default workspace and for configured catalog workspaces and projects. At startup assign each project root to the deepest configured workspace root that canonically contains it. Existing explicit context identities remain authoritative when supplied. A project outside every configured workspace stays in the read-only catalog without a selectable path. A project entry qualifies as a live match only when both IDs match the active context. This makes a catalog selection round-trip through the same scope identity used by discovery without using the process working directory.

Use the existing startup snapshot to validate newly selected disk references. Keep previously saved disk paths when catalog entries disappear, and recalculate effective matches from the trusted live sources every turn. Disk rows with the same scope and name share a selectable path. The existing per-scope discovery precedence chooses their live representative, regardless of catalog page order.

### Keep one ordered attachment list with compatible selector types

Store an ordered list with a managed record link, a disk scope and logical name, or one of the existing name-based selectors. Preserve managed references under foreign-key protection and update the list atomically with agent settings. Two parallel attachment arrays would lose interleaving when a client edits a mixed list.

Represent migrated bare-name selectors as `/*/<name>` and migrated managed-ID selectors as `/*/<name>~<id>`. These spellings round-trip saved behavior, and a qualified write can retain or remove a saved selector. New managed-ID writes through the legacy API can still create its legacy selector. A legacy PATCH replaces the managed projection, retaining the selector kind of each retained managed ID. Fill existing managed positions in submitted order, append excess managed entries after the last such position or at the end when none exist, and preserve the relative order of all other entries. A qualified PATCH replaces the full list. Reject both fields in a single write.

A qualified reference contributes its matching definition when its scope is eligible. For a legacy selector, retain the old name lookup through visible disk candidates and the managed records reachable by legacy managed links. A managed legacy link contributes its current name. Group contributing candidates by normalized name and pick the most local one. Keep the output position anchored to the earliest contributing attachment. Capture the effective set once per turn so the existing model-facing name and body stay consistent throughout the turn.

## Risks / Trade-offs

- A single qualified attachment pins a scope. Select several paths with the same name to get fallback, and retain legacy selectors during upgrade to preserve implicit overrides.
- The startup catalog can lag live files. A previously attached unavailable path remains visible in the Agent form and becomes effective again if a matching file returns to its eligible scope.
- Legacy names and managed links can resolve to the same effective Skill. Preserve both persisted references and deduplicate only the effective set.
- The main session Skill snapshot requirements and current session reads describe different lifetimes. Keep the existing session read behavior during implementation and verify that attachment edits continue to affect the next turn.

## Migration Plan

Integrate after the workspace-scope behavior lands. Update the contract and conformance coverage first. On SQLite upgrade, take the existing verified pre-migration backup and migrate each agent's bare names first and its managed links second in their stored positions, including archived agents. Validate that managed deletion protection, reference counts, session history, and effective order are preserved. Apply equivalent behavior in the in-memory store.

Rollback uses the verified pre-migration backup and its matching code with the service stopped. Restoring that backup discards writes since the upgrade. Keep `skill_ids` available throughout the v1 rollout so clients can adopt the new capability independently.
