# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Follow the API contract change workflow. Update OpenAPI, standalone schemas, examples and API conventions for both lists, calls, messages, embedded sessions and both event streams. Regenerate system information and run `just api-lint`.
- [x] 1.2 Extend HTTP-only author tests for stable membership across create/list/get/patch, pagination, tools and SSE replay. Retain old participant assertions and verify forged attribution fails with 400 before changes to state.
- [x] 1.3 Add capability-gated conformance scenarios for role projections, branch receipt retries, delegated input, human resolutions, command events and automated notices. Confirm tests exercise the new fields against the appropriate profiles.

## 2. Membership and persistence

- [x] 2.1 Capture deterministic pre-change model requests for ordinary, compacted and branched chats with role grants and tool history. Verify repeat captures match under fixed inputs.
- [x] 2.2 Add immutable membership and optional contribution references to core and store interfaces. Test kind, agent linkage, ID stability and legacy role accessors.
- [x] 2.3 Implement atomic creation, role ownership, attributed writes and deletion in both stores, including CLI, inline and executor creation. Extend store contract tests for invalid references, role validation failure, isolation, archival and restoration.
- [x] 2.4 Follow the database migration workflow for the next session schema version. Test disposable version 36 and older upgrades with empty sessions, unavailable roles, delegated input, ambiguous authors, linked and orphan calls and retained events. Verify order, boundaries, metadata, restart and backup failure rollback. Document and exercise recovery in docs/storage-migrations.md.
- [x] 2.5 Resolve inherited attribution against branch membership. Test nested prefixes, independent empty role selections, source immutability, inherited structured answers and retry identity.

## 3. Runtime and clients

- [x] 3.1 Propagate responsibility through direct and prepared input, model events, client and native tool execution, interruption and resume. Test failed calls, explicit answers, automatic outcomes and self-delegation against the design table.
- [x] 3.2 Read role selections from the agent membership and keep attribution out of backend payloads. Compare migrated and fresh requests with the baseline from 2.1, including resumed role grants and nested calls.
- [x] 3.3 Update Python response models, mappers and event producers. Test live and replayed turn and session events against history, including omitted IDs on recall and broadcasts and unchanged producer identities.
- [x] 3.4 Run `just web-gen` and `just web-gen-check`. Verify existing chat rendering, role selection and streaming with relevant browser tests and unchanged UI.

## 4. Integration checks

- [x] 4.1 Run `just py-lint`, `just py-test`, `just web-lint`, `just web-test` and `just api-lint`. Run `just docs-memory` and `just docs-memory-check` for indexed documentation changes.
- [x] 4.2 Follow the conformance workflow and run `just conformance-py` plus affected capability profiles. Verify both legacy author assertions and new membership scenarios pass.
