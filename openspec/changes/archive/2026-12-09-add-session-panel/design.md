# Design

## Context

The session page is a transcript with a composer; the project board is a separate page at `#/projects/<ws>/<proj>/board[/cards/<card>]`, reached from a header chip, and its data refreshes only on mount, on window focus and after the viewer's own mutations. `GET /v1/sessions/{id}/events` is already a durable session-level feed: a union of `change_plan_events` (session and reviewer scoped) and `command_session_events` (session scoped) ordered by one shared sequence, replayed from `Last-Event-ID`, expiring with `410 events_expired`, and read by the SSE generator about once a second with heartbeats. `Session` responses are strict, `updateSession` is a merge patch where only `title` is mutable, and `project_patch` gained `board_enabled` later, so adding a request field is an established additive step. Board state lives in the session/project database at schema version 25, and every board mutation is a store method shared by HTTP handlers and the `project_board_*` agent tools. The WebUI keeps routes in one table, gates features on advertised capabilities, and already has the sidebar's resizable separator, narrow-screen drawer and a second session-feed subscriber (`useSessionPlanEvents`). See proposal.md for motivation and the specs for requirements.

## Goals / Non-Goals

**Goals:**

- One panel container on the session page whose tabs are independent of the container.
- Panel state that a reload, a link and another browser agree on.
- Board notifications produced by the board layer, so every writer is covered without observing tool calls.
- Additive contract and capability, with the existing board operations and tools unchanged.

**Non-Goals:**

- Tabs other than the board, and a generic extension message envelope.
- Notifications about panel open or tab changes to other clients.
- Project-scoped board permalinks or any standalone board page.
- Server-side knowledge of tab identifiers, and new locking beyond what the store already provides.
- Sharing the panel width across devices.

## Decisions

1. **Store panel state on the session.** Add `panel` with boolean `open` and nullable `tab` to `Session`, accept it in the `updateSession` merge patch, and persist it as `sessions.panel_open` and `sessions.panel_tab`. New and upgraded sessions read as closed with no tab; closing keeps the tab; the server treats `tab` as an opaque identifier and does not validate it against a tab list. Keeping the state in the address alone would make a reload in another browser disagree with the session, and `localStorage` would make it a per-device preference; a single JSON column was considered and left for later, since two columns give explicit defaults and a simple migration.
2. **Keep the address as the entry point and the item selection.** Extend the session route with optional `/panel/<tab>` and `/cards/<item>` segments, remove the `project-board` and `project-card` routes, and build panel hrefs from the session route. A link naming a tab applies it with one idempotent patch when the stored state differs; the selected item stays in the address so Back walks selections. `CopyCardLink` needs no change because it substitutes the hash. Opening and selecting push a history entry; closing through Escape or the overlay replaces it.
3. **Record board events in the store, in the mutation's transaction.** Add `project_board_events (sequence, project_id, recorded_at)` using the shared session event sequence, and write one row for each successful card creation, take, finish, column rename and board enable or disable; a rejected mutation writes none. This follows the existing command-event precedent and covers HTTP handlers, agent tools and future writers without a wrapper that could be bypassed.
4. **Deliver them through the existing session feed as a project-scoped source.** Add a branch to the feed union that selects the events of the session's project, map rows to a new `BoardSessionEvent` in the `SessionFeedEvent` union, and frame them as `board.updated` carrying the receiving `session_id` and `project_id` and no card data. One row per mutation reaches every session of the project, including sessions created later, and keeps replay, ordering and retention semantics. Per-session rows would multiply writes and need backfill; an ephemeral in-memory hint would add a second delivery mechanism and lose updates on reconnect; a generic "project data changed" event would move ownership away from the board layer, which the next panel data source can repeat for itself.
5. **Advertise `session-panel`.** Advertise it when the store implements panel state and board events. The panel and its control require it; the board tab additionally requires `projects`, `project-kanban-board` and a session project whose board is enabled. Conformance gates panel checks on it and board event checks on it together with `project-kanban-board`. A stored tab that is unavailable is treated as closed without rewriting the stored state.
6. **Build the panel from a tab registry.** `SessionPanel` sits beside the chat page's content region; each tab declares its requirements and a component. The board tab reuses the existing board content, forms, queries and mutations without the page wrapper, and the panel opens its own session-feed stream with the existing helper to invalidate board queries on `board.updated`. The width is remembered on the device with the sidebar's separator semantics; narrow widths reuse the sidebar's drawer behaviour. The header chip becomes the panel toggle and disappears when no tab is available.
7. **Keep core protocols small.** Add a panel state type, a `SessionPanelStore` protocol and the feed event type in core; leave the board store protocol unchanged and implement both stores. No new dependency.

## Risks / Trade-offs

- A new WebUI connected to a server without `session-panel` has no board, because the board page is gone. Accepted: the UI and server ship together, and the capability gate hides the control instead of failing.
- A busy board adds one feed row per mutation. Mitigated by the project-scoped source, unchanged retention and expiry rules, and a client that simply refetches the board when it sees the event.
- Two clients of one session can disagree about the open panel until one reloads. Accepted; no panel-state events in this change.
- Session-scoped card links stop working when the session is deleted. Accepted with the chosen link shape; a project-scoped permalink can return later.
- The panel narrows the transcript. The transcript keeps spanning its content area and running prose keeps its reading measure.
- The panel adds a second session-feed subscription per session page. It matches the existing change-plan subscriber; consolidating them is a later cleanup.
- Store-level emission couples storage to the feed. It follows the existing command-event precedent; a server-side wrapper would miss the agent tools.

## Migration Plan

Use the next session database migration: add the two session columns with a closed default and the `project_board_events` table, with the established verified prior-version backup. Verify reopen, panel defaults and board mutations with their events against the migrated database. For downgrade, stop the service and restore the pre-migration database with its matching binary, accounting for later session and board writes. Extend the contract additively — `panel` on `Session` and in the patch, `board.updated` in the session event union, `session-panel` in the capability enum — then regenerate DTOs and WebUI types and pass `just api-lint` and `just web-gen-check`. Deploy core and storage first, expose the capability with the complete HTTP and runtime slice, then release the WebUI. Update `docs/ui-guidelines.md` and the `AGENTS.md` schema and capability notes.

## Open Questions

- Whether later tabs keep their own selection in the address or in the session's panel state.
- Whether to merge the panel's session-feed subscription with the change-plan subscription into one hook.
