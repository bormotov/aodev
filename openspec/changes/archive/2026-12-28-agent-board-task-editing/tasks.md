# Tasks

## 1. Approval contract and HTTP checks

- [x] 1.1 Define project-board-edit-approval, preview and answer fields, edit outcomes, history operation, access rules, errors and stream examples in api/openapi.yaml, shared schemas and api/CONVENTIONS.md. Regenerate system information with `uv run --package aodev-devtools aodev-devtools api gen-system-info` and pass `just api-lint`.
- [x] 1.2 Add capability-gated HTTP-only tests for typed add, pending previews, reconnect, exact acceptance, denial, cancellation, retry, history and ordinary approval compatibility. Check collection and legacy skips on the pre-change fixture.
- [x] 1.3 Add competing-session and direct-write HTTP cases with deterministic fixture instructions. Assert one winner, stale loser, one board event where supported and unchanged data after unauthorized answers. Run these cases on the supporting profile in 4.4.

## 2. Core and storage

- [x] 2.1 Define typed partial edits, immutable previews, receipts and storage protocols. Test omission, explicit null, nonblank rules, unknown fields, unsupported types, no-ops and stable unified diffs including whitespace, Unicode and multiline changes.
- [x] 2.2 Implement in-memory revision checks, review lifecycle and immutable creation inputs. Test disjoint concurrent proposals, change then revert, independent cards and original creation replay after edits.
- [x] 2.3 Migrate the session database with verified original-version backup and update docs/storage-migrations.md. Test populated prior schemas, fresh databases, reopen, retry with existing backup, nullable backfill and rejection of newer schemas.
- [x] 2.4 Implement transactional SQLite admission, approval, receipt, history and invalidation on all card writers. Test competing connections, atomic rollback, no duplicate events, session deletion and parity via `uv run pytest py/packages/store/tests`.

## 3. Agent tools and bundled Skills

- [x] 3.1 Extend project_board_add with eligible task types. Test omitted and explicit defaults, supported scenarios, invalid inputs and changed-type retry conflict.
- [x] 3.2 Register project_board_update only for eligible interactive turns and prepare project-bound proposals before authorization. Test edits in each column, invalid targets, absent handlers, direct invocation, forged confirmation and no change before explicit approval.
- [x] 3.3 Add editing-project-board-card, register it in BOARD_GUIDES and revise working-with-project-board and adding-project-board-card. Verify packaged Skill discovery and guidance for a short reason in the user's language, minimal edits, denial and stale rereads.

## 4. Approval runtime and API

- [x] 4.1 Integrate mandatory one-use review into single and group chat paths. Test that existing grants, reusable decisions, ask_user replies, chat assent and noninteractive contexts cannot authorize edits.
- [x] 4.2 Implement authenticated exact-preview decisions and terminal history, including preview ID validation, cursor paging and access checks. Verify wrong users, sessions, preview IDs, duplicate and conflicting answers, expired requests and ordinary approval regression tests.
- [x] 4.3 Publish persisted previews and resolution events, wake competing waiters after commit and consume receipts without invoking a second write. Test cancellation races, disconnects, restart, access loss, stale notifications and stable prior launch inputs.
- [x] 4.4 Wire the capability and deterministic conformance backend, document supported profiles and run `just py-lint`, `just py-test`, `just api-lint` and `just conformance-py`. Verify the new approval, board and group cases execute on capable fixtures.

## 5. Inline chat review

- [x] 5.1 Regenerate with `just web-gen` and consume generated types for pending, streamed and historical reviews. Pass `just web-gen-check` and test old servers, reconnect deduplication and incomplete previews.
- [x] 5.2 Render literal unified diffs, participant, project, card and reason with FormActions. Test primary Apply changes on the left, neutral Reject on the right, matching keyboard order, no reusable option and no acceptance from composer input.
- [x] 5.3 Implement independent pending and terminal states with retry reconciliation. Test group attribution, stale feedback, saved transcript order after reload, preserved draft and unchanged ordinary approvals.
- [x] 5.4 Document the chat review flow and add browser coverage for approval, denial and invalidation from a second session. Run `just web-lint`, `just web-test`, relevant `just web-e2e` and `just web-shots`. Inspect desktop and narrow layouts with long diffs.

## 6. Integration checks

- [x] 6.1 Verify an agent can create a typed card, obtain approval to add a missing description, then launch from the existing board. Check one mutation, unchanged historical launches and no editing controls added to either board.
- [x] 6.2 Run `just docs-memory`, `just docs-memory-check`, `git diff --check` and `openspec validate agent-board-task-editing --strict` after integration.
