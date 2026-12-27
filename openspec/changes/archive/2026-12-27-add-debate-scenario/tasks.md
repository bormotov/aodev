# Tasks

## 1. HTTP contract and acceptance tests

- [x] 1.1 Extend api/openapi.yaml, shared schemas and API conventions for Debate capability dependencies, launch validation, progress, continuation, errors and result variants. Verify legacy payloads and strict request examples with just api-lint.
- [x] 1.2 Define deterministic Debate fixtures in docs/testing.md and add capability-gated HTTP conformance tests for launch replay, phase visibility, intervention, authorization, duplicate requests and Stop.
- [x] 1.3 Cover empty and repeated rounds, failure disclosure, final additions, attributed withdrawals, disputes, history after deletion and attachment reuse in conformance tests.

## 2. Core rules and persistence

- [x] 2.1 Extend core Board validation and scenario types. Test bounds, defaults, incompatible fields, replay and membership identity.
- [x] 2.2 Implement Debate batch validation, state derivation, progress comparison and result assembly. Unit-test duplicate text, missing criteria, invalid actors, revisions, withdrawal, failed verdicts and both stop conditions.
- [x] 2.3 Add the ordered SQLite migration and rollback notes in docs/storage-migrations.md. Test upgrade with legacy Ideas and Review launches, deleted sessions, disabled boards and preserved constraints.
- [x] 2.4 Persist run snapshots, guarded phase changes, pause decisions and atomic publication. Test concurrent continuations, stale turns, cancellation races and single result creation.

## 3. Execution and API

- [x] 3.1 Implement Debate phase scheduling and deterministic backend fixtures. Test independent contexts, ordered batches, question delivery, repeated participation, timeouts and empty schedules.
- [x] 3.2 Integrate launch, session and history mapping, result reads and human continuation. Test access boundaries, strict payloads, retry behavior and event counts over HTTP.
- [x] 3.3 Enforce busy and deferred delivery rules through pauses. Test Stop, restart with no active turn, late callbacks and ordinary follow-up messages.
- [x] 3.4 Wire capability advertisement and update server resource documentation. Verify capability dependencies and existing Ideas and Review behavior.

## 4. WebUI

- [x] 4.1 Regenerate the client with just web-gen. Add Board type, roster, limit and history controls with tests for unsupported servers, invalid selection and retries.
- [x] 4.2 Add chat progress, attributed exchanges, staged closures, constraints, questions, Continue and Stop. Test reload, unsaved edits, conflicts and double submission.
- [x] 4.3 Render results in chat and history with attachment support. Document the flow in docs/web-ui.md and add browser coverage for pause, continuation, publication and reuse.

## 5. Integration checks

- [x] 5.1 Run just api-lint, just py-lint, just py-test and just conformance-py with Debate exercised alongside Ideas and Review.
- [x] 5.2 Run just web-lint, just web-test, just web-gen-check and relevant just web-e2e cases. Inspect desktop and narrow layouts.
- [x] 5.3 Run just docs-memory and just docs-memory-check for indexed documentation, then validate the change with openspec validate add-debate-scenario --strict.
