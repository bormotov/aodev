# Tasks

## 1. Shared API contract and conformance

- [x] 1.1 Define the seven operations, capability discovery, strict request schemas, response schemas, shared problems, and examples in `api/openapi.yaml` and `api/schemas/`. Document context defaults, ranking, pagination, soft deletion, and statistics in the contract. Regenerate Python DTOs and web API types, then run `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated HTTP conformance tests and operation coverage for entry lifecycle, contextual get/list/search, both modes, cursor traversal, filter-before-limit behavior, both deletion visibility settings, validation and not-found problems, bearer protection, and statistics. Validate response bodies against the shared schemas and use unique fixture IDs and text to avoid depending on existing records.

## 2. Python storage and HTTP integration

- [x] 2.1 Add asynchronous store statistics over a consistent SQLite read snapshot and report available storage diagnostics. Test an empty store, live and deleted counts, project buckets after a scope change, timestamp behavior across an idempotent delete and a reopen, and unavailable storage diagnostics.
- [x] 2.2 Register and advertise the protected routes when the composed memory store supports the complete capability. Map generated DTOs to existing operations, including strict input validation and shared problem responses. Test that unsupported stores omit the capability, that writes are available to recall through the same store, and that normal-level logs omit entry and query content.
- [x] 2.3 Document capability discovery, scoped queries, storage diagnostics, and how to run Memory conformance against an isolated regular server in the repository guidance. Verify the documented invocation exercises the Memory tests with the capability present.

## 3. Integration verification

- [x] 3.1 Run the Memory HTTP conformance tests against an isolated regular Python server with bearer authentication. Confirm that the Memory cases execute and pass, including unauthenticated requests and schemas, and that entries and statistics remain readable after restart.
- [x] 3.2 Run `just conformance-py`, affected Python tests and lint, `just api-lint`, and `just web-gen-check`. Confirm that the existing deterministic conformance profile and inventory remain compatible.
