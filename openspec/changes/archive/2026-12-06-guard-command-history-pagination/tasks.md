# Tasks

## 1. Command history pagination

- [x] 1.1 Reject repeated continuation cursors in `useSessionCommands` through the existing history error path. Add hook tests that assert the exact requested cursors for both an adjacent repeat and a cycle with distinct intermediate cursors.
- [x] 1.2 Verify in the hook tests that a failed refresh preserves the prior successful history and live command updates. Verify that a retry starts from the first page, can reuse cursors from the failed load, and clears the error after the final page.

## 2. WebUI verification

- [x] 2.1 From `web/`, run `pnpm test src/features/chat/useSessionCommands.test.tsx src/features/chat/Chat.test.tsx` and `pnpm exec tsc -b` to check the history workflow and TypeScript compilation.

## 3. Event stream cache recovery

- [x] 3.1 Bypass the browser HTTP cache on shared SSE requests. Verify that initial, resumed and fresh-after-expiry requests use the same cache mode in the stream tests.
- [x] 3.2 Build the WebUI and verify on Safari that the affected session loads command history without a repeating request series.
