# Tasks

## 1. Contract and HTTP conformance

- [x] 1.1 Extend api/openapi.yaml, shared schemas and api/CONVENTIONS.md with task-session-links, additive session and card summaries, complete paginated link reads and the authorized legacy card resolver. Validate examples for multiple origins, detached sessions and unavailable targets against the schemas.
- [x] 1.2 Specify strict Take into chat input, literal text, normal recipients, Turn response, replay, membership and busy Problems. Regenerate system information with `uv run --package aodev-devtools aodev-devtools api gen-system-info` and pass `just api-lint`.
- [x] 1.3 Add HTTP-only tests for all four origins, distinct pairs, event order and pagination, A to B to No project, owner lookup, session titles and launch-only compatibility. Check capability gating on a legacy fixture.
- [x] 1.4 Add HTTP tests for slash-prefixed text, mentions, missing description, grouped recipients, all columns, rejected operations, deliberate repeats and lost-response retries. Document fixtures and verify execution on the capable server in 3.5.

## 2. Storage and migration

- [x] 2.1 Define store-independent identity, association, event, title eligibility and receipt contracts. Exercise both stores with injected allocator collisions across projects and verify no overwrite or reuse.
- [x] 2.2 Implement canonical card uniqueness in both stores and the ordered SQLite upgrade. Test synthetic duplicate local IDs with dependent runs, reviews, results and creation retries. Verify old qualified routes, ambiguous bare ID rejection, database constraints and unchanged noncolliding IDs.
- [x] 2.3 Add link, event, title eligibility and admission receipt persistence. Backfill run associations and input references from populated prior databases including moved and deleted chats. Check fresh creation, multi-version upgrade, preserved titles, restart and no duplicate backfill.
- [x] 2.4 Implement atomic pair/event writes, distinct endpoint queries in both directions and batched summaries. Test races, first-title claims, explicit clears, retries, moves, detachment, deletion, disable and re-enable, and bounded query counts.
- [x] 2.5 Document backfill assumptions, verified backup and rollback in docs/storage-migrations.md. Run `uv run pytest py/packages/store/tests` including existing backup, failed upgrade retry, foreign key checks and refusal of newer versions.

## 3. Runtime, tools and server

- [x] 3.1 Integrate links and titles into regular, group and scenario Run admission. Verify unchanged launch input, independent run history, message reference and idempotent replay with a renamed card.
- [x] 3.2 Bind agent add and take to the invoking session and source call, return scoped session references in board tool results and update bundled Skills. Test creation followed by take, multiple tasks per chat, retries, packaged guidance and no implicit transcript disclosure.
- [x] 3.3 Implement literal Take into chat as one authenticated admission with a durable response receipt. Test failure rollback, concurrent take and move, active review invalidation on actual take, preserved existing taker, post-admission inference failure and no duplicate board events.
- [x] 3.4 Implement both complete reads, summary fields and owner resolution. Test cross-project and projectless round trips, legacy aliases, authorization, disabled boards and unchanged run-only response fields.
- [x] 3.5 Advertise the capability with supported dependencies and wire deterministic fixtures. Run `just py-lint`, `just py-test`, `just api-lint` and `just conformance-py` with affected profiles. Check new cases executed without unintended skips.

## 4. Navigation and chat

- [x] 4.1 Run `just web-gen`, consume generated types and pass `just web-gen-check`. Test capability absence and legacy preview fallback without requests to new endpoints.
- [x] 4.2 Link the project chip and add task type icons, accessible hints and +N before the panel toggle. Test zero, one and many tasks, same-project panel focus, keyboard and touch overflow and projectless access.
- [x] 4.3 Preserve owner in new card addresses and resolve existing panel URLs after moves. Verify full-board focus, Back, reload, old qualified URLs, unknown targets and no redirection to a same-named project.
- [x] 4.4 Add the Sessions Tasks column and distinct Linked sessions views in both boards with origin labels and unchanged launch results. Test multi-origin deduplication, paginated overflow, empty cells, unavailable links and refresh after moves.
- [x] 4.5 Add leftmost Take into chat icon to compact rows and details. Test literal direct submission, draft and attachment preservation, pending state, retry identity, normal response rendering and absence from the full board.
- [x] 4.6 Document link behavior and run `just web-lint`, `just web-test` and relevant `just web-shots`. Inspect narrow and desktop headers, action order, task cells, overflow and long labels.

## 5. Integrated checks

- [x] 5.1 Add and run relevant `just web-e2e` scenarios for creation, agent take, Run and Take into chat. Navigate both ways before and after moving to B and detaching, including fresh browser links. Verify names, executor, origin history and unchanged composer.
- [x] 5.2 Run `just docs-memory`, `just docs-memory-check`, `git diff --check` and `openspec validate task-session-links --strict` after integration.
