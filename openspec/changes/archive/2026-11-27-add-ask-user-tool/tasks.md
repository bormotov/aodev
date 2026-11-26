# Tasks

## 1. User-input model and eligibility

- [x] 1.1 Add the core request and answer types, tool schema, and validation. Verify in core tests that order and identities stay stable, mixed choice and free-text answers are accepted, malformed payloads are rejected as a whole, and display content remains literal.
- [x] 1.2 Gate registration and dispatch on a turn-scoped human adapter and resumable client-mode execution. Verify that native and no-tool modes, unconfigured harnesses, subagents, background runs, and memory-save passes do not wait or create a pending request.

## 2. Checkpoint storage

- [x] 2.1 Add in-memory and SQLite persistence for pending and ready continuations. Use the ordered migration and verified backup pattern, update the schema and rollback notes in `AGENTS.md`, and verify migration preserves existing transcript and turn records.
- [x] 2.2 Add guarded publication, answer commit, resumption claim, and cancellation. Use store contract tests for history linkage, stale or foreign submissions, competing writers, answer-versus-cancel ordering, and the one-active-turn rule after reopen.

## 3. Turn execution and harness recovery

- [x] 3.1 Suspend and resume the client-mode loop at the saved tool position. In `test_loop.py`, verify that the answer arrives as a result for the original call, earlier calls are not replayed, later siblings execute in order, and subsequent waits retain the turn ID and step budget.
- [x] 3.2 Wire internal discovery, answer submission, and cancellation into the runner. In `test_runner.py`, verify that the wait becomes visible after commit, event retention does not expire it, and cancellation releases the session while retaining coherent tool history.
- [x] 3.3 Recover pending and ready continuations in startup and preserve them on shutdown. Use a reopened SQLite store to verify restart before answer, restart after answer commit and before handoff, and exactly one accepted result under duplicate wake-ups. Keep the existing orphaned-turn and running-turn shutdown tests passing.

## 4. Integration checks

- [x] 4.1 Run `just py-test`, `just py-lint`, and `just api-lint`. Verify that the implementation changes are internal to the harness and that OpenAPI, generated clients, and UI files have no changes from this work.
