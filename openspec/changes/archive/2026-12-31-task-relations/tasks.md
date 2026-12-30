# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Define task-relations prerequisites, optional relation and blocker projections on all relevant board and card reads, IDs, origin visibility, v2 admission problems and complete cycle diagnostics in OpenAPI, schemas, examples and API conventions. Validate references and examples with `just api-lint` after regenerating system information.
- [x] 1.2 Specify relation previews, pending recovery, exact approval answers, conflict diagnostics and resolution events. Check strict inputs and compatibility against ordinary card edit and generic approval fixtures.
- [x] 1.3 Extend deterministic turn fixtures and capability-gated HTTP-only tests for relation creation, result provenance, inspection, approval retries, denied removal, cycle paths, all blocked starts and event counts. Verify the profile discovers these cases and skips unsupported servers.

## 2. Domain and persistence

- [x] 2.1 Implement typed relations, inverse projections, reason validation, canonical uniqueness and cycle path reconstruction. Test mixed kinds, reverse duplicates, self-links, multiple paths and cross-board isolation.
- [x] 2.2 Add store-neutral operations and both in-memory and SQLite persistence with indexes, immutable origin attribution, one-use reviews and relation-aware receipts. Run shared store cases for atomic creation, duplicates, removal, retries, chat moves or deletion and board suspension.
- [x] 2.3 Upgrade the session database using the repository migration workflow and update docs/storage-migrations.md. Run `uv run pytest py/packages/store/tests` covering populated upgrades, empty links on old data, backup preservation, failure and retry, fresh open, reopen and newer-schema rejection.
- [x] 2.4 Resolve source worker links in the terminal transaction. Test parallel workers finishing in reverse order, failure, cancellation, prior unlink, foreign references, repeated completion and immutable result history.
- [x] 2.5 Serialize dependency checks with graph writes and fresh admissions. Test opposite and disjoint concurrent edges, prerequisite reopen racing a start, receipt replay, no partial effects and exactly one board event per effective mutation.

## 3. Runtime, tools and review

- [x] 3.1 Regenerate server models and implement scoped board reads and errors. Test v2 Take, Take into chat and every Run family plus agent Take against multiple blockers, renamed columns, stalled cards, reopened work, continued Finish and retired v1 routes.
- [x] 3.2 Extend project_board_add and project_board_inspect and register project_board_link and project_board_unlink. Test strict schemas, creation direction, ready and column filters, exact result lookup, preserved worker paging, tool eligibility and direct execution bypass attempts.
- [x] 3.3 Implement persisted one-use relation reviews and commit-time revalidation. Test denial, generic or reused approval, chat and ask_user responses, wrong preview or user, competing reviews, stale edits, cycle formation, reconnect, interruption and decision replay.
- [x] 3.4 Capture direct references on start and expose them to agents. Verify related summaries and transcripts stay unloaded, explicit lookups work and own-result history, literal prompts and existing attachments are unchanged.
- [x] 3.5 Update packaged board Skills and tool documentation for all three directions and inverses, source selectors, short reasons, parallelism and join explanations, summary recording, approval and selective reads. Verify packaged Skill discovery and guidance tests. Keep upstream OpenSpec Skills untouched.

## 4. Project and Session views

- [x] 4.1 Regenerate WebUI types with `just web-gen` and wire capability-gated reads and approval events. Test old-server fallback and `just web-gen-check`.
- [x] 4.2 Share stable partitioning, lock indicators, blocker links and start controls across boards. Test multiple blockers, wrapping, live reorder, stale admission errors and unaffected Finish controls.
- [x] 4.3 Add expandable Links groups and per-result produced tasks with scoped navigation. Test inverse labels, states, reasons, separate result origins, keyboard access and Back in each view.
- [x] 4.4 Render the exact inline review with approval first and cancellation last. Test pending recovery, disabled duplicate decisions, stale or denied outcomes and ordinary edit review regression.
- [x] 4.5 Update WebUI reference and browser fixtures. Exercise link creation through a session, approval, blocked attempts, prerequisite completion and navigation with `just web-e2e`. Review wide and narrow captures from `just web-shots`.

## 5. Integrated verification

- [x] 5.1 Run `just api-lint`, `just py-lint`, `just py-test` and `just conformance-py`. Confirm task-relations cases actually execute under the enabled profile and exercise public HTTP only.
- [x] 5.2 Run `just web-lint`, `just web-test`, `just web-gen-check`, `just docs-memory` and `just docs-memory-check`. Check the final diff and run `openspec validate task-relations --strict`.
