# Tasks

## 1. Durable evidence of successful loads

- [x] 1.1 Carry the resolved Skill identity privately from the built-in loader through invocation, tool batches and persisted tool results. Test ID, unique name and built-in alias success plus failed, spoofed, interrupted and incomplete calls.
- [x] 1.2 Store the marker atomically with its result in both session stores. Test result replay, restart, turn and participant attribution, unchanged original bodies and absence of new fields from public messages and events.
- [x] 1.3 Implement the next ordered session migration using the database-migration workflow. Update docs/storage-migrations.md and run `uv run pytest py/packages/store/tests` for fresh and populated upgrades, checkpoint and branch preservation, backup, retry, reopen and newer-version refusal.
- [x] 1.4 Define conservative legacy recovery. Test proven stable IDs, ambiguous old names, edited content, same-name replacements and unknown ownership without rewriting historical messages.

## 2. Participant projection and turn lifecycle

- [x] 2.1 Collect committed loads from authorized history before compaction filtering. Test isolation across sessions, same-agent memberships, private peer calls and nested branches with loads before and after each fork.
- [x] 2.2 Resolve retained identities against the current effective loader catalog in CLI and server turns. Test live edits, role grants and exclusions, project moves, removal, later eligibility of the identical ID and fixed in-flight configuration.
- [x] 2.3 Project current bodies and compact result markers without duplication. Test same-turn reloads, multiple Skills, valid call/result batches, no stale bodies, preserved instruction precedence and unchanged unrelated placeholders.
- [x] 2.4 Extend test_skill_summary_order_and_deferred_loading_across_turns coverage. Keep the detached-Skill assertion and add an eligible continuation where a planning Skill loaded before a pause still supplies its stop condition on “продолжай” without another tool call.
- [x] 2.5 Check provider-facing requests across resumed approval, native retry and cold restart. Verify deterministic ordering, unchanged cache behavior for unaffected chats, complete exchanges and no automatic loading from board Run metadata.

## 3. Compaction and accounting

- [x] 3.1 Use the same eligible set for current and proposed participant projections. Test a load only before the boundary, only in the suffix, and on both sides. Verify full instructions remain once after two compactions and reopen.
- [x] 3.2 Count rendered Skill bodies and markers once in context measurements and reduction checks. Test size thresholds, irreducible contexts, authoritative provider usage, missing checkpoints and exclusion of private peer data.
- [x] 3.3 Test that summary and memory extraction exclude restored instructions and preserve original boundary IDs, coverage, transcript and per-participant checkpoints. Verify compaction failure and no-op leave loaded state intact.
- [x] 3.4 Update docs/sessions.md and relevant Skill guidance with deferred loading, identity, opt-out, retention and compaction semantics. Check examples distinguish requests from actual loads and explain legacy reload behavior.

## 4. End-to-end verification

- [x] 4.1 Exercise a scripted single-agent board session and an ordinary chat through load, pause, continue, compact and restart. Inspect captured model requests for the exact planning guidance, one copy only and no forced call or additional grant.
- [x] 4.2 Run `just py-lint` and `just py-test`. Verify the relevant core, store, runtime and provider tests run and confirm no public contract or generated client changes are needed.
- [x] 4.3 Run `just docs-memory`, `just docs-memory-check`, `git diff --check` and `openspec validate retain-loaded-skills --strict`. Review the scoped diff separately from other active work.
