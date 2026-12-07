# Proposal

## Why

Opening or returning to a conversation can show the chat composer while it does
not yet have keyboard focus. A user who starts typing immediately loses that
first character, and the late programmatic focus then draws the focus ring, so
the input suddenly appears selected. The same loss happens after a turn: the
composer is disabled while the turn runs and never regains focus, so the next
prompt begins with a dropped character.

## What Changes

- Apply route-entry focus before the browser paints the destination, so the
  session composer is already focused when it first becomes visible.
- Restore composer focus when an active turn ends and the composer becomes
  editable again, unless another control already holds focus.
- Keep the visible focus style unchanged; the ring correctly indicates that the
  composer has keyboard focus.
- Add regression coverage for typing immediately after a session opens and
  immediately after a turn ends.
- No HTTP API, persistence, capability, or backend changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell`: the "Accessible page navigation" requirement additionally
  requires route-entry focus to be applied before the destination is painted, so
  the first character typed as a session opens is not lost.
- `webui`: adds a requirement that the composer regains keyboard focus when it
  becomes editable after an active turn, so the next typed character is
  accepted.

## Impact

- `web/src/app/Page.tsx`: route focus timing.
- `web/src/features/chat/Chat.tsx`: composer focus restoration when the input
  becomes editable.
- `web/src/app/Page.test.tsx`, `web/src/features/chat/Chat.test.tsx` and
  `web/e2e/chat.spec.ts`: focus and first-character regression coverage.
- No API contract, conformance, backend, or persistence changes.
