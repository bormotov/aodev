# Proposal

## Why

The current WebUI can restore an active change by name, but the archive, selected document and delta are local state. A user following a reference needs to land on the exact material under discussion, including a particular section of the implementation plan.

## What Changes

- Address an active change by its project and name and an archived change by its full archive directory name. Keep the two namespaces distinct.
- Add a read-only HTTP resolver for a change, Proposal, Design, Tasks, a Tasks section or an individual change delta. Support explicit lookup after archival, including ambiguous matches, without creating IDs, files or a registry.
- Make Project view and Session view restore the addressed selection from the URL. Support section navigation, browser history and Copy link for the current destination.
- Keep copied URLs literal. No tracking, historical hints or repair of external links. Defer storing and updating task/result references, agent tools, aodev-opsx wrappers and browsing current project specifications.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `openspec` — project-scoped reference resolution and navigation in both existing OpenSpec views.

## Impact

Additive v1 OpenAPI operation, schemas, capability and HTTP-only conformance cases, Python OpenSpec reader and API adapter, generated WebUI types, application routes, both OpenSpec views, tests and documentation. No database migration, OpenSpec file mutation, upstream Skill change or new dependency.
