# Proposal

## Why

Chat shows a backend failure while the failed turn is in memory. After a reload or restart the session can look unanswered even though the server retained the failure on the turn.

## What Changes

- Expose terminal `backend_error` outcomes as ordered, session-scoped history entries backed by stored turns, including recoverable older failures.
- Display each failure once at its place in chat across retries, navigation, stream expiry and restart.
- Keep diagnostics separate from conversation messages, inference inputs and memory. Leave cancellations, tool failures, transient connection errors and requests rejected before turn creation unchanged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `session-storage` — retain failure placement and enumerate failed backend turns per session.
- `http-api-contract` — define an optional paginated history read with safe failure details.
- `webui` — restore inline failures and reconcile them with live outcomes.

## Impact

The Python session stores, core storage interface, HTTP server, OpenAPI contract, conformance tests, generated web client and chat rendering change together. SQLite needs a backed-up migration for accurate placement. Existing message roles, message pagination and turn streams stay compatible.
