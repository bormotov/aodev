## Why

A failed client-mode tool invocation leaves a stored call without a reply. The next turn can then send a transcript that an inference backend rejects.

## What Changes

- Persist a short executor-authored tool reply for a failed call and for any remaining calls skipped in the same assistant message.
- Emit the failed call's persisted reply before the existing terminal failure. The reply uses the current message and event shapes.

## Capabilities

### Modified Capabilities

- `agent-loop`: Close out a client-mode tool batch when lookup or invocation fails.
- `http-api-contract`: Expose the failed call's persisted diagnostic through the existing result event.

## Impact

Agent loop, API stream documentation and deterministic tests.
