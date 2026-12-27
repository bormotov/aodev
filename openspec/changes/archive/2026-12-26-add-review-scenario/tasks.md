# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Extend OpenAPI and shared schemas for Review support, task type, launch settings, progress, blocker closure, errors and result variants. Regenerate models and run `just api-lint`.
- [x] 1.2 Add capability-gated HTTP launch tests for validation, repeated agent IDs, description versus attachment, replay and conflicts. Verify rejection leaves history unchanged and unsupported servers skip.
- [x] 1.3 Add deterministic HTTP cases for user closure and retries, access denial, Stop, progress, publication and attachment after chat deletion. Validate Ideas and Review fixtures against shared schemas and document the backend setup in `docs/testing.md`.

## 2. Domain and persistence

- [x] 2.1 Add pure Review validation and result construction in core. Unit-test comment classification, exact reply coverage, author identity, unchanged drafts, failure handling and disjoint risk and disagreement lists.
- [x] 2.2 Migrate SQLite card and run checks and add Review state. Test fresh and upgraded databases including legacy launch replay, disabled boards, indexes, foreign keys and existing Ideas results.
- [x] 2.3 Implement transactional admission, membership binding, state reads and guarded phase writes. Test stale rounds, independent launches and preservation of the description.
- [x] 2.4 Persist blocker decisions and atomic publication. Test concurrent author and human closure, duplicate requests, late turns, cancellation, immutable history, project cleanup and attachment snapshots.

## 3. Runtime and HTTP service

- [x] 3.1 Dispatch Review from the board launch path alongside Ideas. Use scripted backend tests to verify role-specific input, serial turns, repeated rounds, empty reviews, malformed output and the round limit.
- [x] 3.2 Wire busy state, deferred deliveries, Stop and restart handling. Test cancellation in each phase, late replies and ordinary follow-up messages.
- [x] 3.3 Expose session progress, the human closure operation and typed project documents. Verify access checks, event counts, 404 and 409 outcomes and capability dependencies with server tests. Update the system description and run `just py-lint` and `just py-test`.

## 4. Board and chat

- [x] 4.1 Run `just web-gen` and use generated types for Review in card forms and the run picker. Test capability fallback, holder removal, repeated agents, limit bounds and retry payloads.
- [x] 4.2 Show progress, replies and blockers in chat. Explain risk acceptance beside Close and keep Stop available. Test reconnect, closure conflicts and terminal controls.
- [x] 4.3 Render both result kinds in chat and history and document the Review workflow. Test separate disagreements and risks, attribution, reuse and unchanged Ideas rendering. Run `just web-lint`, `just web-test` and `just web-gen-check`.

## 5. Integration verification

- [x] 5.1 Run `just conformance-py` and the configured Review and Ideas HTTP suites. Confirm supported cases execute without skips and old launch payloads still work.
- [x] 5.2 Run focused browser tests from card creation through automatic revision, user closure, round-limit publication, result reuse and Stop. Inspect desktop and narrow layouts and run `just docs-memory` and `just docs-memory-check` for indexed documentation.
