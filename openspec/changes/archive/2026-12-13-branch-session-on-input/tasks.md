# Tasks

## 1. Contract and conformance

- [x] 1.1 Define capability discovery, lineage, branch submission variants, expected boundary, idempotency and recursive deletion in OpenAPI and shared schemas. Regenerate system info and verify with `just api-lint`.
- [x] 1.2 Add capability-gated HTTP tests for text and form branches, stale or unauthorized input, retries and protected deletion. Verify discovery and collection against the existing profile.

## 2. History and deletion

- [x] 2.1 Add core types and store migration for indexed parent links, fixed positions and receipts. Test existing-session upgrade and backup restoration and document rollback in repository guidance.
- [x] 2.2 Implement prefix composition for transcript, command/result history, prompt and compaction. Test nested pagination, stable identities, authorization and later parent writes.
- [x] 2.3 Implement preview and atomic recursive cleanup. Test changed membership, busy descendants, refusal, successful subtree deletion and legacy leaf behavior.

## 3. Branch execution

- [x] 3.1 Implement atomic text submission and restart-safe dispatch in store, runner and HTTP adapter. Test concurrent source advancement and lost-response retries.
- [x] 3.2 Persist and resume unfinished tool batches for ordinary and branched answers, validate the guarded history after completed sibling calls, and commit only the branch answer. Test independent answers, multi-question forms, stale requests, remaining budget and restart without repeated tool effects.

## 4. WebUI and integration

- [x] 4.1 Regenerate the client, add the checkbox to composer and QuestionCard, retain operation IDs on retries and open the branch after acceptance. Test default submission, failed submission and independent answers.
- [x] 4.2 Add subtree preview and confirmation to deletion UI. Test decline, changed subtree and ordinary leaf deletion. Document both branch gestures.
- [x] 4.3 Verify the capability-enabled conformance suite, Python tests, web type generation and end-to-end branch flows, including a restart between branch commit and first execution.
