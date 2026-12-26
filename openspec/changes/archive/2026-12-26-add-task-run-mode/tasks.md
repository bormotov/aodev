# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Use the API contract change workflow to define project-board-runs, task_type on cards, strict creation and PATCH schemas, run POST and history GET, examples, errors and retry semantics. Regenerate affected artifacts and pass `just api-lint`.
- [x] 1.2 Extend HTTP-only project conformance tests for default type, type edits, rejection of an explicit run mode, creation replay, access, blank descriptions, invalid types and membership, launch replay, concurrent sessions, exact first message and history. Verify capability-based skips on a board-only server.
- [x] 1.3 Cover board.updated delivery and absence of duplicate events in session panel conformance. Verify normal board operations still work without new fields.

## 2. Domain and persistence

- [x] 2.1 Extend core Kanban models and store interfaces with task types, validated launch inputs and history references. Test the default type, valid counts and unchanged workflow in test_kanban.py.
- [x] 2.2 Use the database migration workflow to add current and original task types and run history. Update docs/storage-migrations.md and test upgrade of populated and disabled boards, restart and preserved creation retries.
- [x] 2.3 Implement card PATCH and history reads in SQLite. Test scope, event counts, ordering, deleted chat availability and project cleanup in test_kanban_storage.py.
- [x] 2.4 Share session creation and single/group admission persistence within the launch transaction. Test rollback, concurrent type changes, repeated launch IDs and a second launch during an active turn.

## 3. Server and runtime

- [x] 3.1 Wire capability discovery, card routes and viewer authorization. Test strict inputs, wrong projects, disabled boards, nonhuman denial and absence of a run tool in test_kanban_tools.py and route tests.
- [x] 3.2 Resolve launch behavior by task type in server code and reuse session validation and turn dispatch. Verify all four types start regular chats with one membership and groups with two to four. Test literal description, fresh memberships, group delivery, post-commit dispatch, interrupted turns and inference failure with retained history.
- [x] 3.3 Document access, retries and session links in docs/server-resources.md. Run `just py-lint`, `just py-test` and the conformance workflow with `just conformance-py` and affected profiles. Verify the new cases execute.

## 4. Board UI

- [x] 4.1 Regenerate the WebUI client with `just web-gen`. Extend BoardForms, BoardCardContent and useProjectBoard with type at creation, type editing and capability gating without a mode selector. Test creation retries and legacy payloads in BoardTab tests.
- [ ] 4.2 Share NewChat's participant picker with Run. Test current-session initialization, repeated agents, additions, removal, zero and five agents, transitions between one and multiple participants, preserved selections on type change, cancellation, reopening and blocked empty descriptions.
- [ ] 4.3 Connect launch confirmation, retry, stale type feedback, history refresh and navigation. Extend project-board.spec.ts to open both session links after changing the type and launching with a different roster during an active run and verify the original chat remains unchanged.
- [ ] 4.4 Update docs/ui-guidelines.md and docs/web-ui.md. Check keyboard and narrow layouts, run `just web-lint`, `just web-test`, `just web-gen-check` and relevant `just web-e2e` cases. Refresh indexed docs with `just docs-memory` and pass `just docs-memory-check`.
