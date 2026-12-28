# Tasks

## 1. Contract and conformance

- [x] 1.1 Extend api/openapi.yaml and relevant schemas for project-board-session-summaries, its dependency, enriched board, card and history responses and unavailable entries. Update api/CONVENTIONS.md, verify example payloads, regenerate with `uv run --package aodev-devtools aodev-devtools api gen-system-info` and pass `just api-lint`.
- [x] 1.2 Add HTTP-only tests for zero and multiple launches, priority and ties, complete history, rename, waiting and completion. Run against the legacy fixture and verify existing run checks still execute without summaries.
- [x] 1.3 Add conformance cases for deleted and moved sessions, wrong projects and disabled boards. Document a capable fixture and verify these cases execute in 2.3.

## 2. Python reads

- [x] 2.1 Add projection types and batched board reads to the core interfaces and both stores. Test count, deduplication, priority, ties and parity across SQLite reopen. Check query counts with multiple cards.
- [x] 2.2 Serialize optional summaries and current history metadata, respecting project and session authorization. Test inaccessible sessions, no stale metadata after moves, activity transitions and capability dependencies.
- [x] 2.3 Enable the capability and run `just py-lint`, `just py-test`, `just api-lint` and `just conformance-py` with relevant profiles. Verify new HTTP cases pass on the supporting fixture and legacy board operations still pass.

## 3. Project navigation and tabs

- [x] 3.1 Regenerate with `just web-gen`, use generated response types and verify `just web-gen-check` plus client tests with and without summaries.
- [x] 3.2 Add project tab and detail routes, project header, settings menu, capability checks and scoped tab memory. Test reload, deep links, unavailable preferences, inaccessible projects, workspace changes and unchanged editor and landing routes.
- [x] 3.3 Separate sidebar name, disclosure and Board link. Test independent activation, empty projects, settings, New chat, disabled board visibility and mobile drawer dismissal.
- [x] 3.4 Implement project Sessions with names, activity, message counts, pagination, creation and row actions. Test multiple memberships, sidebar independence, moves, loading, retry and empty states.
- [x] 3.5 Reuse OpenSpecTab with project navigation and optional chat submission. Test artifact and archive reads, manual refresh, Back and hidden chat actions. Verify the original session tab still submits actions and updates live.
- [x] 3.6 Document the project entry points and test navigation in a browser with all three tabs and with Sessions alone.

## 4. Board and shared launch

- [x] 4.1 Add local Material Symbols SVGs and license information, replace both settings pencils and verify accessible names, visual consistency and offline rendering.
- [x] 4.2 Implement the full three-column Board with counts, sticky headers, create, rename, Take, Finish and type controls. Test allowed transitions, failed writes, empty columns and compact panel preservation.
- [x] 4.3 Add inline text expansion, project card copying and focus, and the full-board link from the panel. Test both link scopes after column changes and verify no card viewer dialog opens.
- [x] 4.4 Render up to three linked icons, activity, titles, overflow and complete history with results. Test unavailable sessions, zero to five links, legacy capabilities and no eager per-card reads.
- [x] 4.5 Implement visible refresh and cache invalidation. Use timer and request tests for entry, focus, successful mutations, expanded history, hidden tabs and revoked access.
- [x] 4.6 Extract one modal Run form for both boards. Verify empty project defaults, chat memberships and roles, eligible agents, scenario constraints, saved inputs and reset between invocations.
- [x] 4.7 Wire confirmation and cancellation to both views. Test Escape, focus restoration, duplicate prevention, retry, stale type recovery and navigation to the returned session. Document the launch workflow and session indicators.

## 5. Integrated verification

- [x] 5.1 Add and run relevant `just web-e2e` scenarios from a project without chats through launch, return, linked session and panel launch. Verify the same dialog works from both entry points and the pending roster never leaks.
- [x] 5.2 Run `just web-shots` for affected views and inspect desktop and narrow layouts, long OpenSpec artifacts, compact panel, overflow, icon contrast, keyboard focus and dialog scrolling.
- [x] 5.3 Run `just web-lint`, `just web-test`, `just web-gen-check`, `just docs-memory` and `just docs-memory-check`. Verify `openspec validate project-workspace --strict` and `git diff --check` pass.
