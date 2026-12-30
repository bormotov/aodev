# Tasks

## 1. Contract and conformance

- [x] 1.1 Add task-run-skill negotiation and listProjectBoardRunSkills with agent and ordered role selectors, scoped summary responses and examples. Document choices and errors in API conventions and verify schema references.
- [x] 1.2 Separate the strict v2 Run input from v1. Add optional skill_ref for ordinary single-agent runs, unavailable-choice errors and paired receipt, run history and result fields. Regenerate system information and run `just api-lint` with valid and invalid examples.
- [x] 1.3 Add capability-gated HTTP-only tests for effective choices, exclusions, invalid combinations, stale references, access boundaries and unchanged v1 behavior. Verify fixture role grants and disabled cases actually exercise the requested paths.
- [x] 1.4 Cover literal first messages, plain runs, receipt replay after detachment, changed-input conflicts and launch-to-result attribution through public HTTP. Check rejected requests leave no board or session side effects.

## 2. Launch identity and persistence

- [x] 2.1 Extend launch input, receipt and history models with requested reference and captured name. Test strict type and membership eligibility, absent selections, changed replay input and compatibility with old request fingerprints.
- [x] 2.2 Implement shared opening-message formatting from the admitted brief. Test exact whitespace, special characters, ambiguous names, literal slash commands and mentions, blank-description rejection and unchanged plain prompts.
- [x] 2.3 Persist the request with the SQLite launch and project it into corresponding results. Run parity tests on file-backed and in-memory SQLite for concurrent launches finishing out of order, failures, cancellation, unrelated workers, renamed Skills and deleted sessions.
- [x] 2.4 Implement the ordered session SQLite upgrade and update docs/storage-migrations.md. Run `uv run pytest py/packages/store/tests` for fresh creation, populated upgrade, old receipt replay, backup integrity, reopen, migration retry and newer-schema refusal.

## 3. Effective choices and server admission

- [x] 3.1 Share effective attachment resolution between prospective membership lookup and fresh Run validation. Compare with actual turn availability for direct attachments, inherited and session roles, exclusions, scopes, unavailable definitions and same-name choices.
- [x] 3.2 Regenerate server models and expose the authenticated choices read and v2 Run support. Test stale selection, malformed input, blocked cards, retry ordering and concurrent launch IDs. Verify no temporary chat or silent fallback occurs.
- [x] 3.3 Verify the delivered first turn matches the stored message and keeps existing history and relation context. Test no forced load or grants, switching Skills later, ordinary compaction and restart, group and scenario regressions and unchanged Take into chat.

## 4. Shared WebUI

- [x] 4.1 Run `just web-gen` and wire the generated client with capability and roster checks. Test older servers, delayed responses, role changes, failed choices reads and transitions between single, group and scenario forms.
- [x] 4.2 Add a searchable, accessible optional picker to the shared Run dialog. Test None, disambiguation, description display, invalidated selections, deliberate clearing, unchanged retries and reset on a new launch in both views.
- [x] 4.3 Show the captured requested Skill in run and result history with reference disclosure. Test absent metadata and several launches with differing requests on the same card. Update docs/web-ui.md.
- [x] 4.4 Add browser flows from both boards through opening message and history. Run relevant `just web-e2e` cases and inspect `just web-shots` for narrow and wide layouts, keyboard focus and long labels.

## 5. Integration checks

- [x] 5.1 Run `just api-lint`, `just py-lint`, `just py-test` and `just conformance-py`. Confirm enabled Skill, session-role and board profiles exercise the new HTTP cases without unintended skips.
- [x] 5.2 Run `just web-lint`, `just web-test`, `just web-gen-check`, `just docs-memory` and `just docs-memory-check`. Check the final diff and run `openspec validate task-run-skill --strict`.
