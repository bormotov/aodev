# Design

## Context

Agents and Integrations pass their own lists and width keys to `BackendsLayout`. Skills already reads three independent catalogs. Projects uses workspace-scoped queries and invalidates related caches after mutations. Both pages currently hold editor selection locally.

## Goals / Non-Goals

Share layout and navigation conventions while keeping each feature responsible for its data and forms. Leave session sidebar grouping, Skill discovery, installation semantics and API types unchanged.

## Decisions

1. Reuse `BackendsLayout` inside `Page` with separate width keys and accessible separator labels. A new split component would duplicate responsive and keyboard behaviour. Keep list state mounted across selections, key forms by identity and focus the detail heading on navigation. Wrap long source rows and directories.
2. Extend the typed route table and shell highlighting. Keep `#/skills` and `#/projects`. Use `#/skills/<catalog>/<id>` with the catalog entry ID for managed, project and disk Skills, and `#/projects/<id>` in the active workspace. Encode each ID as one component. Local selection alone loses history, and names collide. Resolve links only against enabled data sources. Clear selection on workspace changes. Keep `skill_ref` for attachment relationships, separate from UI addressing.
3. Keep catalog sections in current order with their existing descriptions, origin labels, disk source rows and read-only indicators. Grouping by origin instead would mix independent cursors and failure states. Use one case-insensitive name filter over loaded rows per page. Keep pagination reachable during filtering and retain detail independently of matches.
4. Resolve the selected row against unfiltered data. Fetch subsequent pages of the targeted list only until found, exhausted or failed. Stop on navigation and retry the failed cursor explicitly. This avoids eagerly loading every catalog. Keep ordinary browsing manually paginated.
5. Render existing forms and relationship groups in the detail pane. Use local creation mode with cancel returning to the prior selection or prompt. After save, reveal the returned record, clearing a conflicting filter. After successful deletion replace the detail address with the base address and focus Create. Keep installation review in its dialog and refresh the affected catalog. Retain project cache cleanup and mutation error handling.
6. Standardize catalog Skill IDs as UUIDs. Managed Skills keep their persisted UUIDs. Discovered Skills receive deterministic UUIDs derived from a namespaced identity containing catalog origin, workspace/project scope, canonical source root and relative source path. The same source and scope therefore keep the same ID across refreshes, while different scopes produce distinct IDs. This refines ID values without changing the API response shape; `skill_ref` remains the canonical attachment reference.

## Risks / Trade-offs

- A missing deep link can require many requests → show progress, stop on failure and ignore stale results after a selection or workspace change.
- Replacing a form during refresh can discard input → key by stable selection and keep drafts through filtering, pagination and failed requests.
- Compact rows can obscure namesakes → keep scope visible and exercise long labels in both themes.

## Migration Plan

Ship with the WebUI bundle. Existing base links continue to work. Rollback restores the prior screens and leaves unused width preferences on the device. New detail links require the updated client.
