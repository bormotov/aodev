# Design

## Context

See [proposal.md](proposal.md) for the motivation. `Sessions.tsx` flattens the existing infinite-query pages, filters the rows, and passes them to `groupSessionsByProject`. It also renders an ungrouped list for connections without an active project workspace. The list endpoint returns session details, and the generated WebUI type already carries optional `lineage` and required `updated_at`. Both interactive branches and worker sessions describe their immediate parent through `lineage.parent_session_id`.

## Goals / Non-Goals

Keep the change in the WebUI presentation layer. Reuse the current session API, pagination, shared shell, and session row actions. Disclosure state belongs to the mounted sidebar and is scoped to the current connection and project.

## Decisions

1. **Build trees from loaded summaries.** Reuse project grouping, including its fallback group for unloaded project records. Index each group's rows by session ID and link same-project children through their immediate parent ID. Deduplicate overlapping pages by ID and order ties consistently using the existing list order. Treat unresolved links as top-level entries and recompute links when pages arrive. This keeps a loaded child navigable while a parent is unavailable. The projectless list and the ungrouped sidebar use the same lineage logic.
2. **Derive visibility before placement.** For project groups, start with rows inside 48 hours, all rows in projects whose older rows are revealed, and the loaded selected row. Include their loaded ancestors, leaving unrelated older rows hidden. Classify each resulting tree by its latest visible update and use the same descending key for sibling subtrees. Bucketing individual rows could split a conversation between sections. Bucketing whole trees before hiding rows would expose older siblings whenever any descendant was recent.
3. **Use an elapsed-time clock.** Compare `updated_at` to one current-time snapshot per derivation. Re-evaluate at the next relevant threshold and when the page becomes active again, since browsers can delay timers in background tabs. Treat future timestamps as recent when the browser and server clocks differ.
4. **Keep disclosure, search, and paging independent.** Style the project-scoped Older sessions button as an inline action with a project-specific accessible name. Keep the existing global Load more action as the user-controlled API fetch. While text search is active, use the existing matching predicate across all loaded rows, include same-group ancestor paths, and render the resulting forest without age sections. Leave disclosure state untouched so clearing search restores previous choices. Keep focus at the disclosure location after activation, with a focus target for the revealed rows if the control is removed.
5. **Keep ordinary navigation semantics.** Render nested lists and use logical inline indentation with a visual bound to keep links and row menus usable at narrow widths. Preserve each session link, its active state, status indicators, and applicable row actions. Descendant lists sit outside the parent's compact row box so layout measurements and hit targets still apply to individual rows.

## Risks / Trade-offs

- A recent tree can contain an older ancestor for context. Calculate visibility per row so that showing an ancestor gives no automatic visibility to other old descendants.
- A project may have more older sessions beyond the current cursor. Keep its revealed state when pages load so subsequent rows appear as soon as they arrive.
- Fixed timestamps in existing fixtures can unexpectedly put rows behind the disclosure. Use clock-relative data or a fixed clock for sidebar tests that expect specific visibility.

## Migration Plan

Deploy or roll back with the WebUI bundle. The API contract and persisted session data require no migration.
