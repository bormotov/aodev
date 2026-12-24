# Tasks

## 1. Define and test v1 linkage

- [x] 1.1 Follow api-contract-change to update OpenAPI, Message and affected event schemas and examples. Verify linked and legacy examples with just api-lint and schema tests.
- [x] 1.2 Extend api/conformance/tests/test_turns.py for normal, tool, failed and cancelled turns, strict input and busy conflicts. Verify the tests detect missing or mismatched IDs across SSE, nested messages and history.
- [x] 1.3 Add capability-gated coverage for resumed input, repetition and branch provenance. Verify inherited and fresh links independently in the corresponding profiles.

## 2. Establish durable ownership

- [x] 2.1 Extend core domain and protocols with membership-scoped state, execution snapshots and optional message links. Test membership validation, unknown values and unchanged session settings.
- [x] 2.2 Follow database-migration to add the ordered session upgrade and document rollback in docs/storage-migrations.md. Test verified backup, migration failure, mixed linked and unlinked history, compacted sessions, suspended turns and second reopen.
- [x] 2.3 Update both stores and message codecs. Run parity tests for participant isolation, snapshot round trips, branch prefixes and atomic interruption records.
- [x] 2.4 Make admission and terminal writes conditional on session availability and turn identity. Test concurrent writers, stale completions and rejected inputs leaving no residue.

## 3. Preserve context behavior

- [x] 3.1 Move checkpoint reads and publication to the acting membership. Extend compaction tests for failed publication, unchanged boundaries, memory coverage and branch isolation.
- [x] 3.2 Track known usage by completed step and context size from the participant view. Test partial provider counts, tool steps and resume without double counting.
- [x] 3.3 Scope reusable prompt state to the membership. Test matching provider requests, cache reuse across turns and invalidation on incompatible inputs.
- [x] 3.4 Update docs/sessions.md to distinguish shared chat settings, participant state and execution metadata. Check the examples against participant context fixtures.

## 4. Connect execution paths

- [x] 4.1 Capture participant, effective model and role settings in the HTTP runner and branch and delegation admission paths. Extend role tests for overrides, later edits, early failure and continuation recovery.
- [x] 4.2 Use the same durable lifecycle for CLI run and chat. Test successful and interrupted runs, competing HTTP admission and one stored record per input.
- [x] 4.3 Carry IDs through input, model and tool messages, command templates, events and response serializers. Test history and live output agreement, original authorship and omission for unrelated activity.
- [x] 4.4 Finalize only the matching turn on error, cancellation and restart. Exercise late cancellation, orphan recovery, suspended and answered waits, queued work and exactly one terminal event in runner tests.
- [x] 4.5 Regenerate WebUI bindings from the contract. Verify just web-gen-check and existing chat browser tests with no new UI.

## 5. Integration checks

- [x] 5.1 Run just py-lint, just py-test, just web-lint, just web-test and just api-lint and resolve regressions.
- [x] 5.2 Follow run-conformance to run just conformance-py and affected capability profiles. Confirm the correlation cases pass alongside existing cancellation and session tests.
- [x] 5.3 Run just docs-memory and just docs-memory-check for indexed documentation and verify strict OpenSpec validation.
