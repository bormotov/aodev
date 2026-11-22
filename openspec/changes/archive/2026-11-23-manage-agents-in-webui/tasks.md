# Tasks

## 1. Routing and Agent Data

- [x] 1.1 Add `#/agents` to the route table and render Agents inside the authenticated shell. Gate the sidebar entry and Agent and New chat functionality on `agents`. Extend route and shell tests for direct links, drawer navigation and focus, and the unavailable state with existing sessions still accessible.
- [x] 1.2 Add typed, connection-scoped agent queries and mutations with the existing API client. Verify cursor continuation, archive and update paths, merge-patch content type, problem responses, and shared invalidation between the management list and picker.

## 2. Agent Management

- [x] 2.1 Build the Agents list with compact rows, archive status, Load more, and loading, retry, and empty states. Add component coverage for multiple pages, active and archived rows, and a retryable list failure.
- [x] 2.2 Build the shared create and edit form with backend-bound model choices, prompt, step limit and name validation. Verify creation defaults, changed-field updates, backend changes and null model resets, preservation of unchanged legacy bindings, and retained input on API validation and name conflicts.
- [x] 2.3 Add confirmed archival with shared dialog focus behavior and mutation feedback. Verify cancel, failed archive, successful status change, and the absence of edit and archive actions on archived rows.

## 3. New Chat and Conversation Identity

- [x] 3.1 Replace New chat's backend, prompt and steps form with a paginated-data agent picker and last-used preference scoped to the API base URL. Verify archived agents are excluded, later pages are considered, missing preferences require selection, empty and load failure states differ, and stale-selection problems clear the rejected choice and refresh the list.
- [x] 3.2 Submit session creation with the generated reference payload, refresh the sessions list, and open the returned conversation. Update New chat and landing tests to assert the exact `{ agent_id }` body, remember only after success, and preserve startup redirects and retry.
- [x] 3.3 Show the matching configured agent in the conversation header and its identity and captured model setting in Details. Extend chat tests for matched labels, ID fallback, missing legacy metadata, and settings taken from the session response. Update the information placement guidance in `docs/ui-guidelines.md` and the WebUI navigation notes in `AGENTS.md`.

## 4. Browser Integration

- [x] 4.1 Update Playwright seeds to use explicit agents where an active choice is needed, and exercise create, edit, start chat, archive, and reopening or continuing the existing chat against the authenticated server. Verify changes apply to subsequent sessions and the original session retains its captured settings.
- [x] 4.2 Run `just web-gen-check`, `just web-lint`, `just web-test`, `just web-build`, and `just web-e2e`. Run `just web-shots` to review the affected conversation and shell layouts, and inspect Agents and New chat at narrow and desktop widths in light and dark themes.
