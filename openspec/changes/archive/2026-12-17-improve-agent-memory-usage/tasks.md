# Tasks

## 1. Contract and HTTP expectations

- [x] 1.1 Update OpenAPI, schemas, examples and operation documentation for the four permission keys, discovery, v2 Agent and Role writes, retired writes and required nullable source fields. Run `just api-lint` and regenerate server models and Web types from source.
- [x] 1.2 Update HTTP-only fixtures and conformance cases for capability discovery, authorized retirement, strict invalid keys, inheritance, empty arrays, source integrity and duplicate creation. Confirm the new cases distinguish the old server behavior.

## 2. Permissions and settings

- [x] 2.1 Separate callable names from selectable settings, update defaults, role resolution, plans and agent projections. Test sparse overrides, resets, unsupported backends and stale plans.
- [x] 2.2 Migrate ordered selections and layered settings in the session store. Document the OR mapping and verify all four input combinations, inherited and pinned values, archived records, retry and reopening.
- [x] 2.3 Wire versioned routes, discovery and authenticated retirement responses. Update internal callers and API usage examples. Verify create, patch, read-back and error conformance cases.
- [x] 2.4 Synchronize existing WebUI agent and role controls and client requests only. Verify browser and component tests for inherited choices, clearing all, absence of obsolete keys and missing capabilities.

## 3. Creation provenance

- [x] 3.1 Extend trusted source types and SQLite memory persistence. Document nullable columns and upgrade steps. Test legacy rows, migration failure recovery, reopen, deduplication, update and soft deletion.
- [x] 3.2 Capture method and available generation context in ordinary calls, save passes, explicit compaction and HTTP creates. Test client and native timing, missing model, agent reconfiguration and conflicting metadata.
- [x] 3.3 Map all source fields in HTTP entry responses and document null semantics. Verify stored, historical and built-in records through list, search and get in the Memory conformance profile.

## 4. Browsing and memory guidance

- [x] 4.1 Expand read in the shared registry and add paginated previews through MemoryService.list. Test validation, truncation, empty and final pages, stable order, all-mode ranking, untrusted text, inaccessible direct reads and native replay.
- [x] 4.2 Verify permission capture and enforcement across CLI, server and lifecycle saves. Test direct calls to disabled tools, mid-turn updates, digest independence and unchanged documentation audiences.
- [x] 4.3 Update read and write descriptions, using-memory and configuring-memory. Correct defaults and examples in docs/memory.md and role documentation. Test catalog triggers, on-demand loading, lifecycle guidance and duplicate handling.

## 5. UTF-8 and recall

- [x] 5.1 Audit Python JSON emitters including implicit defaults, devtools, configuration, review and persistence paths. Replace ASCII JSON escaping and dependent ASCII encodings. Verify Cyrillic and emoji round trips, deterministic revisions, stale checks and branch hashes.
- [x] 5.2 Measure complete escaped UTF-8 bytes for digest and activity excerpts. Preserve boundary protection in shared prompt consumers. Test exact fits, one-byte overflow, mixed scripts, control characters and valid truncation.
- [x] 5.3 Skip oversized candidates across pages and report exactly the included entries. Document packing and verify a long first note, gaps, all oversized, zero budget and bounded termination.

## 6. Event saves and integration

- [x] 6.1 Set the unconfigured event-save default consistently across startup, CLI, server and role defaults. Update configuration docs and HTTP tests. Verify environment, managed restart, role and agent opt-outs, missing write tools, no new activity and timeout isolation.
- [x] 6.2 Exercise a deterministic two-session flow with a durable correction, browse, search and read after restart. Check provenance, absence of redundant writes and unchanged ordinary transcript. Regenerate indexed docs with `just docs-memory` and verify `just docs-memory-check`.
- [x] 6.3 Run `just api-lint`, `just py-lint`, `just py-test`, `just conformance-py`, the Memory and restart profiles, `just web-lint`, `just web-test`, `just web-gen-check` and relevant browser tests. Verify `openspec validate improve-agent-memory-usage --strict`.
