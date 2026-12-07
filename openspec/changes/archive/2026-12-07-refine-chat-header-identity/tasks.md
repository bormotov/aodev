# Tasks

## 1. Header identity cleanup

- [x] 1.1 Remove the backend chip from `headerActions` in `web/src/features/chat/Chat.tsx`; verify the header renders no "Backend <id>" badge while the composer backend selector and Details still expose the backend.
- [x] 1.2 Render the agent chip as the agent label (or ID fallback) only and the project chip as the project name only, dropping the "Agent"/"Project" prefixes and setting `title="Project"` on the project name; verify by inspection and the updated Chat tests.
- [x] 1.3 Update `web/src/features/chat/Chat.test.tsx` assertions that expect "Agent Writer", "Project Renamed project", and the header backend chip, and verify `just web-test` passes.

## 2. Project board shortcut

- [x] 2.1 In `Chat.tsx`, after the project name, render a `lucide-react` board icon link when `supportsProjectBoard(connection)` and `project.data.board_enabled` are true, using `routeHref({ name: "project-board", workspaceId: project.data.workspace_id, projectId: project.data.id })` and the `ui.openNamedProjectBoard(name)` accessible label; verify the link appears only under those conditions.
- [x] 2.2 Add Chat tests covering a board-enabled project (icon link present with the expected href and accessible name) and a disabled/unsupported project (no link); verify `just web-test` passes.
- [x] 2.3 Add a small `web/src/style.css` rule for the board icon link so it aligns with the chips without changing header height, and verify with `just web-shots` (or a manual narrow/wide check).

## 3. Integration checks

- [x] 3.1 Run `just web-lint`, `just web-gen-check`, and `just web-test` and verify all pass with no generated-type drift.
- [x] 3.2 Confirm the updated header appears correctly in the deterministic review screenshots (regenerate with `just web-shots` if the conversation header is captured), and update `docs/ui-guidelines.md` only if the guidance for header actions changes.

## Workflow follow-up

- Archive the change once implementation and review requirements are satisfied.
