# Tasks

## 1. Ordered stream content

- [x] 1.1 Replace the separate draft strings in `turnReducer.ts` with ordered typed parts and use the embedded message as the authoritative response. Extend `turnReducer.test.ts` to verify text–reasoning–text order, exact characters across text fragments, replacement by author and step, and legacy and replay handling.
- [x] 1.2 Retain the embedded tool result message identity where available and test that it stays at its arrival position and links to its call across intervening activity.

## 2. Shared transcript presentation

- [x] 2.1 Use shared block assembly and Markdown rendering in `Chat.tsx` for drafts and saved messages. Extend `Transcript.test.tsx` and `Chat.test.tsx` to verify adjacent text fragments, explicit paragraphs, reasoning between prose runs, and distinct messages under one author heading. Assert the draft structure before `model.responded`.
- [x] 2.2 Render calls, results, and generation details through the shared presentation and reconcile their identities during history refresh. Verify one row per call and result, stable order for equivalent inputs, authoritative changes appearing in place, and the existing structured question-card behavior.
- [x] 2.3 Apply common spacing and indentation in `style.css`. Update the hierarchy test in `web/e2e/layout.spec.ts` to wait for the turn and history responses using visible states or controlled requests. Preserve its checks for the user band, tool disclosure, and narrow-width layout.

## 3. End-to-end acceptance

- [x] 3.1 Add a deterministic Playwright turn with split text fragments, explicit paragraphs, reasoning between prose runs, a call with its linked result, and follow-up prose. Control delivery of the terminal event and the history refresh. At desktop and narrow widths, compare the live view with the reconciled view at the same width and disclosure state. Assert paragraph count and text, ordered block boundaries, indentation, and vertical gaps using relative element rectangles.
- [x] 3.2 Run `just web-test`, `just web-lint`, and the Playwright chat, layout, user-input, and command specs. Verify that the geometry test exercises the in-place transition and that history also renders correctly after reload.
