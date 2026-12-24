# Design

## Context

Chat.tsx currently reads a destination flag inside send(). QuestionCard owns a separate flag. The branch endpoint accepts literal text and has its own boundary and retry handling.

## Goals / Non-Goals

Keep both actions visible, give the default more visual weight and preserve keyboard flow. Leave structured answers, backend selection, slash command dispatch and HTTP behavior intact.

## Decisions

### Two direct actions

Place two separate square buttons at the bottom edge of the textarea in tab order. Use the existing composer line height (2.5rem) and gap. Give Send a filled accent surface when enabled and the branch button a neutral outline of equal hit area. Keep the follow indicator and backend selector below.

```text
┌─────────────────────────┐  ┏━━━━━━━┓  ┌───────┐
│                         │  ┃   ↑   ┃  │  │ ↑  │
│ Message                 │  ┃   │   ┃  │  ├─╯  │
│                         │  ┃   │   ┃  │  │    │
└─────────────────────────┘  ┗━━━━━━━┛  └───────┘
  ●  Session default ▾
```

A split button with a chevron saves some width and can spell out the alternative, but hides the destination until a second interaction. With only one alternative, keep it directly available.

### Distinguish the silhouettes

Use Google's Material Symbols Outlined North and Fork Right icons. Render North at 24px and Fork Right at 26px to match their visible heights. The fork has two arrowheads to make the choice of direction legible. Give each button a visible focus ring, accessible name and shared hover/focus tooltip (“Send” and “Send in new branch”). Hide decorative paths from assistive technology.

### Route by activation

Remove the composer's newSession state and conditional from send(). Keep Enter, command picker, IME handling and text overrides on their existing paths. Use an explicit button handler guarded by capability, editable state and nonblank input to pass the original text to submitBranch. Reuse the synchronous sending guard, retry identity and stale-boundary handling. Avoid a temporary mode flag that can survive an error. Render Stop alone during a turn.

## Risks / Trade-offs

- Adjacent targets can invite accidental branching. Keep distinct surfaces and spacing, and check touch use and focus order.
- A second square reduces writing space. Let the field shrink and wrap, keep both targets intact and review multiline input at narrow widths in both themes.
- Users may expect slash commands to run in a branch. Document literal branch input alongside the new action.
