# Proposal

## Why

WebUI forces the chat pane to the bottom as streamed replies grow, interrupting users who scroll up to read earlier messages. Users need a stable reading position and a way to resume following from the point they left off.

## What Changes

- Pause auto-scroll when the user scrolls away from the bottom and resume it when the user returns to the bottom.
- At pause, place a thin `New messages` divider after the latest complete transcript item and before any reply still streaming. Keep the divider at that boundary as updates arrive.
- Show a down-arrow button at the lower left of the chat pane while paused. Its first press reveals the divider and as much subsequent content as fits. If content remains below, a second press goes to the end and resumes auto-scroll. Reaching the end clears the divider.
- Show the current auto-scroll state with a small green or gray dot and an accessible label.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains controllable transcript auto-scroll, a persistent reading boundary, and a two-stage return to the latest content.

## Impact

The change affects WebUI chat rendering, its use of the shared page scroll region, styling, and frontend tests. It uses the existing event stream and transcript data.
