# Proposal

## Why

Persisted transcript messages identify their authors, but a client receiving a live delta or tool call cannot reliably identify its producer. A failed turn also cannot tell the client which producer failed, even when the loop has already resolved that identity.

## What Changes

- Add the `Message.author` identity shape to `model.requested`, `model.delta`, `model.responded`, `tool.called`, and `tool.returned`. Each event carries its own author, including during replay, and events with embedded messages use the stored message's author.
- Add `tool_author` to `tool.called` when the executor resolves. The event's `author` identifies the invoking agent. Subagents invoked as tools follow the same source-qualified identity rules as other tools.
- Record a `source` for every newly finalized failed turn and expose it through the failed `Turn` and its `turn.failed` event. Use the responsible agent, registered tool, or runtime component according to the failure reason. Preserve `reason`, `error_kind`, and `detail`, and keep `source` optional on the wire for older records.
- Update the v1 response contract, examples, and deterministic conformance cases. Existing requests retain their current shapes.
- Preserve native callback continuation and identify executor-generated diagnostics by their existing runtime author.
- Assemble the WebUI draft by author while retaining the existing presentation. Tool result statuses, colors, icons, avatars, layout, and perspective rendering are out of scope.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `http-api-contract` defines author and failure source fields on events and turn resources.
- `agent-loop` defines producer attribution for model output, tool execution, and failures.
- `webui` assembles live draft content by producer identity.

## Impact

- `api/schemas/event.json`, `api/schemas/turn.json`, `api/openapi.yaml`, response examples, and black-box conformance tests.
- Python event construction, tool resolution, SSE serialization, turn finalization, and durable turn storage.
- The conformance backend and registry, and the WebUI stream reducer, draft model, and generated API types.
