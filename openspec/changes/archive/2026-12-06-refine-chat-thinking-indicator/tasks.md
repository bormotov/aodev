# Tasks

## 1. Thinking indicator

- [x] 1.1 Increase the pulse's peak emphasis in `web/src/style.css`. Extend the existing Playwright check to sample the pulse and verify the stronger peak and the static reduced-motion state. Compare the resting and peak states in blue, brown, and sand with the disclosure collapsed and expanded, using the supported light and dark appearances.

## 2. Live reply prose

- [x] 2.1 Render reply prose only when text arrives in `Chat.tsx` and remove the unused string from `strings.ts`. Extend the streamed-reasoning component test to check that the placeholder is absent before the first reply text, then verify that the text appears and the pulse stops.
- [x] 2.2 Update the structured-input transition test to check that the waiting-for-user status clears on resume, an empty text delta adds no placeholder, Stop remains available while the turn runs, and the composer is enabled when the turn finishes.

## 3. Verification

- [x] 3.1 Run `just web-test`, `just web-lint`, and the Playwright chat suite from `web/` with `pnpm e2e e2e/chat.spec.ts`.
