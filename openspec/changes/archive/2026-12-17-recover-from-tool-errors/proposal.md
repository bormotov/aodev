# Proposal

## Why

A failed tool call is usually recoverable input for the model: a wrong kind, a missing
argument, an unknown tool name. Today the client-mode loop ends the whole turn on the first
such failure and closes its siblings with skipped replies, while the native-mode executor
already returns the error to the model and keeps generating. The same failure behaves
differently depending on backend mode, and the model never gets a chance to correct itself.

## What Changes

- Client-mode tool lookup and invocation failures become `[tool error]` results, matching
  native mode. The loop continues and the model can react to the error.
- Every call in the assistant's call list is executed and answered. Skipped sibling replies
  remain only after an assignment disposition.
- `TurnFailed` with reason `tool_error` is no longer produced for ordinary tool failures.
  The reason stays representable in the contract for turns recorded before the change.
- Infrastructure failures (backend stream, session conflict, storage) and assignment
  dispositions still end the turn.
- The conformance profile `/tool fail example` records the error result and finishes the
  turn instead of failing it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agent-loop`: tool failures become results instead of terminal failures; batch handling
  and failure-source requirements follow.
- `http-api-contract`: the conformance backend profile and the tool diagnostic event
  requirement change; `tool_error` becomes a historical failure reason.

## Impact

- `py/packages/core`: the client-mode tool dispatch in the loop and its tests.
- `py/packages/server`: conformance backend tests, API tests, CLI tests.
- `api/conformance`: the author/failure-source case for a failing tool.
- `api/CONVENTIONS.md` and the affected OpenSpec specs.
- No schema, database or WebUI behavior change is expected: native-mode turns already
  continue after tool errors, so the UI already renders them.
