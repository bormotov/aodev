# Design

## Context

`Chat.tsx` currently assigns `scrollTop = scrollHeight` in an effect keyed by transcript size and turn ID. Its `contentRef` targets the shared `Page` component's `.page-content`. The transcript merges stored messages, optimistic user messages, streamed steps, tool events, and command rows. Draft step IDs can change when a streamed step becomes a stored message. A standalone tool call can move into its owning assistant message during reconciliation.

## Goals / Non-Goals

- Keep scroll state local to the open conversation and scroll only its existing page content region.
- Use the existing stream and query reconciliation as the source of message and tool identities. Render the divider as a WebUI element at a boundary in the rendered timeline.

## Decisions

### Track scrolling and transcript updates separately

Start in follow mode. Detect change in scroll position on the content region and calculate the distance from the bottom with a small tolerance for fractional pixels. Cover wheel, touch, scrollbar, and keyboard scrolling through scroll position changes. Track the controller's own scroll operations and distinguish geometry changes from reader navigation. While following, react to rendered transcript updates and layout changes that move the bottom. While paused, keep the reading position stable across content growth and equivalent reconciliation.

### Capture the last complete boundary

Use the rendered order and the completion signals already available to chat. A model step with only `model.delta` text or reasoning is unfinished. A `model.responded` event carrying a message or a persisted message supplies complete content. A displayed tool call and a displayed result provide distinct completed boundaries even when a result has yet to arrive for a call. Use the end of the complete prefix if there is a live draft. If the prefix is empty, place the divider before the first item. When the entire rendered transcript is complete, capture its trailing boundary immediately, including while the agent is idle.

Maintain the captured boundary using stable identities and reconciliation links such as turn and step, message ID, call ID, and command invocation ID. Resolve tool calls at their inline position after reconciliation. If the server omits an anchor during reconciliation, use the closest surviving predecessor that was already before the divider, or the start of the transcript if none survives. Keep a reply's text and reasoning rendering intact and carry the captured position through acknowledgement, recovery, and turn completion.

### Place the controls against the chat viewport

Position the arrow near the left edge above the composer using the chat viewport layout so it stays available at any scroll offset. Use an accessible action name for each stage and place the status dot near the composer with text available to assistive technology. Account for the footer, responsive padding, and the button's own size when measuring the visible transcript area.

First align the divider near the upper edge of the visible content area, clamped to the actual scroll range. Determine whether anything remains below after the scroll. If the bottom is reached, resume immediately. Otherwise record that the divider was visited so the next activation scrolls to the end even if more content arrives. A manual return to the bottom clears that state. Preserve keyboard focus in the chat region when the focused arrow is removed.

## Risks / Trade-offs

- Browser scroll anchoring or delayed scroll events can be mistaken for reader navigation. Verify real viewport behavior with a controlled stream alongside component tests.
- A draft row can change identity or be absorbed into a stored row. Verify its logical boundary and the visible reading position before and after reconciliation.
- A collapsed reasoning row can receive updates without growing. Determine whether to keep the arrow after activation from viewport geometry and keep the pause boundary independent of content length.

## Migration Plan

Ship with a WebUI build. A previous build can be deployed independently of stored messages and turn history.
