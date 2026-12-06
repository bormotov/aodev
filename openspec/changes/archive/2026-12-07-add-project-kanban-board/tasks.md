# Tasks

Each group is a separate implementation handoff. Accept group 1 with package tests, group 2 against the implemented store and HTTP server, and group 3 against the published contract.

## 1. Core and durable storage

- [x] 1.1 Define board, column, card and taker types, the async board protocol and the two forward transitions in core. Add domain tests for valid moves, rejected moves, blank titles or labels and a renamed column retaining its role.
- [x] 1.2 Add project-owned storage and a backed-up migration in the project/session database. Extend storage tests to migrate pre-board projects, enable a directoryless project, reopen the database and verify original projects and sessions.
- [x] 1.3 Implement board snapshots, rename, card reads, create, take and finish. Verify stable IDs, creation retries, different cards with the same title, taker attribution, completion by another actor and isolation between projects in store tests.
- [x] 1.4 Cover disable/re-enable across restart, failed access while disabled and cleanup on successful project deletion. Document migration and rollback alongside existing schema notes. Accept with `uv run pytest py/packages/core/tests py/packages/store/tests`.

## 2. API, agent tools and Skills

- [x] 2.1 Define the capability, project switch, board/card schemas, operations, errors and examples in the v1 contract. Add capability-gated HTTP-only conformance cases beside the project lifecycle tests before implementing handlers. Regenerate contract-derived artifacts and verify with `just api-lint` and `just web-gen-check`.
- [x] 2.2 Connect authenticated routes to group 1 and expose the capability on supporting profiles. Verify status codes and response schemas for the full workflow, unauthenticated access, wrong workspace/project, disabled boards, invalid moves and retried creation through HTTP.
- [x] 2.3 Register inspect/add/take/finish tools in eligible project turns. Test stored project binding, actor attribution, rejection of a sibling card and disablement between registration and execution. Verify projectless and tool-disabled turns omit these tools.
- [x] 2.4 Ship the general guide and three action Skills through existing on-demand resolution. Use a runtime test to load the guides without saved attachments, rename a column and verify that the general guide's referenced board context agrees with the tool's valid moves.
- [x] 2.5 Document HTTP and agent usage. Run server package tests and `just conformance-py`; verify the new lifecycle cases execute against a board-capable profile and skip on a profile without the capability.

## 3. Project WebUI

- [x] 3.1 Add capability-aware enable/disable controls and board navigation to Projects. Component-test old-server fallback, default-off state and access to project settings while the board is off.
- [x] 3.2 Implement the board view and mutations with the generated client. Component-test three ordered columns, renaming, visible taker, card creation, allowed next actions and cache refresh after a mutation or access failure.
- [x] 3.3 Add copyable ID-based card links and direct-load routes. Router-test encoded IDs, fresh navigation and unavailable cards. Verify a disabled board exposes no cached card content.
- [x] 3.4 Add a browser test that enables a board, creates and takes a card, renames the column, opens its copied link, finishes the card and verifies persistence through disable/re-enable. Update project UI usage docs and accept with `just web-test`, `just web-build` and `just web-e2e`.
