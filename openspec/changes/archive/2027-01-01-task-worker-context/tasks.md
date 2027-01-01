# Tasks

## 1. Assignment identity and safe agent Take

- [x] 1.1 Define shared membership matching for ordinary Run, group Run, Take into chat and agent Take. Test distinct sessions, two memberships of the same agent, non-recipient peers, manual human work, missing identity and controlled scenarios.
- [x] 1.2 Implement scoped live assignment reads in the in-memory and SQLite stores. Verify card IDs, current column roles and labels, actor and roster, access loss, moved sessions and visibility after process restart. Keep terminal lookup bound to the original input.
- [x] 1.3 Reuse a matching ordinary worker atomically on a fresh agent Take, preserving its admission snapshot and origin. Run both-store tests for no extra worker, take link, board event, revision change, invalidated review or new dependency check on reuse.
- [x] 1.4 Persist original reuse outcomes in existing receipts with legacy defaults. Test concurrent Takes, concurrent Finish, retry after Finish and reopen, changed-input conflicts, several matches, controlled workers and fresh admission after completion. Verify explicit human and parallel starts remain independent.

## 2. Agent context and guidance

- [x] 2.1 Add current assignment metadata and actionable instructions to model requests alongside the existing quoted brief. Capture prompts on Run, agent Take, Take into chat, later turns, compacted sessions and resumed tool loops. Verify separate live and frozen fields and no duplicated history.
- [x] 2.2 Enrich project_board_inspect and project_board_take results with assignment, Finish eligibility and reuse information. Return actionable candidate data for ambiguity. Test ordinary human-initiated work, scenario restrictions, unknown workers and tool-disabled turns.
- [x] 2.3 Update tool descriptions, packaged board overview, Take and Finish Skills and docs/tool-surface.md. Check that guidance explains how to use the original IDs, avoid a redundant Take, preserve explicit completion and clarify ambiguous targets. Verify behavior without loading a board Skill.
- [x] 2.4 Add a scripted regression for a human-launched single-agent Run followed by inspect, redundant Take and a later request to finish. Assert one worker, one Run origin, one result tied to the original launch and Done. Test multiple tasks in the same chat and ensure unrelated cancellation or failure settles none of the older assignments.

## 3. Project and Session boards

- [x] 3.1 Update shared worker and taker presentation, localized labels and both card layouts. Test collapsed single-agent identity, manual fallback, distinct initiator, group counts, historical taker, stalled cards and legacy responses.
- [x] 3.2 Align expanded worker details, result attribution and Finish options. Test identical display names, time and origin disambiguation, explicit selection, stale targets, keyboard access, unavailable sessions and scenario exclusions.
- [x] 3.3 Update docs/ui-guidelines.md and docs/web-ui.md with the distinction between initiator, executor and historical taker. Exercise both views with relevant `just web-e2e` flows and inspect `just web-shots` at wide and narrow widths.

## 4. Contract-visible behavior and final checks

- [x] 4.1 Extend capability-gated HTTP-only tests using existing board tool turn fixtures. Verify repeated agent Take exposes the same worker, leaves session origins and event counts unchanged and lets an assigned agent finish the original Run. Check a different session still starts separate work.
- [x] 4.2 Run `just py-lint`, `just py-test`, `just api-lint` and `just conformance-py`. Confirm the relevant board profiles execute the new cases, including unchanged dependency, result and artifact behavior.
- [x] 4.3 Run `just web-lint`, `just web-test`, `just web-gen-check`, `just docs-memory` and `just docs-memory-check`. Verify the scoped diff and `openspec validate task-worker-context --strict` without modifying unrelated work.
