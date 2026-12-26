# Tasks

## 1. Contract and HTTP acceptance

- [x] 1.1 Extend OpenAPI and shared schemas for capability negotiation, Ideas card and launch validation, optional result input, session progress, cancellation, history and project result reads. Regenerate Python models and system description and run `just api-lint`.
- [x] 1.2 Add capability-gated HTTP tests alongside project and turn conformance for valid launches, invalid rosters and limits, replay, stale edits, progress, busy conflicts, Stop and private output exclusion. Verify unsupported profiles skip them.
- [x] 1.3 Add HTTP fixtures for completed and degraded documents, project listing, cross-card attachment, deleted chats and unauthorized references. Document the profile and request examples in docs/testing.md and docs/server-resources.md and validate examples against the schemas.

## 2. Domain and storage

- [x] 2.1 Add core scenario phase and result types, proposal and grouping validators and membership-based eligibility. Unit test over-limit replies, repeated agent IDs, partition failures and coauthors.
- [x] 2.2 Implement ballot validation, exact ranking and objection selection. Test invalid ballots, unequal vote counts, tied means, tied objections, single scores and unscored results against fixed expected documents.
- [x] 2.3 Migrate SQLite card and run constraints and add phase, input and result persistence. Test legacy digests, indexes, disabled boards, deleted chats, project cleanup and foreign-key integrity on upgrade.
- [x] 2.4 Extend atomic launch admission with normalized replay, result authorization and snapshots. Inject failures to verify rollback and assert unchanged description, one event and no duplicate turns on retry.
- [x] 2.5 Implement guarded phase transitions, terminal cleanup and atomic publication. Race stop against completion in store tests and verify exactly one terminal outcome and at most one document.

## 3. Server execution

- [x] 3.1 Dispatch Ideas through the fixed phase sequence from board activation. Test serial turn identity, queue handoffs, deferred input and ordinary follow-up with scripted backends.
- [x] 3.2 Build isolated proposal, grouping and scoring contexts and supply attached input to all launch types. Inspect recorded requests, logs, events and public history for attribution leaks, peer drafts, previous votes and self-votes.
- [x] 3.3 Handle participant errors, timeouts, invalid grouping, empty electorates and publication. Verify partial success, singleton fallback and zero-proposal failure with deterministic server tests.
- [x] 3.4 Expose session progress, history and authorized result reads. Extend message cancellation and restart reconciliation. Test reload, stale stops, late callbacks and session release. Enable capability advertising only with all required support.
- [x] 3.5 Document scenario visibility, recovery and result lifetime in docs/sessions.md. Verify the documented outcomes with `just py-lint`, `just py-test` and `just conformance-py` including the Ideas profile.

## 4. Board and chat

- [x] 4.1 Run `just web-gen` and add generated-type client calls. Test unknown task types and older servers with no scenario fields or requests. Run `just web-gen-check`.
- [x] 4.2 Extend BoardTab creation, edits, launch picker, history and project result selection. Test limits, roster changes, retry preservation, unavailable inputs and attachment to ordinary runs.
- [x] 4.3 Render phase progress, Stop, failure states and the ranked document in chat. Test reconnect, tied and unscored rows, author attribution, objections and return to ordinary sending.
- [x] 4.4 Update docs/web-ui.md and UI guidance. Run `just web-lint`, `just web-test` and browser tests covering launch, stop, completion and reuse on another card. Check desktop and narrow layouts.
- [x] 4.5 Refresh indexed documentation with `just docs-memory` and verify `just docs-memory-check` and `git diff --check` pass.
