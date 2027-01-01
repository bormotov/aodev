# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Specify task-artifact-references prerequisites, reusable OpenSpecReference-based input and output projections, availability states and listProjectBoardOpenSpecTasks with exact change scope, roles and result IDs. Document examples, errors and compatibility in API conventions. Validate schemas with `just api-lint` after updating system information.
- [x] 1.2 Extend approval and SSE schemas for a mutually exclusive artifact preview and resolution. Check strict answer inputs, preview recovery and existing generic, card and relation fixtures. Verify human creation and Finish request schemas remain unchanged.
- [x] 1.3 Add deterministic agent-turn and project fixtures and gated HTTP-only conformance cases for create, attach, inspect, take, finish, duplicate retries, detach review and reverse navigation. Verify enabled cases exercise real tool calls and unsupported profiles skip the feature.
- [x] 1.4 Cover archive moves, reused names, ambiguous or missing targets, exact section and delta selectors, access isolation, disabled features and event counts through public HTTP. Verify both directions agree and no management endpoint bypasses review.

## 2. Domain and persistence

- [x] 2.1 Define typed input and output associations and store-neutral operations. Test selector validation, optional nonblank reasons, same-project ownership, origin filtering, duplicate and distinct owner identities and immutable result membership.
- [x] 2.2 Add owner and change indexes and guarded operations to both session stores. Run shared cases for atomic creation with task relations, exact worker completion, reversed concurrent finishes, independent owners, rollback, unchanged summaries and no extra board events.
- [x] 2.3 Preserve creation, Finish and tool-call replay semantics across archive moves and removal. Test identical replies, legacy empty inputs, changed-payload conflicts, concurrent duplicates and prevention of link resurrection.
- [x] 2.4 Implement the ordered session SQLite migration and update docs/storage-migrations.md. Run `uv run pytest py/packages/store/tests` on fresh and populated databases covering preserved snapshots, pending approvals, backup integrity, failed upgrade retry, reopen and newer-version refusal.

## 3. OpenSpec resolution and board reads

- [x] 3.1 Reuse the authorized OpenSpec reader for fresh target checks and capture occurrence evidence. Test current and archived references, missing files, invalid sections, skipped specs, CLI unavailability and filesystem containment.
- [x] 3.2 Implement grouped reconciliation on observed changes and on access, including external archival before restart or name reuse. Test pre-existing unlinked archives, multiple links to one change, two moves between observations, conflicting dates, same-day ambiguity and fixed archived destinations.
- [x] 3.3 Commit moves conditionally across card and result owners. Test concurrent detach and replacement, one event per effective batch, no event loops, recovery from temporary failures and a side-effect-free OpenSpec resolver.
- [x] 3.4 Regenerate server models and implement board, card, result and reverse reads. Test distinct roles and result IDs, deduplication across selectors, current status, archive isolation, hidden origins and independent availability of Board and OpenSpec.

## 4. Agent tools, context and approvals

- [x] 4.1 Extend project_board_add, project_board_finish and project_board_inspect and register project_board_attach. Verify strict tool schemas, permissions, atomic invalid batches, precise worker attribution, retry behavior and absence of historical output mutations.
- [x] 4.2 Register project_board_detach only with exact one-use review. Persist and recover previews and terminal decisions. Test legitimate acceptance, denial, interruption, stale archive or replacement, missing approval handler, wrong actor, reusable grants, chat responses and duplicate answers.
- [x] 4.3 Capture input and prior output references for agent Take and other supported admissions. Test worker snapshot paging, group starts, Take into chat, task-run-skill first messages, no Markdown injection and live inspection after reconciliation.
- [x] 4.4 Update bundled board Skills and docs/tool-surface.md for input and output ownership, selectors, reasons, unresolved targets and approvals. Verify Skill discovery and examples against tool schemas. Keep upstream OpenSpec Skills untouched.

## 5. Project and Session views

- [x] 5.1 Run `just web-gen` and wire generated types, capability checks, reverse queries and cache invalidation. Test board.updated, openspec.updated, refresh, project switches, stale responses, disabled features and older servers.
- [x] 5.2 Add grouped expandable Artifacts and per-result outputs to both board views. Test document icons, archive and unavailable states, exact routes, section headings, keyboard access and unchanged manual creation and Finish forms.
- [x] 5.3 Add collapsible linked tasks to current and archived OpenSpec details in both contexts. Test role aggregation, live status, correct card destination, Back and no session creation or unintended turn.
- [x] 5.4 Render inline artifact removal review with approval first and cancellation last. Test target details, broken input removal, pending recovery, stale decisions and regression coverage for existing review types.
- [x] 5.5 Update WebUI documentation, browser tests and visual fixtures. Run relevant `just web-e2e` flows in both directions including archived targets and review. Inspect `just web-shots` at wide and narrow widths.

## 6. Integrated verification

- [x] 6.1 Run `just api-lint`, `just py-lint`, `just py-test` and `just conformance-py`. Confirm the combined Board, approval and OpenSpec profile runs the new cases without unintended skips.
- [x] 6.2 Run `just web-lint`, `just web-test`, `just web-gen-check`, `just docs-memory` and `just docs-memory-check`. Check the final diff and run `openspec validate task-artifact-references --strict`.
