# Tasks

## 1. Core models and generation

- [x] 1.1 Add the immutable Agent record, model binding, lifecycle errors and async store interfaces in `aodev-core`. Verify existing snapshot callers retain their defaults and core tests cover copying agent settings into independent snapshots and deriving turn-only overrides.
- [x] 1.2 Centralize effective system instruction assembly in the core prompt path. Verify both generation modes use the captured instruction, and cover empty prompts, memory ordering, transcript replay and identity filtering in loop tests.

## 2. Agent and session persistence

- [x] 2.1 Implement agent create, read, edit, archive and guarded deletion in both stores. Add atomic creation by active agent ID and preserve the inline creation signature. Extend shared store tests for snapshot isolation, distinct inline values, successor reuse after archival, archive and deletion conflicts, and deletion after the last session is removed.
- [x] 2.2 Add the next SQLite migration with agent records, referential integrity and deterministic seeding. Extend migration tests for version 5 and older histories, same-ID snapshots, missing identities and models, failed backup or backfill, and database reopen. Document schema version and rollback in `AGENTS.md` alongside the existing migration guidance.
- [x] 2.3 Verify SQLite transactions across separate connections when a new session races with agent deletion, archival or edit, and when simultaneous inline creates need a successor. Assert that snapshots are complete and every committed link resolves.

## 3. Existing entry points and model binding

- [x] 3.1 Share inline defaults and backend/model resolution across HTTP creation and CLI graph wiring. Update callers to use the returned snapshot and identity. Verify existing request shapes, defaults, session filters, CLI output, author IDs and HTTP participants through entry-point tests.
- [x] 3.2 Use the captured backend and model binding in the CLI continuation and HTTP turn runner. Add focused tests for an edited agent, backend-default behavior, a missing or mismatched concrete binding, and temporary backend and step overrides, including later turns resuming the original snapshot.

## 4. Integration verification

- [x] 4.1 Run `just py-lint`, `just py-test`, `just api-lint` and `just conformance-py`. Verify the existing CLI and HTTP flows work against the migrated store, and confirm that the OpenAPI contract and WebUI need no changes.
