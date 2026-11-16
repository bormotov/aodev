# Design

## Context

`App.tsx` currently owns hash parsing, authentication and a two-pane shell. `Sessions` combines navigation and creation; `Chat` owns transcript and composer. Connection verifies credentials with a protected sessions request. The contract sorts sessions by update time and exposes info, backend listing, details and checks; `Info` has no separate implementation version. See the proposal and delta specs for scope and behavior.

## Goals / Non-Goals

**Goals:** Establish one page composition and route registry, preserve existing chat/session behavior, and make runtime information traceable to its source.

**Non-Goals:** Change the HTTP contract or add server-side search, command handling or management operations.

## Decisions

- Define a `Page` composition with title, breadcrumbs, actions, content and optional footer; the shell owns landmarks, scrolling and responsive sidebar. Move the composer into the footer without remounting or losing turn state, and retain transcript auto-scroll. Shared CSS tokens and Button, IconButton, Card, StatusDot, Badge, KeyValueList and EmptyState provide consistent primitives without a component library. Per-page layouts were rejected because they duplicate navigation and focus handling.
- Use a single declarative hash route table and a typed resolver, preserving login-fragment consumption before routing. Root resolution uses `listSessions(limit=1)` and history replacement; deep links are not redirected. Credential verification must still use a protected request, but distinguish 401 from other failures so a later landing lookup failure can reach the shell and retry. Guard async resolution against navigation or connection changes. This avoids routing races and a Back loop.
- Move session creation to `#/new`; persist the last successfully used creation backend locally and fall back to an available default if it disappears. Keep paging, rename and delete; group and filter only loaded items using local calendar dates, with explicit limited-search messaging. A server filter is outside the existing contract. Define Previous 7 days as the seven dates before Yesterday, so groups do not overlap.
- Keep connection state centrally observed at the API request boundary, including network failures and unsuccessful HTTP responses, ordered by completion time; start as unknown. It reports request outcome, not component readiness. Preserve global 401 handling, and avoid exposing credentials. Backend checks report their own result separately. React Query remains the data mechanism; manual refresh fetches both info and backends and timestamps successful snapshot completion, with visible errors and retry for partial failures. A failed refresh must not label stale data as newly captured.
- Inject UI version from package metadata and optional build timestamp/commit through Vite build configuration; omit unavailable fields. Display only contract-provided server fields; `Info.version` is the API version, not a separate implementation version. Static placeholder values would imply nonexistent guarantees.
- Use the existing Playwright conformance setup and add an axe integration as a development dependency to fail on serious or critical shell/System violations. This provides automated coverage without shipping a UI component library.

## Risks / Trade-offs

- [Layout and focus changes can regress chat, dialogs or stream recovery] → Preserve existing tests and add route, scrolling, keyboard and end-to-end coverage.
- [Loaded-only filtering misses older sessions] → State the limitation and retain Load more.
- [Snapshot data and request status can become stale or be affected by concurrent requests] → Show capture time, manual refresh and modest connection wording; use completion order consistently.
- [Future commands could intercept conformance trigger text] → No command parsing is added; any future design must preserve literal slash-prefixed messages and reserve registered names explicitly.

## Migration Plan

Ship as a WebUI-only update using the existing API. Retain stored connection credentials and handle previously used `#/sessions` links as a compatible route to session navigation. Roll back by restoring the previous UI build; no server or database migration is needed. Sidebar and last-backend preferences are local and optional.
