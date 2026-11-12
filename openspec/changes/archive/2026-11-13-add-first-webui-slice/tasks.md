# Tasks

## 1. Prerequisite and toolchain

- [x] 1.1 Confirm the current contract and server use string message content and record the later typed-message retrofit; verify the existing schema, examples and server mapper agree.
- [x] 1.2 Initialize `web/` with pinned Node and pnpm, React, TypeScript, Vite, Biome, Vitest, Testing Library and Playwright; commit the lockfile and verify frozen installation and a production build.
- [x] 1.3 Generate and commit types from `api/openapi.yaml`, add generation and drift checks, and verify changing the contract without regeneration makes the check fail.
- [x] 1.4 Add the requested `just web-*` recipes, Vite `/v1` proxy and ignore rules; document setup, static hosting and commands in `web/README.md` and `AGENTS.md`, and verify the recipes run.

## 2. Connection and sessions

- [x] 2.1 Build the typed API client and problem/network error handling; test contract-derived fixtures, 401, unsupported version, retry and safe base URL handling.
- [x] 2.2 Implement connection screen, server info and token persistence choices; component-test public `getInfo`, protected 401, storage transitions and missing capabilities.
- [x] 2.3 Implement hash navigation and responsive session list with pagination, creation, rename and confirmed deletion; component-test pagination, busy conflicts, empty/loading states and keyboard focus.

## 3. Conversation and streaming

- [x] 3.1 Implement paginated transcript rendering against the current string message schema, safe Markdown and tool blocks; test hostile HTML/URLs/images and code copying.
- [x] 3.2 Implement the incremental authenticated SSE parser and reconnection controller; unit-test split UTF-8 and frames, CRLF/LF, multiline data, comments, IDs, backoff/jitter with fake timers, cancellation and expiry.
- [x] 3.3 Implement the pure turn reducer for step-scoped deltas, authoritative messages, tools, failures, cancellations and replay; test multi-step sequences, duplicate IDs and terminal outcomes.
- [x] 3.4 Implement composer, override, create/cancel, message-id reconciliation, active-turn recovery and 409/410 races; component-test reload, disconnect, terminal refresh and uncertain submission without duplicate sends.
- [x] 3.5 Complete responsive styling, centralized English strings and accessible announcements, labels and dialog/drawer focus; verify keyboard operation, narrow layout and system themes with component tests.

## 4. Python static hosting

- [x] 4.0 Persist terminal outcomes and failure details before emitting exactly one terminal event carrying the durable turn; verify success, failure, cancellation, replay and `getTurn` with server tests and black-box conformance tests.
- [x] 4.1 Add `web_dir` configuration and CLI/environment precedence with invalid-directory handling; test defaults, precedence and disabled behavior and update server configuration documentation.
- [x] 4.2 Serve confined public static files with CSP while preserving `/v1` routing and authentication; test assets, traversal and symlink escapes, CSP, protected API and missing paths.
- [x] 4.3 Forward the opaque session-list cursor to storage; verify distinct pages using a server test and black-box conformance test.

## 5. End-to-end verification

- [x] 5.1 Add Playwright coverage against a real isolated conformance server and built UI: session creation, streaming, `/tool`, `/fail`, `/slow` reload and Stop, rename/delete and token 401; verify all scenarios pass.
- [x] 5.2 Run web build, generation check, lint, unit/component and e2e suites, Python lint/tests, API lint and Python conformance; report any existing failures separately and verify contract and dependency boundaries remain intact.
