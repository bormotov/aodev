# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Define the optional MCP capability, operator authorization, connection schemas, CRUD, test, refresh, catalog and OAuth operations in OpenAPI. Document status and errors and pass `just api-lint`.
- [x] 1.2 Specify ordered MCP IDs, role inheritance, legacy omission and default-off behavior in agent and role contracts. Regenerate Python models and WebUI clients and pass `just web-gen-check`.
- [x] 1.3 Add capability-gated HTTP-only conformance scenarios for authorization, redaction, atomic invalid edits, reference conflicts, restart persistence, defaults and legacy native access. Verify skips on a native-only server.
- [x] 1.4 Document a deterministic conformance profile with operator-provisioned MCP and OAuth fixtures. Cover discovery, invocation, failure isolation, disconnect and session reuse through observable HTTP behavior. Verify the profile collects without desktop apps or live credentials.

## 2. Providers and storage

- [x] 2.1 Extract the provider protocol and wrap native factories. Verify existing native tool names, authors, Skills and built-in permission tests remain unchanged.
- [x] 2.2 Add versioned storage for MCP records, secret bindings, snapshots and Skill links. Test upgrade from native-only data, reopen, rollback on invalid edits and concurrent deletion versus selection. Document backup and rollback.
- [x] 2.3 Implement operator CRUD and protected credential handling. Test access denial, command and origin changes, secret omission and clearing, archived references and absence of secrets in diagnostics and exports.
- [x] 2.4 Resolve both catalogs in agent and role settings. Test default-off for newly discovered MCP entries, explicit role grants, pin/reset, bulk selection and legacy omission. Update role documentation and verify the examples.

## 3. MCP client and authorization

- [x] 3.1 Add the official Python MCP SDK to the server package and lockfile for transport negotiation and session handling. Verify `just sync` and server imports without core importing the SDK.
- [x] 3.2 Implement stdio launch, initialization and bounded teardown. Test arguments with spaces, explicit environment isolation, rejected launch attempts from agent-controlled settings and process crashes.
- [x] 3.3 Implement Streamable HTTP with anonymous, Bearer and API key modes. Test destination validation, header restrictions, redirect handling and secret redaction against controlled servers.
- [x] 3.4 Implement OAuth discovery, dynamic registration, PKCE and callbacks. Test successful consent, denied consent, invalid issuer, stale state, callback replay and cross-connection substitution.
- [x] 3.5 Implement encrypted token persistence, refresh and disconnect. Test concurrent refresh, expired grants, restart and invalidation of previously authorized clients. Document each authorization mode with placeholder credentials.
- [x] 3.6 Implement independent probes and atomic catalog refresh. Verify pagination, repeated cursors, large catalogs, stale revisions, failed refresh and cleanup without disturbing active sessions.

## 4. Agent runtime

- [x] 4.1 Implement lazy session ownership and cached discovery. Test concurrent first use, separate sessions, multiple turns, unavailable providers, unselected connections and backends without tool support.
- [x] 4.2 Implement idle expiry, cancellation, session end, shutdown and configuration retirement. Use a controlled clock and child-process assertions to verify active calls survive idle expiry, cleanup leaves no orphans and reconnect signals lost state.
- [x] 4.3 Map every advertised tool into the registry with stable aliases, original argument schemas and authorship. Test collisions, renamed connections, schema changes, snapshot consistency and managed Skill precedence.
- [x] 4.4 Route calls and normalize text, structured results, media placeholders and sanitized failures. Test mixed output, size limits, history replay and a lost reply after a mutation with exactly one submission.
- [x] 4.5 Document full-catalog trust, application permissions, shared GUI state and idle saving. Include TODOs for media display and model input, remote workstation bridge, resources and prompts and optional dynamic discovery. Verify the guide distinguishes hosted MCP from desktop bridging.

## 5. WebUI

- [x] 5.1 Reuse Skills grouped navigation for Native and MCP. Test filtering, keyboard navigation, direct links, responsive layout, partial failures and native-only fallback. Compare browser screenshots with Skills.
- [x] 5.2 Build transport-specific create, edit, test and removal flows with managed Skill editing and idle settings. Test validation, unsaved drafts, write-only fields and conflict recovery.
- [x] 5.3 Add authorization, callback status and disconnect controls. Verify browser consent, denial, retry and expired grants with a mock provider.
- [x] 5.4 Show searchable tools, descriptions, schemas and refresh diagnostics. Verify the final page is visible, no per-tool switches appear and stale responses cannot overwrite another selection.
- [x] 5.5 Update agent and role editors. Test default-off, explicit grants, bulk operations, reset and preserved choices after refresh. Update the illustrated setup guide and run relevant browser tests.

## 6. Interoperability and release checks

- [x] 6.1 Prepare reproducible local connection examples and the multi-turn octahedron test in design.md. Verify geometric checks reject a wireframe, missing face and unequal edge and accept a rotated reference solid.
- [x] 6.2 Run Blender against a disposable scene. Save, reopen and verify the mesh, rotation and connection reuse. Record versions and measured results.
- [x] 6.3 Run CADCraft through MCP and verify eight preserved triangular faces after reopening. Document any unsupported operation and leave this check open if only outlines survive.
- [x] 6.4 Run SolidCraft through MCP. Verify a single closed body, topology, rotation and volume after reopening and record the measured results.
- [x] 6.5 Authorize hosted Linear with read-only access alongside native Linear. Compare project and issue IDs, then disconnect MCP and verify native access still works. Record a redacted outcome.
- [x] 6.6 Run `just api-lint`, `just py-lint`, `just py-test`, `just conformance-py` and the MCP profile. Verify native-only and MCP-enabled runs pass.
- [x] 6.7 Run `just web-lint`, `just web-test`, `just web-gen-check`, relevant E2E and visual checks, then `just docs-memory` and `just docs-memory-check`. Verify no local data or credentials enter the diff.
- [x] 6.8 Enable MCP by default and expose `server.mcp_enabled` in the System configuration and server section for WebUI editing, with restart semantics and tests.
- [x] 6.9 Derive MCP tool aliases from one short connection-ID digest plus the original remote tool name, with a bounded fallback only for incompatible or overlong names, and verify same-connection prefixes and collision handling.
