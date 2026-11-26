# Design

## Context

`skill_discovery.py` builds both the regular server startup catalog and the live file candidates used by turns. The contextual catalog discovers workspace and project files on demand. `SkillRef` distinguishes managed, scoped disk, and emitted legacy references, and SQLite stores disk references as strings in the ordered attachment table. The existing disk scanner provides containment, layout parsing and provenance handling.

## Goals / Non-Goals

Use the same configured source selection and Skill identity for server turns, CLI turns, and catalog entries. Support this layer in existing databases using the current attachment storage format. The proposal defines the content and distribution boundaries.

## Decisions

### Discover application files through configuration

Add ordered `[disk_skills].built_in_roots` alongside `workspace_roots` and `project_roots`. Seed its default with an application-relative absolute root resolved from the installed Python server module. Treat each entry as a root containing the existing `.claude/skills`, `.agents/skills` and `.opencode/skills` source layouts. An explicit list replaces the default and an empty list selects no built-in roots. Register the field in the existing managed configuration, validation, and startup snapshot paths. One effective list feeds startup discovery and regular CLI and server turn composition. A separate discovery service or managed record seeding would duplicate the source of truth.

Reuse the disk scanner for trust checks, traversal, flat and package layouts, parsing, and logs. Deduplicate canonical roots within the built-in role. For turn resolution, retain the existing source precedence within each root and take the first root with a valid definition of each name. List all valid candidates for browsing, including namesakes. Keep built-in roots independent of session context, and use a dedicated application root outside editable Skill locations. Preserve the no-scan behavior of the deterministic conformance profile.

### Keep qualified references stable

Use `/!/<encoded-name>` for the built-in origin. The `!` segment is outside the valid opaque scope ID alphabet and distinct from the emitted legacy `*` marker. This lets a built-in Skill and a managed namesake coexist and keeps the same attachment usable if installation paths or content change. Persist the canonical value in the existing disk-reference field. Continue resolving managed links by their durable IDs and keep all existing reference forms and legacy managed projections.

A new built-in attachment is available to any eligible agent. Apply the usual validation and error mapping for a new unavailable reference and allow retained references to survive unrelated edits or valid scope changes. A retained reference temporarily absent from disk contributes no candidate. Assign built-in IDs in a separate origin namespace so entries from different layers remain distinct. The durable attachment depends on the logical name and origin.

### Extend resolution at the existing selection boundary

Make built-in Skills eligible independently of workspace binding. Rank eligible candidates project, workspace, managed global, then built-in. A qualified built-in attachment contributes its own origin. Other qualified attachments and compatible legacy selectors contribute candidates according to their current rules. This preserves explicit selection, ordering by the first contributing attachment, and legacy shadowing. If a ready selected integration contributes a same-name managed Skill, give it precedence over a built-in winner while preserving existing conflict behavior among user Skills.

### Extend the catalog and reuse selection controls

Support `include_built_in=true` on the disk catalog and on the contextual catalog wherever that catalog is available. Capability discovery allows current clients to continue receiving their existing variants by default. Model the new built-in metadata variant without a workspace or project scope ID. Apply inclusion and scope filters before pagination. The disk catalog uses the existing startup snapshot, and contextual reads include the built-in definitions through the existing catalog assembly. The disk catalog also provides the listing on installations without an active workspace. Managed Skill endpoints and install target selection continue using their existing stores and destinations.

In WebUI, request the new variant only when advertised. Extend the current read-only rows and Agent options to use the server's explicit origin, admit built-in references for workspace-bound agents, and avoid duplicate selection options when catalogs share a reference.

## Risks / Trade-offs

- Built-in content may be removed or renamed in a later release. Keep the attachment selectable for removal and restore resolution if the same logical name returns.
- Two built-in roots may provide one name. Preserve the configured root order for deterministic resolution and show the independent files in the catalog.
- The startup catalog may differ from live turn resolution if installed files change mid-process. Preserve the established startup snapshot behavior and refresh it at next launch.

## Migration Plan

Use the existing SQLite schema and preserve existing user content and attachments on upgrade. Versions predating this change cannot parse newly saved built-in references. A downgrade to such a version requires detaching built-in references with a supporting version before opening the database with older code.
