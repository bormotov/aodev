# Tasks

## 1. Contract and conformance

- [x] 1.1 Document assistant-record visibility and visible-message pagination on OpenAPI `listMessages`. Verify with `just api-lint` and refresh affected generated outputs according to repository conventions.
- [x] 1.2 Add deterministic conformance backend responses for internal metadata only, a tool call without arguments, positive usage, and an explanatory finish reason. Cover their visibility and cursor traversal with HTTP-only tests in `api/conformance/tests/test_messages.py`.

## 2. Store and HTTP history

- [x] 2.1 Implement opt-in paginated history visibility in SQLite and the in-memory store. Run the shared store contract tests for hidden rows between or after visible rows, existing cursors, empty or whitespace-only parts, missing and zero metadata, and retention of filtered rows in ordinary storage reads.
- [x] 2.2 Have the HTTP history handler request visible messages. Verify response fields and unchanged message IDs with API tests, then run the message and interruption conformance cases against the running Python API.
- [x] 2.3 Suppress empty, whitespace-only, and standalone provider delimiter reasoning blocks in the WebUI, including messages that remain visible because they contain a tool call. Verify with a transcript UI test.
