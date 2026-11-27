# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Define the capability, session field, three operations, problem codes and SSE variants in `api/openapi.yaml` and the shared JSON Schemas. Include examples for discovery, answers, dismissal, conflicts and reconnect. Regenerate Python DTOs and WebUI contract types, and verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated black-box HTTP coverage for the deterministic `/ask-user` fixture, including event ordering and schema validation, reload and replay, busy protection, input validation, both resolution paths, stale and unknown IDs, cancellation and one linked result. Verify the suite collects and gates on `user-input`.

## 2. Durable resolution

- [x] 2.1 Extend the harness and both stores with a declined tool result and typed resolution outcomes. Verify unit tests for unchanged invalid submissions, competing answers and dismissals, cancellation races, and a stale request targeting a later wait in the same turn.
- [x] 2.2 Add the ordered SQLite migration for compact resolution records and recoverable SSE sequence metadata. Verify existing pending and ready checkpoints migrate intact, resolved requests remain identifiable after restart, and session deletion removes their records. Update `AGENTS.md` with upgrade and backup guidance.

## 3. HTTP and runner integration

- [x] 3.1 Wire the three operations and the shared Session representation into the Python API, using the existing viewer and problem helpers. Verify token enforcement, session and viewer binding, request validation, and the waiting indicator on list and detail responses.
- [x] 3.2 Wire serialized request and resolution publication, one-time continuation and parked-turn cancellation into the runner. Verify the resumed turn retains its identity and budget, repeated waits remain addressable, and cancellation emits the terminal event.
- [x] 3.3 Keep SSE open with heartbeats during suspension and validate replay before opening the response. Verify old replay expires across restart, a fresh stream receives subsequent events with increasing IDs, and pending and ready checkpoints recover correctly with SQLite.
- [x] 3.4 Add the deterministic conformance backend interaction and advertise the capability on supported server profiles. Verify the process emits the fixture's expected questions and accepts either resolution path through HTTP.

## 4. Integration verification

- [x] 4.1 Run the affected Python package tests, `just conformance-py`, `just api-lint` and `just web-gen-check` to verify the integrated server and contract.
