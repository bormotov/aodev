# Design

## Context

See `proposal.md` for motivation and the delta specs for required behavior.

The WebUI moves route focus from `web/src/app/Page.tsx`, which finds the first
`[data-autofocus]` element after a commit and focuses it in a passive
`useEffect`. The chat page marks its composer with `data-autofocus`
(`web/src/features/chat/Chat.tsx`), so entering a session focuses the composer
only after the destination has painted. The composer is also `disabled` while
`turnId` or `sending` is set, so starting a turn blurs it to the document body,
and nothing restores focus when the turn ends.

The visible frame is the shared
`:where(a, button, input, textarea, select):focus-visible` outline. A text input
always matches `:focus-visible`, so the outline appears when the late focus call
lands, not because of a styling defect.

## Goals / Non-Goals

**Goals:**

- Make the session composer the focused control before the destination can be
  seen, so the first character typed after opening a session is inserted.
- Return focus to the composer when it becomes editable again after a turn,
  without stealing focus from another control the user engaged.
- Keep the existing route-focus contract for non-chat pages and the visible
  focus style.

**Non-Goals:**

- No change to the focus ring, outline color, or any other visual styling.
- No global key capture, text replay, or "type anywhere focuses the composer"
  shortcut. Recovering an already-dropped character is not attempted.
- No changes to when the composer is disabled during a turn, or to command
  picker, submission, and streaming behavior.
- No API, persistence, or capability changes.

## Decisions

- **Focus route destinations in a layout effect.** `Page` changes its focus
  effect from `useEffect` to `useLayoutEffect`. Layout effects run
  synchronously after the DOM commit and before the browser paints, so the
  composer cannot be visible while still unfocused. A passive effect leaves a
  window in which the page is painted and the user can type before focus is
  applied; measured locally it was about 36 ms after first contentful paint,
  which a fast or repeated keystroke can hit, and slower clients widen it.
  Alternative: use `autoFocus` on the textarea. Rejected because it would
  bypass the single route-focus policy, cannot express the title fallback, and
  applies only at mount.

- **Restore composer focus on the disabled-to-enabled transition.** Chat tracks
  `composerEnabled = !turnId && !sending` and, when it becomes true, focuses the
  textarea only when the active element is the document body or the composer
  itself. This covers a composer that was disabled when the session opened as
  well as the normal post-turn case. Alternative: focus unconditionally. That
  would steal focus from a question card, rename input, menu, or dialog the
  user engaged during the turn.

- **Keep the focus ring unchanged.** The ring is the standard indicator that the
  composer owns keyboard focus. Making focus deterministic makes the ring appear
  with the composer instead of after the first keystroke, so no styling change is
  warranted. Alternative: suppress focus-visible on programmatic focus.
  Rejected because it would hide a legitimate keyboard focus state.

- **Test the timing deterministically.** A unit test can wrap the initial render
  in `flushSync`, which flushes layout effects with the commit but leaves passive
  effects pending; asserting focus immediately after proves the focus was applied
  during commit. The post-turn behavior is covered by completing a mocked stream
  and asserting the active element. A Playwright case types without clicking the
  composer after a session route loads.

## Risks / Trade-offs

- [Layout effects block the first paint] → The effect only queries one element
  and calls `focus()`; the added time is negligible compared with the existing
  render.
- [Focus restoration fights the user] → Focus is restored only when nothing else
  is focused (`document.activeElement` is the body or the composer); any control
  the user engages during the turn keeps focus.
- [Mobile soft keyboard opens after a turn] → Programmatic focus after a turn is
  still better than silently dropping the first character, and browsers may
  defer the keyboard until the next user gesture.
- [Tests rely on timing] → The layout-effect unit test uses `flushSync` rather
  than timers, and the Chat test drives the reducer to a terminal turn state
  instead of waiting on wall-clock delays.
