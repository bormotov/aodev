# Proposal

## Why

When the API becomes unreachable, the session sidebar reports failed requests in plain text. A small error dot matching the System indicator makes each affected item easier to spot.

## What Changes

- Show an error dot before each existing sidebar notice for a failed project load, session load, or pending plan check.
- Keep the error text and its Retry button. Remove each dot with its notice when the corresponding request recovers.
- Omit sidebar dots for healthy, loading, and unavailable features that have no error notice.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui-shell` gains a requirement for session sidebar error indicators.

## Impact

The change is scoped to the session sidebar in `web/` and reuses the shared status dot. The HTTP contract and dependencies are unaffected.
