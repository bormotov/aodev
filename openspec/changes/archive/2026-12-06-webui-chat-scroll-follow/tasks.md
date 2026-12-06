# Tasks

## 1. Track transcript scrolling and completion

- [x] 1.1 Replace the unconditional transcript scroll effect in `Chat.tsx` with conversation-local follow state for `.page-content`. Extend `Chat.test.tsx` to verify initial following, continued following of a growing reply, pausing during updates, manual resumption at the bottom, and a fresh state on session change.
- [x] 1.2 Capture the last complete rendered transcript boundary at pause and resolve it across streamed, acknowledged, and stored entries. Verify the divider between a tool call and growing reasoning, the boundary after a settled transcript, and stability through live-to-stored reconciliation with the existing Markdown rendering preserved.

## 2. Add chat controls and verify viewport behavior

- [x] 2.1 Render the styled divider, lower-left arrow, and accessible green or gray status dot using the chat palette and localized UI strings. Verify the arrow stays inside the chat viewport at desktop and narrow widths, with keyboard access and an accessible status in both themes.
- [x] 2.2 Implement the two-stage arrow action and immediate resumption when the first click reaches the bottom. Extend `web/e2e/chat.spec.ts` with a controlled stream that checks the reading position, divider visibility after the first click, retention while content remains below, and renewed following after the second click. Cover the first-click bottom case and manual return to bottom.
- [x] 2.3 Run `just web-test`, `just web-lint`, `just web-build`, and the chat Playwright suite to verify integration with the existing page shell, composer, and streaming paths.
