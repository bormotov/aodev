# Design

## Context

The completed `introduce-projects` change supplies internal project registration, durable session membership, and live turn resolution. The stores have project create, get and list operations. SQLite already enforces a restricted session foreign key. The HTTP server omits project membership from its session DTOs and builds its existing disk catalog from a startup snapshot with confirmed workspace installs applied afterward.

## Goals / Non-Goals

Keep the shared contract additive and node-agnostic. Reuse the session relationship and the same directory trust and Skill discovery rules used by turns. Use the project directory for Skill discovery and keep workspace tool execution rooted in its existing workspace configuration.

## Decisions

### Expose workspace ownership explicitly

Use a workspace collection and a workspace-qualified detail path. This lets list and create target a workspace using an opaque ID even in deployments with multiple workspaces. The Python server exposes its active configured workspace via the existing `getInfo.active_workspace_id`. Additional roots configured for catalog discovery retain their catalog role. Register project routes only when a project store and an active workspace are configured. The session and catalog selectors use that same active workspace.

Use workspace-relative directory values on the wire. Resolve them against the configured workspace, canonicalize them using the existing registration helper and check directory access and containment. The Python store can keep its canonical paths. Project responses derive their directory from the recorded path relative to the workspace, even if the directory has since disappeared. Use field-scoped Problems with safe detail that omits host paths. Preserve directoryless projects and recheck eligibility at discovery time.

### Serialize project writes with membership changes

Extend the existing project-store operations with scoped pagination, partial updates and deletion. Normalize names at write and check uniqueness under the same lock or transaction as the write, including internal registration. A serialized SQLite write transaction can check trimmed legacy names and keep old duplicates editable without an index migration. Apply the same observable behavior to the in-memory store. Use the existing session foreign key as a second integrity check, with typed errors for missing projects, name conflicts and projects in use.

Reuse both session creation paths and perform project ownership and agent eligibility checks inside the existing write operation. Validate the project before creating an inline agent. Add the project predicate to session queries before cursor pagination and map the stored ID through all HTTP session representations. Use the ID as the membership reference so a rename or directory change requires no session rewrite.

### Add a metadata catalog alongside the existing listing operations

Use a dedicated endpoint because the managed list serves editable Skill records and the disk list serves a startup metadata snapshot. Gather managed metadata and safe disk metadata from the active workspace and selected stored project roots. Reuse the existing scanner and canonical attachment builder, use the persisted project name in labels, and include the active workspace's definitions for directoryless projects. Apply selectors before scanning unrelated project directories and use a stable sort key such as origin, scope ID and Skill ID for pagination. Name collisions across layers stay visible.

Make current contextual references usable by existing Agent create and patch. Supplement their startup reference lookup with the same discovery and scope eligibility checks for relevant contextual references. Preserve existing configured-root and legacy alias handling, as well as the ability to retain saved references after a source disappears. Project CRUD changes only records. Catalog reads and subsequent turns resolve the new project state on demand.

### Keep contract checks independent of the host implementation

Add the OpenAPI operations, shared schemas, feature flags and examples first. Run the new HTTP tests against a documented workspace fixture with known relative paths and Skill definitions. The fixture is provisioned outside the tests so the suite depends only on HTTP, advertised capabilities and fixture inputs. Keep the Python conformance server's existing disk-free mode and use a separate configured Python server to exercise filesystem-dependent contract cases.

## Risks / Trade-offs

- Directories can disappear or become inaccessible after a write. Reuse discovery-time eligibility checks and preserve project membership so listings and turns can use the remaining layers.
- An unscoped catalog may scan multiple project directories. Filter scopes first, share scans for identical roots during a request, and perform filesystem I/O off the HTTP event loop.
- Existing stored projects can have duplicate comparison names. Preserve their IDs and memberships and allow edits that keep the comparison name.

## Migration Plan

Existing schema versions 12 and 13 already store project membership and compatibility aliases. Reuse those fields and deploy the additive contract under capability discovery. The proposed writes and reads need no schema migration. Rolling back the HTTP implementation removes the new operations and leaves existing project records and sessions readable by the preceding project-aware implementation.
