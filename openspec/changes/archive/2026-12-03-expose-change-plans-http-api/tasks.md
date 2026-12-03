# Tasks

## 1. Define the HTTP contract

- [x] 1.1 Add the six v1 operations and the `change-plans` capability to `api/openapi.yaml`. Define the plan metadata, detail, outcome, and session SSE schemas and examples. Document authentication, list filters, validation state, error codes, and reconnect behavior in `api/CONVENTIONS.md`. Verify examples and references with `just api-lint`.
- [x] 1.2 Refresh generated API types and the system description projection as required by the contract changes. Verify `just web-gen-check` and `just api-lint`.
- [x] 1.3 Add capability-gated, HTTP-only conformance cases for lists, detail, request and lifecycle errors, mixed application results, audit, and live and replayed session events. Document how a test deployment provisions an eligible proposer and deterministic submitting backend, and verify that the disk-free profile skips only the capability-dependent cases.

## 2. Persist plan lifecycle and notifications

- [x] 2.1 Add reviewer-scoped detail and keyset queries for both lists. Add migration coverage with schema-18 pending, interrupted, and completed plans and verify that the migration preserves provenance and audit after session deletion.
- [x] 2.2 Implement mutually exclusive approval and decline, terminal application finalization, and atomic recording of submission, decline, and completion notifications. Verify transaction rollback, decision races, duplicate finalization, and retained event queries with store tests.

## 3. Wire HTTP review and decisions

- [x] 3.1 Wire one shared change plan service, the capability, reviewer-scoped list and detail routes, and the safe review and audit projection. Verify pagination and filter binding, identity and session isolation, escaped summaries, and the unsupported profile through HTTP tests.
- [x] 3.2 Bind apply and decline to the HTTP viewer and rebuild the live originating session and proposer context for apply. Verify strict no-body decisions, revoked authority, stale references, target collisions, dependency skips, independent creations, and replay of interrupted application without duplicate effects in the plan application and HTTP integration suites.
- [x] 3.3 Expose the session SSE endpoint with reviewer-filtered ordered delivery, replay and expiry, and the committed-event handoff to live delivery. Verify stream reconnect, events after turn completion, authentication, and recovery via pending list and plan detail in HTTP tests.

## 4. Verify the complete workflow

- [x] 4.1 Run the change plan conformance cases against the documented configured server and run `just conformance-py` for baseline coverage. Confirm a plan submitted through a turn can be applied or declined through HTTP, closed decisions return the documented conflict, and the earlier per-turn event lifecycle still passes.
