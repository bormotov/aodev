# Tasks

## 1. HTTP contract and compatibility

- [x] 1.1 Extend updateSession in api/openapi.yaml and relevant schemas with nullable project_id, capability dependency, examples and 400/404/409 responses. Update api/CONVENTIONS.md, regenerate with `uv run --package aodev-devtools aodev-devtools api gen-system-info` and pass `just api-lint`.
- [x] 1.2 Split the immutable membership assertion in test_projects.py by capability. Verify legacy rejection and add HTTP cases for assignment, switching, repeated destination, omission, null, filtered pages and deletion checks. Confirm the legacy path passes on the pre-change server.
- [x] 1.3 Add HTTP tests for malformed IDs, nonexistent projects, unknown fields, busy work and mixed patch rollback. Verify Problem responses and unchanged GET results on a supporting fixture in 2.4.

## 2. Python membership changes

- [x] 2.1 Extend the core update interface and both stores with an atomic membership update. Test omitted versus null, workspace isolation, SQLite reopen, unchanged history, branches, delegation, deletion races and rollback of mixed patches.
- [x] 2.2 Wire strict merge patch validation, authorization, workspace resolution and session admission guards into the server. Test busy turns, live scenarios, same destination, assignment and detach responses including combined title and panel updates.
- [x] 2.3 Refresh project context on subsequent turns and event reads. Test Skills, directory, board and OpenSpec eligibility, replay and live subscriptions, preserved launch history and result ownership across moves.
- [x] 2.4 Advertise session-project-move with projects and document the supported fixture. Run `just py-lint`, `just py-test` and `just conformance-py` with affected profiles. Check the new HTTP cases executed without skips on a capable server.

## 3. Project rows

- [x] 3.1 Implement top-level rows, scoped disclosure state and nested session indentation. Test empty groups, No project, independent collapse, branch ordering, Older sessions, search restore and workspace switching.
- [x] 3.2 Add independent settings and disabled board controls alongside New chat. Test inert names, correct editor and chat targets, enabled, disabled and unsupported boards, and no board requests or navigation on the disabled shortcut.
- [x] 3.3 Update navigation documentation and verify desktop and drawer layouts with long names, narrow widths, keyboard focus and existing density checks. Confirm the conversation header board shortcut still works.

## 4. Session menu and end-to-end checks

- [x] 4.1 Run `just web-gen`, consume the generated updateSession request and gate Move to on capabilities. Verify `just web-gen-check` and test legacy connections send no membership patches.
- [x] 4.2 Add the nested menu and document its use. Test all project pages, marked current choice, final No project, retry, touch, keyboard, focus restoration and unchanged Rename and Delete eligibility.
- [x] 4.3 Reconcile detail, lists, project settings and subscriptions after success. Test moving an open session into a collapsed group, preserving its draft, detaching, preventing duplicate requests and recovering from busy or stale destinations.
- [x] 4.4 Add browser coverage for the full projectless to A to B to projectless sequence and reload. Run `just web-lint`, `just web-test`, relevant `just web-e2e` cases and review sidebar screenshots. Regenerate indexed documentation with `just docs-memory` and pass `just docs-memory-check`.
