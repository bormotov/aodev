# Design

## Context

The contract is rooted at `/v1`, with public info/backend reads and authenticated session and turn operations. Turns are detached, event IDs are per-turn sequence positions, and durable messages and outcomes outlive retained events. `session_busy` does not define a structured active-turn field in the current Problem schema; `getSession` provides it. The Python server currently protects non-public paths globally, so static hosting needs an explicit public path boundary. See the proposal and delta specs for scope.

Current message content is a string even though delta events already identify reasoning. Implement the client against the current contract; `refine-message-model` subsequently changes message shapes and updates the UI. A missing API capability requires a separate contract-first change, not invented client fields.

## Goals / Non-Goals

**Goals:** A static-hostable, implementation-independent client with predictable replay, secure presentation of model output, and optional same-origin hosting.

**Non-Goals:** New API behavior, cluster placement UI, durable client-side transcript storage, or bundling assets into the Python distribution.

## Decisions

- Use TypeScript, React, Vite, pinned Node and pnpm, with Biome, Vitest/Testing Library and Playwright. These familiar defaults support a small typed client and repeatable tests; Svelte/Solid and ESLint/Prettier are alternatives but introduce a second decision without a specific advantage here. Pin exact versions and commit the pnpm lockfile. TanStack Query owns server state and invalidation; a pure reducer owns transient turn state. Plain CSS variables and system color preference avoid a UI framework.
- Generate `web/src/api/schema.d.ts` from `api/openapi.yaml` using openapi-typescript and commit it; lint regenerates to a temporary location and compares. Use openapi-fetch for typed JSON operations and fetch for SSE. Keep transport and problems in `src/api`, features under connection/sessions/chat, shared components in `components`, and strings in one module. URL hash routing allows static hosting without history rewrites.
- Store the base URL separately from credentials. Store a token in sessionStorage by default or localStorage only on explicit opt-in; remove stale copies when changing preference, endpoint or signing out. `getInfo` is public and does not prove credentials: a protected session request determines whether a 401 must return to the connection screen. Never place tokens in URLs or logs. Handle unsupported versions and missing mandatory capabilities before offering unsupported actions.
- A successful `createTurn` supplies the durable user message id; display the submitted text immediately and deduplicate against refreshed pages by id. For `session_busy`, fetch the session and attach to its active turn; if it ends in the race, refresh session and transcript instead of retrying the original submission silently. A failed create request of uncertain delivery must not be automatically resubmitted.
- A fetch SSE reader incrementally decodes UTF-8, preserves incomplete lines/frames, handles CRLF and LF, comments, repeated data lines, event and id fields, and dispatches only complete frames. Keep the last successfully applied id per turn; backoff with jitter after disconnect, never after terminal events or explicit detach. Cancel readers/timers on navigation or connection change without cancelling the server turn. Unknown events and parts are ignored. Reopening an active session starts replay from the beginning; reconnecting an existing draft resumes after its last applied id. Reducer state distinguishes steps and tool-call ids so `model.responded` replaces the correct draft without losing prior steps. On terminal or expired events, use `getTurn` and reload all message pages; polling continues while running. Outcome markers are client state for observed turns: the contract has no list-turns operation, so markers cannot be rediscovered after a later reload once `active_turn_id` is gone.
- Render Markdown with raw HTML disabled, safe URL schemes and images suppressed; links get `target=_blank` and `rel=noopener noreferrer`. Copy code as text. No per-delta live region updates; announce completed messages. Dialogs trap and restore focus; a drawer supplies narrow-screen navigation.
- Add optional `web_dir` setting, CLI and `AODEV_SERVER_WEB_DIR` with normal option/environment/file precedence. Route `/v1` first and serve only existing files resolved within the configured directory, refusing traversal and symlink escapes. Mark only actual static routes public, not a blanket auth exemption for `/v1`. Fail startup clearly for an invalid configured directory. Use a CSP with `default-src 'none'`, same-origin scripts and styles, no images, `base-uri 'none'`, `object-src 'none'`, `frame-ancestors 'none'`, and `connect-src 'self' http: https:` to allow the explicitly configurable remote API; this permits network connections to arbitrary HTTP(S) origins, a necessary trade-off for an editable endpoint. Static-only hosts must configure equivalent policy themselves. CORS remains a deployment choice for cross-origin use.
- Component tests derive representative payloads from contract examples and validate fixtures against schemas rather than duplicating independent mock shapes. Unit tests cover parser boundaries, retry timers, reducer replay and problems. Playwright starts an isolated real conformance server, configured with a temporary token for auth cases, and tests the built UI including slow-turn reload and stop. The existing `/slow` runs until cancelled, so reload recovery and cancellation are tested in one controllable lifecycle.
- Persist the terminal outcome before appending exactly one terminal event, and include the durable `Turn` with failure detail. The existing runner publishes terminal core events too early and drops detail; this repair restores the existing API contract and permits correct replay and expired-event recovery. Extend implementation-agnostic conformance tests for successful, failed and cancelled outcomes.

## Risks / Trade-offs

- [Future message model change] → The later `refine-message-model` change regenerates types and updates transcript rendering together with the API.
- [Browser token exposure] → Session storage by default, explicit persistence, CSP and safe Markdown reduce exposure but cannot protect from an already compromised origin.
- [Reconnect races and duplicates] → Apply ordered ids once, isolate per-turn state, cover disconnect, terminal and expiry races with deterministic tests.
- [Unbounded transcript] → Fetch all pages without virtualization for this slice; accept performance degradation for long histories.
- [CSP permits HTTP(S) connections] → Needed for arbitrary user-selected APIs; restrict script, image and embedding sources and document the trade-off.

## Migration Plan

Build and deploy static assets independently or point the Python server at a build. No database or API migration is required. Roll back by removing the web directory option or deploying the previous static assets; API clients are unaffected.
