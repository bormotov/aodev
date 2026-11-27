# Tasks

## 1. Question card and transcript

- [x] 1.1 Build the inline agent question card with grouped choices, descriptions, per-question free-text mode, Submit and Dismiss. Use shared strings and theme tokens. Add component tests for keyboard operability, mixed answers, incomplete input, and literal rendering.
- [x] 1.2 Render recognized linked `ask_user` calls and tool results as read-only cards at the original call position. Add transcript tests for accepted option labels, free text, dismissal, cancellation without an answer, calls and results on different pages, and fallback for unrelated or malformed tool output.

## 2. Pending requests and original-turn continuation

- [x] 2.1 Integrate capability-gated discovery and the answer and dismissal operations using the authenticated generated client. Add chat tests for the atomic mixed answer payload, bodyless dismissal, duplicate-action protection, validation and network retry with draft preservation, stale responses, and the absence of user-input calls on legacy servers.
- [x] 2.2 Reconcile pending discovery, SSE and persisted outcomes within the existing session and turn lifecycle. Add chat tests for reload and reopen, overlapping replay and discovery, cancellation, a resolution from another client, a later request in the same turn, and late responses after navigation.
- [x] 2.3 Extend expired-replay recovery with fresh streaming and pending discovery during fallback polling. Add stream and chat tests for a fresh cursor, an actionable card without earlier events, resumption or terminal redraw, and the existing legacy polling behavior.

## 3. Waiting indications and browser verification

- [x] 3.1 Expose the waiting label in chat and session row text and accessible names, and refresh the session caches on request, resolution and cancellation. Add chat and session-list tests for transitions among waiting, running and idle and for composer and Stop availability while waiting.
- [x] 3.2 Exercise the browser flow from the session list through reload, mixed answer submission, resumed output and a later read-only view, with a dismissal case. Run `just web-test`, `just web-lint`, `just web-build` and the targeted Playwright chat tests.
