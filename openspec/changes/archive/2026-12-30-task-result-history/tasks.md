# Tasks

## 1. Contract and HTTP coverage

- [x] 1.1 Specify task-result-history, worker and result schemas, card projections and the v1 paged card results read in api/openapi.yaml and shared schemas. Validate examples for parallel rosters, missing legacy summary, text-only failure and successful document references.
- [x] 1.2 Define the four capability-gated v2 POSTs, legacy 410 responses, strict request and replay rules, authorization and Problems. Update api/CONVENTIONS.md, regenerate with `uv run --package aodev-devtools aodev-devtools api gen-system-info` and pass `just api-lint`.
- [x] 1.3 Adapt existing board, task-link, session panel, approval and scenario conformance helpers to negotiate workflow versions. Verify old profiles continue to run their v1 cases and supporting profiles exercise retired writes.
- [x] 1.4 Add HTTP-only cases for all starting columns, one worker per group, both completion orders, replay, invalid targets, pagination, snapshots and scenario interruption. Document deterministic fixtures and verify the new cases run in 4.4.

## 2. Domain and persistence

- [x] 2.1 Define immutable worker metadata, outcome and snapshot contracts in core using BoardResult. Unit-test the transition matrix, historical taker preservation, stalled derivation independent of old results, and the absence of a separately mutable count.
- [x] 2.2 Implement common atomic start and terminal operations for supported in-memory board paths. Test repeated starts, duplicate call IDs, cross-card isolation, concurrent finishes and exactly one stored result per worker.
- [x] 2.3 Add the next ordered SQLite migration, active rows, result provenance and ordering, constraints, receipts and indexes. Verify populated version 51 and multi-step upgrades preserve documents, prior snapshots, aliases, links, titles and historical takers.
- [x] 2.4 Document backfill and rollback in docs/storage-migrations.md. Test fresh creation, old stalled cards, confirmed running scenarios, reopen, verified backup contents, interrupted migration retry, foreign keys and newer-version refusal on disposable files.
- [x] 2.5 Implement SQLite transactional admission, completion and paginated reads. Test same-worker and different-worker races, rollback after injected failure, one event per commit, revision changes, stale approval invalidation and replay after restart. Run `uv run pytest py/packages/store/tests`.
- [x] 2.6 Audit all published-result joins, scenario progress, document selection and attachment snapshots. Test that ordinary summaries and non-success outcomes appear in card history without becoming attachable or displacing published documents.

## 3. Runtime and tools

- [x] 3.1 Register one worker atomically for human and agent Take, Run and Take into chat. Verify group membership order, source identity, repeated Done starts, literal user input, first-title and link rules, and no worker on failed admission.
- [x] 3.2 Capture the brief and prior results in commit order. Deliver agent context independently of user messages and chosen attachments. Test overlapping starts, later card edits, old document references, failed and cancelled summaries and paged access to a fixed long snapshot.
- [x] 3.3 Extend project_board_inspect, project_board_take and project_board_finish and update packaged overview, taking and finishing Skills. Test exact worker selection, required summaries, discovery, result authorship, agent and human completion of shared work and legacy tool fallback.
- [x] 3.4 Bind ordinary execution termination to specific worker IDs. Test ordinary replies and input waits staying active, explicit finish, group partial errors, definitive failure, Stop, unrelated tasks in the same chat, moved or deleted sources and late callbacks.
- [x] 3.5 Generate deterministic Ideas, Review and Debate summaries alongside each original published document. Verify one result identity, accurate caveats, preserved structured content and no premature completion during rounds or pauses.
- [x] 3.6 Route scenario failures, cancellation and interrupted-run startup through atomic non-success completion. Exercise all terminal paths including inline failures, Stop races and repeated restart. Verify cleanup, no partial document and one history entry.

## 4. Server integration

- [x] 4.1 Implement authorized board and card projections and cursor-paged task history. Verify stable ordering under concurrent insertion, scope isolation, disabled boards and bounded query counts.
- [x] 4.2 Wire versioned workflow actions to the store and runtime. Test typed admission responses, worker IDs, strict validation, request replay after lost responses, session access, stale targets and legacy version handling.
- [x] 4.3 Enable the capability only on complete implementations and extend the deterministic fixture for outcome and context checks. Verify advertised dependencies and ordinary operation on unsupported connections.
- [x] 4.4 Run `just py-lint`, `just py-test`, `just api-lint` and `just conformance-py` with the applicable group, link, approval, Ideas, Review and Debate profiles. Check new cases executed and record any missing fixture coverage.

## 5. Board interfaces

- [x] 5.1 Run `just web-gen`, adopt generated types and version-aware requests and pass `just web-gen-check`. Test legacy server fallback, stable retry keys and actionable retired-version errors.
- [x] 5.2 Render active workers, parallel counts, roster detail and zero-worker warnings on full and compact boards. Test renamed columns, repeat starts, one group counted once, historical taker distinction and no stalled warning outside In progress.
- [x] 5.3 Implement shared Finish dialog with explicit target selection, required text, primary-left Finish and neutral-right Cancel. Test keyboard focus, dismissal, whitespace validation, preserved text on conflicts and duplicate click protection.
- [x] 5.4 Add expandable newest-first Results with attribution, outcome, summary, document and conversation links. Test pagination, unavailable sources, loading, empty and retry states, cache refresh and independent linked-session and run history access.
- [x] 5.5 Document the workflow and run `just web-lint`, `just web-test` and relevant `just web-shots`. Inspect narrow and desktop layouts for long summaries, group rosters and accessible controls.

## 6. Integrated verification

- [x] 6.1 Add and run relevant `just web-e2e` flows for manual Finish, reopen, group launch, Take into chat, explicit agent finish, stalled recovery by new work and retained results after reload. Check both boards agree after concurrent changes.
- [x] 6.2 Run `just docs-memory`, `just docs-memory-check`, `git diff --check` and `openspec validate task-result-history --strict`. Confirm no unrelated generated output or separate attempt resource was introduced.
