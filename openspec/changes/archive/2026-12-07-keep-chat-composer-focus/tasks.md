# Tasks

## 1. Focus route destinations before paint

- [x] 1.1 Change the route focus effect in `web/src/app/Page.tsx` to a layout effect so the `[data-autofocus]` target or page title is focused during the commit, before the destination is painted; update its doc comment. Add a `Page.test.tsx` case that renders the page inside `flushSync` and asserts the marked autofocus target is already focused before passive effects run. Verify with `just web-test`.
- [x] 1.2 Extend `web/e2e/chat.spec.ts` with a session-entry case that opens a session route, types a printable character without clicking the composer, and asserts the character appears in the input. Verify with `just web-build && just web-e2e`.

## 2. Restore composer focus after a turn

- [x] 2.1 In `web/src/features/chat/Chat.tsx`, derive whether the composer is editable from `turnId` and `sending` and focus the textarea when it transitions from disabled to enabled, but only when the active element is the document body or the composer itself. Verify with `Chat.test.tsx` covering both the restored-focus case and the does-not-steal-focus case.
- [x] 2.2 Extend `web/e2e/chat.spec.ts` so that after a submitted turn finishes, a character typed without clicking the composer appears in the input. Verify with `just web-build && just web-e2e`.

## 3. Verify the WebUI

- [x] 3.1 Run `just web-lint`, `just web-test`, `just web-build` and `just web-e2e`; confirm route focus, command-picker focus, dialog focus and composer submission tests still pass.

## Workflow follow-up

- Archive the change after review and confirm the synced `webui` and `webui-shell` specs contain the new focus requirements.
