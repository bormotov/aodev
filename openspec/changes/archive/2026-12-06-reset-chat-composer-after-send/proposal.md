# Proposal

## Why

After a user pastes and sends a long multi-line prompt, the chat composer can retain the expanded height even though the submitted text has been cleared. This leaves a large empty area in the footer and makes the next message harder to compose.

## What Changes

- Reset the chat composer to its resting one-line height after a turn or chat command is accepted and the input is cleared.
- Keep the current auto-growth behavior while text is being composed, including internal scrolling at the existing maximum height.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui`: Specify that clearing the composer after accepted submission also restores its compact resting height.

## Impact

- WebUI chat composer sizing and submission lifecycle in `web/src/features/chat/Chat.tsx`.
- WebUI behavior requirements and chat composer tests.
- No HTTP API or persistence changes.
