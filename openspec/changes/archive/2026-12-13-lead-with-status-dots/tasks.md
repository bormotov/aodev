# Tasks

## 1. Chat composer

- [x] 1.1 Move the auto-scroll dot before the backend menu in `Chat.tsx` and adjust `style.css` to leave spacing after the dot. Extend the existing Chat auto-scroll and backend selector coverage to verify dot order, enabled and paused labels, and the selector's accessible name with the session default and an explicit backend.

## 2. System tabs

- [x] 2.1 Move the configuration change dot before the tab label in `System.tsx` and update its spacing in `style.css`. Extend the existing System pending and override checks to verify the leading dot and accessible status, including on an inactive tab, and confirm that unmarked tabs remain dot-free.

## 3. Session sidebar

- [x] 3.1 Move the running-turn dot in `Sessions.tsx` from the end of the metadata to before the session title and remove its old separator. Extend `Sessions.test.tsx` to check position and accessible running status for active sessions, including nested rows and untitled sessions. Verify that waiting and idle sessions suppress the dot and that a running dot returns when waiting ends and the turn continues.
- [x] 3.2 Verify independently that the red dot leads each sidebar alert for a failed project list read, session list read, or pending-plan check. Use the existing failure and retry coverage to check that each alert keeps its own text and Retry action, and that recovery clears only the corresponding dot. Check first-line alignment when the message wraps in the narrow sidebar drawer.

## 4. WebUI verification

- [x] 4.1 Confirm that the connection dot leads the System navigation link, the enabled or disabled dot leads each applicable System backend list item, and the check dot leads the backend readiness status text.
- [x] 4.2 Confirm that the status dot leads each integration list item and that the active or archived dot leads each agent list item.
- [x] 4.3 Run `just web-test` and verify the surfaces above on wide and narrow viewports. Check the composer with the optional new-session control, the marked System tabs, and a nested session row with a long title.
