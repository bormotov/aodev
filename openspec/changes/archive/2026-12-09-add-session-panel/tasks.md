# Tasks

Each group is a separate implementation handoff. Accept group 1 with package tests, group 2 against the implemented store and HTTP server, and group 3 against the published contract.

## 1. Core and durable storage

- [x] 1.1 Define the session panel state type, a `SessionPanelStore` protocol and a `BoardSessionEvent` in the `SessionFeedEvent` union in core. Add domain tests for the closed default, the retained tab and the event's project and session fields.
- [x] 1.2 Add the schema migration: `sessions.panel_open` and `sessions.panel_tab` with a closed default, and `project_board_events` using the shared session event sequence. Extend the session feed union with the events of the session's project and map them to `BoardSessionEvent`. Extend storage tests to migrate a version 25 database, reopen it, and verify the original sessions, projects and boards plus the closed panel default.
- [x] 1.3 Implement panel state reads and writes and board event recording in both stores, writing one event in the same transaction as each successful card creation, take, finish, column rename and board enable or disable, and none for a rejected mutation. Verify `SessionNotFound` for an unknown session, survival across close and reopen, feed isolation between projects, ordering with command events and the event-per-mutation cases in store tests.
- [x] 1.4 Document the new schema version and its rollback in `AGENTS.md` alongside the existing schema notes. Accept with `uv run pytest py/packages/core/tests py/packages/store/tests`.

## 2. Contract, server and conformance

- [x] 2.1 Define `session-panel` in the capability enum, `panel` on `Session` and in the `updateSession` merge patch, and `board.updated` in the session event union in `api/openapi.yaml` and `api/schemas/`. Add capability-gated HTTP-only conformance cases for panel defaults, reads, rejected patches and board change events before implementing handlers. Regenerate contract-derived artifacts and verify with `just api-lint` and `just web-gen-check`.
- [x] 2.2 Connect `updateSession` and session reads to group 1: accept a strict `panel` object with an opaque `tab`, reject unknown fields and invalid shapes, and include `panel` in responses. Verify status codes, response schemas, defaults for existing sessions and unauthenticated access through HTTP.
- [x] 2.3 Frame `board.updated` in the session event stream with the receiving session and project, and advertise `session-panel` only when the store supports panel state and board events. Verify delivery to every session of the project, absence for other projects and projectless sessions, replay after `Last-Event-ID` and capability gating in server tests.
- [x] 2.4 Document the capability, the session field and the session event in `AGENTS.md` and the session events section of `api/CONVENTIONS.md`. Run server package tests and `just conformance-py`; verify the new cases execute against a panel-capable profile and skip on a profile without the capability.

## 3. Session panel WebUI

- [x] 3.1 Add the panel container with a tab registry, the remembered resizable width and the narrow-screen drawer beside the chat content. Component-test the separator bounds and keyboard adjustments, the remembered width, Escape and overlay dismissal with focus return, and dismissal that adds no history entry.
- [x] 3.2 Extend the session route with optional `/panel/<tab>` and `/cards/<item>` segments, remove the project board page and its routes, and build panel and card hrefs from the session route. Router-test encoded IDs, deep links into a tab and item, Back across item selection, the removed board routes and the session-not-found view.
- [x] 3.3 Move the board into the panel's board tab using the existing board content, forms, queries and mutations, and keep project activation on the Projects page. Component-test columns, card creation, take and finish, column rename, the card detail view, access loss and the unavailable state.
- [x] 3.4 Synchronize panel state with the session: apply a link's tab with one idempotent patch, patch on open, close and tab change, treat an unavailable stored tab as closed, and replace the header board link with a panel toggle that disappears when no tab is available. Component-test the toggle, the stored-tab fallback, the unavailable-tab case and a failed patch that leaves the panel usable.
- [x] 3.5 Subscribe the panel to the session event stream and invalidate board queries on `board.updated`, including after a reconnect. Component-test a board change from another session, a replayed event after reconnect and an expired replay that refetches.
- [x] 3.6 Update `docs/ui-guidelines.md` for the panel and the board's new home, extend the `web-shots` fixtures with panel screenshots at standard and narrow widths, and add a browser test that opens the panel, takes a card, reloads and finds the panel, tab and card restored. Accept with `just web-test`, `just web-build` and `just web-e2e`.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived result.
