# Proposal

## Why

Memory recall is the only producer-attributable event without an author. A client also cannot tell when memory caused a turn to fail because the failure is attributed to the runner or store.

## What Changes

- Require `memory.recalled.author` to identify the configured memory implementation with kind `memory` and a stable opaque id using the existing author shape and id pattern.
- Use that identity as `source` in `turn.failed` and its embedded and fetched `Turn` when a memory recall failure ends the turn. Reuse the existing failure reasons.
- Keep recalled content transient in the inference prompt. The transcript and session participants continue to derive from the existing message and agent model.
- Update the event example and extend one existing HTTP conformance test to require a `memory.recalled` author of kind `memory`.

Memory provenance, UI changes, persistence of recall results, memory-authored transcript messages, and new capability flags are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `http-api-contract` requires memory attribution on recall events and identifies memory as a possible failure source.
- `agent-loop` attaches the configured memory identity to successful recalls and terminal recall failures.

## Impact

- Update `api/schemas/event.json`, `api/openapi.yaml`, `api/examples/event.example.json`, and one line in `api/CONVENTIONS.md`. Align the existing failure-source description in `api/schemas/turn.json`.
- Update the core memory protocol, built-in memory implementation, loop event construction, and HTTP event mapping. Reuse the existing turn-source finalization and persistence path.
- Extend one conformance test and cover recall failure in Python tests.
