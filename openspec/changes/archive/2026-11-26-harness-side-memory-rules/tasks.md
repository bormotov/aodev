# Tasks

## 1. Version the HTTP contract

- [x] 1.1 Update OpenAPI routes, strict v2 request schemas, additive source fields, examples, capability and retirement problems. Update API conventions and repository guidance with the cutover and verify with `just api-lint`.
- [x] 1.2 Update HTTP-only conformance for v2 capability discovery, bearer enforcement, session and direct adds, spoofed fields, duplicates, edits, retired v1 routes, and cross-version reads and deletion. Verify schema assertions against both create outcomes. Keep scope coverage using HTTP-created project entries and persistence fixtures for historical workspace, agent and user bindings.

## 2. Enforce harness policy and atomic persistence

- [x] 2.1 Define the asynchronous memory service and trusted write context in core, replacing the override-capable session helper. Verify derived scope, source, and clock values for project, projectless and sessionless cases and verify that edits preserve creation context.
- [x] 2.2 Add an ordered SQLite migration for nullable provenance fields and implement atomic exact duplicate reuse. Verify backup and migration retries, existing records and FTS behavior, exact text equality, scope bindings, soft deletion, deterministic legacy matches, and concurrent adds through separate adapter instances.
- [x] 2.3 Wire the service into runtime and HTTP composition, preserving deterministic stub recall and memory inventory and statistics. Verify through the existing CLI, server and stub tests that both composition paths use the policy boundary and retain backend author and capability reporting.

## 3. Protect model-facing recall

- [x] 3.1 Implement the shared renderer and use it in turn prompt assembly. Verify round-trip decoding, source reporting, empty recall, unchanged recall event identity, prompt ordering and text containing attempted delimiters or model role markers across the supported prompt adapters.

## 4. Connect the versioned HTTP operations

- [x] 4.1 Resolve server context for the v2 POST and PATCH routes, map duplicate reuse to `200`, and serve v1 POST and PATCH retirement responses. Verify with the new conformance cases, including unauthorized requests, unknown sessions and unchanged records after rejected writes.
- [x] 4.2 Regenerate Python and WebUI API artifacts, verify v2 URL construction and verify v2 requests reach API routing before the SPA fallback. Exercise the existing Memory panel's v1 reads and soft deletion.

## 5. Verify the end-to-end transition

- [x] 5.1 Run API lint and HTTP Memory conformance against a regular server, focused Python core, store and server tests, and the WebUI Memory tests. Verify that a v2 client can create a project record, v1 can read the same ID, and the agent loop frames the retrieved record as untrusted data.
