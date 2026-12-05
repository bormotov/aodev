# Proposal

## Why

The active Thinking lightbulb is easy to miss because its pulse only varies the opacity of the muted icon. The temporary “Waiting for response…” line can appear alongside that icon and disappear as soon as the assistant starts replying, making the transcript shift.

## What Changes

- Increase the peak emphasis of the existing Thinking pulse while keeping its gentle timing and honoring reduced motion.
- Remove “Waiting for response…” from live assistant drafts. Show the assistant's reply prose when text arrives and keep the separate waiting-for-user status and question controls available.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` covers the more visible Thinking pulse and the rendering of live assistant drafts before reply text arrives.

## Impact

The change affects WebUI transcript rendering, chat styles, and the associated component and browser tests.
