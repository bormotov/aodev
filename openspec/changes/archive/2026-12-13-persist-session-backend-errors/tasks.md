# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Document session-backend-errors, listSessionBackendErrors, pagination, authorization, safe detail and placement in api/openapi.yaml. Refresh generated system information and verify examples with `just api-lint`.
- [x] 1.2 Add capability-gated HTTP tests using /fail, successful and cancelled turns. Check getTurn agreement, page size one, access isolation and unchanged listMessages. Verify collection and capability skips against an older server.

## 2. Session history storage

- [x] 2.1 Add a typed core history read and implement it in memory with atomic sequence and anchor capture. Test tool results, hidden messages, cancellation races and unchanged message counts.
- [x] 2.2 Add schema 30 nullable turn fields and index with verified backup. Update AGENTS.md and docs/data-directories.md with rollback steps. Test fresh creation, version 29 upgrade, rollback on failure and preservation of legacy rows.
- [x] 2.3 Implement SQLite terminal capture and paginated reads. Run shared store tests for restart, ordering, missing inputs, nested branch boundaries, deletion and rollback without orphan entries.

## 3. Python server

- [x] 3.1 Wire the authorized route and capability in regular and conformance profiles. Test invalid cursors, inaccessible sessions, unsafe legacy exceptions, safe diagnostic fallback and missing sources.
- [x] 3.2 Exercise a backend failure followed by a successful turn against reopened storage with expired events. Verify history survives, prompts, compaction and memory omit errors, and other event feeds replay correctly. Run `just conformance-py` and `just py-test`.

## 4. WebUI

- [x] 4.1 Regenerate client types with `just web-gen` and verify `just web-gen-check`. Add scoped paginated loading and terminal refresh. Test session changes, retries, older servers and out-of-order fetches.
- [x] 4.2 Render accessible plain-text errors at message boundaries, including unknown placement and live fallback. Extend Chat tests for SSE and getTurn overlap, repeated identical failures, remount and subsequent success. Verify with `just web-test`.
- [x] 4.3 Add a browser regression for failure, retry and reload. Run `just web-e2e` and verify each failed turn appears once before the later successful reply.
