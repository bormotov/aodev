# Tasks

## 1. Contract and conformance coverage

- [x] 1.1 Update `api/schemas/event.json`, `api/schemas/turn.json`, and `api/openapi.yaml` with the shared author identity, event-specific presence rules, and failure source semantics. Update response and SSE examples with text and reasoning deltas, the caller and tool executor, and attributed failures. Regenerate Python DTOs with `uv run aodev-devtools api gen-models` and WebUI types with `just web-gen`. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Extend the deterministic conformance tool registry with the reserved `fail` tool. Extend HTTP-only conformance coverage for author equality across `/tool echo`, reasoning attribution and `Last-Event-ID` replay for `/think`, and failure source equality across SSE and `getTurn` for `/fail` and `/tool fail`. Verify with `just conformance-py` after wiring the runtime.

## 2. Core and persistence

- [x] 2.1 Wire the agent identity into model request and delta events and derive response authors from stored assistant messages in client and native paths. Extend core tests for both paths, reasoning, and backend overrides.
- [x] 2.2 Resolve caller and executor attribution before invocation and use the actual author of stored results for return events. Add terminal source attribution for backend errors and resolved client-mode tool failures. Extend core tests for source-qualified registrations, subagent calls, lookup misses, and preserved native diagnostics and continuation.
- [x] 2.3 Add optional failure source to the turn model, store protocol, in-memory store, and SQLite store. Update storage guidance in `AGENTS.md` for the ordered SQLite migration and rollback. Verify that upgrading preserves legacy rows, attributed failures survive close and reopen, and both stores preserve the existing guarded finalization behavior.

## 3. HTTP runtime

- [x] 3.1 Propagate source through runner finalization and serialize producer identities through SSE and turn DTOs. Extend runner, mapper, and API tests for identical terminal and durable source, source omission on unattributed failures and other statuses, and event author equality with persisted messages.

## 4. WebUI

- [x] 4.1 Use author and step to assemble and reconcile assistant drafts. Carry caller, executor, and result identities on tool drafts while preserving call-id linkage, presentation, and terminal refresh. Verify with reducer and chat tests for interleaved authors, replay, authoritative replacement, and older v1 events, then run `just web-test` and `just web-lint`.

## 5. Integration checks

- [x] 5.1 Run `just api-lint`, `just conformance-py`, `just py-lint`, `just py-test`, `just web-gen-check`, `just web-build`, and `just web-e2e` to verify the contract through the server and browser entry points.

## 6. Complete failure attribution

- [x] 6.1 Document the reason-to-source table and legacy omission in the API contract and examples. Regenerate affected DTOs and WebUI types, and verify the contract.
- [x] 6.2 Assign the agent, tool, or stable runtime identity at each failure site in the agent loop and turn runner. Persist it through guarded finalization and orphan reconciliation in both stores. Cover every reason, both lookup and invocation failures, both storage error origins, and legacy and nonfailed turns.
- [x] 6.3 Check source equality between terminal SSE and `getTurn` for a deterministically triggered step limit, and verify runner and store sources, replay, and restart durability with focused tests. Run API lint, HTTP conformance, Python lint and tests, and generated WebUI type checks.
