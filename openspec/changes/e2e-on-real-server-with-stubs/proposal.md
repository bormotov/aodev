# Proposal

## Why

`simplify-webui-look-and-feel` migrated the whole e2e suite onto the real Python
server (the `conformance`/stub backend already drives echo, reasoning, tool calls,
failure and cancel deterministically, so base and edge scenarios run green against
production responses). That migration exposed one remaining gap: generation metadata
is thin — the stub emits an empty `Done()`, so the assistant message's generation
carries only `backend_id`, not the `model`/`finish_reason`/`usage` that a real
completion would report. E2e therefore cannot assert generation beyond the backend
name, and tool-call turns report even less than text turns.

## What Changes

- Extend the deterministic stub completion to report a stable `model`, `finish_reason`
  and `usage`, so generation metadata is reproducible and assertable without a model.
- Align the agent loop's `GenerationInfo` across text-reply and tool-call turns so both
  carry the same complete generation metadata.
- Strengthen the chat e2e to assert the richer generation label (model/finish reason),
  not just the backend id.

No migration work remains here: the base and edge scenarios already run against the
real server in `simplify-webui-look-and-feel`.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `stub-components`: the stub backend reports deterministic generation metadata
  (model, finish reason, usage) so base e2e can assert it without a real model, and
  this metadata accompanies both reply and tool-call turns.

## Impact

- `py/packages/inference` (`StubInferenceBackend`) and `py/packages/server`
  (`ConformanceBackend`): emit `model`/`finish_reason`/`usage` in the completion.
- `py/packages/core` (`loop.py`): assemble `GenerationInfo` consistently for text and
  tool-call turns.
- `web/e2e/chat.spec.ts`: assert the richer generation label.
- No API contract change: `GenerationInfo` already exists in the v1 contract.
