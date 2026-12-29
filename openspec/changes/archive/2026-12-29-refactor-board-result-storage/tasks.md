# Tasks

## 1. Capture existing behavior and define the shared record

- [x] 1.1 Characterize current Ideas, Review and Debate publication with store and server regression tests. Compare list and detail fields, legacy kind omission, equal-time ordering, result IDs in progress and history, and attachment snapshots before changing persistence.
- [x] 1.2 Define the immutable card-owned result and optional source in core. Test complete and partial provenance, empty content, optional author and summary, and the requirement for a structured document and launch source for all three current kinds.
- [x] 1.3 Define the mapping between common metadata and scenario documents. Verify existing Ideas ranking and authors, Review decisions and Debate outcomes round-trip without extra public fields or invented summaries.

## 2. Upgrade the session database

- [x] 2.1 Add the next ordered SQLite migration after version 50, retaining original-version backup checks. Verify the direct card key, unique launch scope, paired source fields, document checks and ordering index on fresh and upgraded databases.
- [x] 2.2 Backfill all existing result records using canonical relational IDs and the saved document kind. Verify exact JSON and timestamp preservation, legacy Ideas, moved or deleted chats, nullable metadata and unchanged input snapshots against populated version 50 fixtures.
- [x] 2.3 Exercise earlier scenario upgrades through the version 50 card remap, including duplicate legacy card IDs. Check original document IDs, canonical owner lookups, unchanged row counts, foreign keys and idempotent reopen.
- [x] 2.4 Document version, backfill and rollback in docs/storage-migrations.md. Test failed migration rollback, retry with an existing verified backup, safe handling of an invalid backup and rejection of newer schemas. Verify the original backup's version and contents.

## 3. Consolidate publication and reads

- [x] 3.1 Introduce one transaction-bound result writer and integrate Ideas, Review and Debate with it. Preserve scenario-specific guards and terminal processing. Run the existing scenario storage and runtime tests and confirm there is one production result insertion path.
- [x] 3.2 Test duplicate and late publication, Stop races and injected errors between insertion and completion. Assert exactly one result and the existing event count on success, no partial writes on failure and correct turn cleanup after restart.
- [x] 3.3 Consolidate result listing, detail lookup and attachment reads. Verify unchanged public payloads, ordering, chat-independent history, same-project cross-card reuse, disabled-board rejection, foreign scope rejection, re-enablement and project deletion.
- [x] 3.4 Run `uv run pytest py/packages/store/tests`, `just py-lint` and `just py-test`. Verify schema-pinned legacy fixtures still exercise their original database versions.

## 4. Verify compatibility

- [x] 4.1 Run `just conformance-py` and the documented Ideas, Review and Debate profiles against a capable disposable server. Check outcomes in test_scenario_runs.py, test_review_scenario.py and test_debate_scenario.py and record any skipped coverage.
  - `just conformance-py`: 241 passed, 124 skipped (optional capability/fixture-gated suites outside scenario coverage).
  - Targeted Ideas/Review/Debate profiles: all 13 tests passed with no skips (1 schema fixture, 1 Ideas, 4 Review, 7 Debate).
- [x] 4.2 Regenerate indexed recovery documentation with `just docs-memory`, pass `just docs-memory-check`, `git diff --check` and `openspec validate refactor-board-result-storage --strict`. Review the diff for unchanged HTTP schemas, WebUI and task-result-history artifacts.
  - All checks passed; `api/` and `web/` have no diff and `openspec/changes/task-result-history` was not modified.
