# Proposal

## Why

In provider streams such as the DevBeam chat, empty `thinking` chunks can appear between tool calls and look like meaningful activity even though they contain no reasoning text. These no-op events make the stream harder to understand and should not be emitted when they carry no text or other state change, while useful diagnostics and accounting remain available.

## What Changes

- Define when an empty reasoning chunk is a no-op and must not produce a user-facing turn event.
- Preserve reasoning chunks that contain text and chunks that carry meaningful changes such as token usage or other metadata.
- Keep provider/turn diagnostics needed for investigation available through the existing storage and logging paths.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agent-loop`: Specify suppression of empty reasoning deltas that carry no other change, while preserving meaningful updates and diagnostic data.

## Impact

Affected areas include inference chunk handling and the agent turn event stream in `py/packages/inference` and `py/packages/core`. The HTTP event contract remains structurally unchanged; clients receive fewer no-op `model.delta` events.
