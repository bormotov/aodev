# Tasks

## 1. Session command entry point and catalog

- [x] 1.1 Add the command-aware harness submission, structured invocation, and catalog entry points. Verify that ordinary text and escaped slashes reach the existing turn runner, equivalent invocations resolve the same command, and unknown commands fail without model calls or user messages.
- [x] 1.2 Discover OpenCode Markdown templates using the live Skill context and shared trust constant. Verify origin metadata, precedence and fallback, both directory spellings, nested names, reserved names, and rejection of paths outside trusted roots. Document source directories and supported Markdown syntax.
- [x] 1.3 Implement single-pass template argument expansion. Verify raw and quoted positional arguments, missing values, fallback appending, literal shell syntax, and one ordinary turn using the selected session agent.

## 2. System actions and history

- [x] 2.1 Add durable command outcome events and an authorized history reader. Verify event order and stable IDs after reopen, session deletion, migration from existing data, and unchanged message listing behavior.
- [x] 2.2 Implement model-free help and memory search. Verify the effective help catalog, bounded authorized search, replay authorization, empty and unavailable results, invalid-argument guidance, and absence of model calls or transcript messages.

## 3. Compaction and memory coordination

- [x] 3.1 Add a durable compaction reservation and atomic checkpoint/event publication to session storage. Verify exclusion with active and suspended turns, cross-process conflicts, abandoned reservations, and atomic failure behavior.
- [x] 3.2 Implement deterministic context reduction and prompt projection. Verify bounded summaries, retained tool-call linkage, successive compactions, redaction and transcript preservation, including the first turn after reopening a compacted session.
- [x] 3.3 Record durable save coverage with memory writes and coordinate lifecycle saves with explicit compaction. Verify full and partial coverage, no-write and timeout cases, overlapping workers, idempotent retries across the two databases, and ordinary memory scope, provenance, redaction, and exact-text deduplication.
- [x] 3.4 Connect the compact action to the checkpoint and memory flow. Verify no inference, no-op behavior, readable outcome events, and retry after a memory commit followed by a session publication failure. Document migration and rollback for both stores and update repository guidance for the new behavior.

## 4. Integration verification

- [x] 4.1 Exercise a persisted session through template expansion, explicit compaction and a subsequent ordinary turn using the harness entry points. Run `just py-test` and `just py-lint`, and verify the HTTP contract, generated clients, and UI have no changes in this implementation.
