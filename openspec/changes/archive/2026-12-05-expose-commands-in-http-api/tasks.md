# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Define the catalog, invocation, history, and v2 submission operations in `api/openapi.yaml`. Add shared schemas and validated examples for command receipts, search and compaction results, message provenance, session events, and RFC 9457 problem codes. Update `api/CONVENTIONS.md` with request, escaping, replay, and recovery examples. Regenerate the installed system description and verify with `just api-lint`.
- [x] 1.2 Add capability-gated black-box cases under `api/conformance/` before runtime wiring. Cover structured and slash parity, literal escape and typed input, catalog metadata, receipt and event correlation, no model turn for system actions, validation, unknown names, busy compaction, SSE replay and history recovery. Verify collection and preserve the existing literal v1 slash coverage.

## 2. Durable admissions and outcomes

- [x] 2.1 Extend SQLite and the in-memory session store with durable invocation state, provenance, and shared event ordering. Preserve old change-plan SSE IDs and existing command history. Verify migration, replay positions, pagination, deletion, and unchanged message IDs in store tests. Document the session database backup and rollback procedure in `AGENTS.md`.
- [x] 2.2 Extend the existing command dispatcher and turn admission to prepare an effective command once and atomically admit a template turn with its message, provenance, and event. Derive catalog and help hints centrally. Verify live source precedence, single-pass expansion, and failure without partial writes in command and runner tests.
- [x] 2.3 Admit system actions durably, execute them in detached workers, and use the existing compaction reservation, memory receipt, and atomic publication path. Verify one terminal outcome, contention with running and suspended turns, restart recovery, and retry after interrupted compaction publication in store and runtime tests.

## 3. HTTP wiring and verification

- [x] 3.1 Wire discovery, both invocation entry points, history, and message provenance to the shared service. Enforce viewer and resource access, strict input, capability gating, and problem mappings. Verify with the HTTP conformance cases and server tests for project template isolation, real expansion and provenance, and restricted search results.
- [x] 3.2 Connect command events to `streamSessionEvents`, preserve reviewer-scoped change-plan delivery, and apply result access checks on live and replay reads. Verify interleaved event order, cursor expiry and recovery, and result suppression after access changes in server tests.
- [x] 3.3 Regenerate contract-derived WebUI types and clients. Verify generation with `just web-gen-check` and run `just api-lint`, `just py-test`, and `just conformance-py` across the completed feature.
