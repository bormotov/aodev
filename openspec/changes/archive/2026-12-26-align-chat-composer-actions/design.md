# Design

## Context

Chat.tsx swaps two tooltip-backed actions for one Stop when branching is available. The flex row in style.css sizes itself to its children and uses bottom alignment. Group turns also render a text button for Stop all.

## Goals / Non-Goals

Keep geometry independent of turn state in single-agent chats. Preserve the textarea element, autogrow, command and mention overlays, focus handling, and cancellation logic.

## Decisions

- Keep the outer flex row and use start alignment with `--space-3` (0.75rem, 12px at the default root size). The 4px focus outline including offset leaves 8px clear. A uniform increase between all buttons would also spread the related send actions apart.
- Group actions in a local grid with one `--composer-line` column per available send action and the existing inter-button spacing. Choose the column count from branching capability independently of turn state. Stop uses the first column. An empty track preserves width without a dummy button or JavaScript measurements.
- Use a filled Material Symbols Stop for the current answer and Filter None (two offset squares) for Stop all. Both fit the existing square action targets. Keep text names, button titles and focus tooltips for the send and cancellation actions.
- Keep overlays positioned against the existing input row.

## Risks / Trade-offs

- Reserved space reduces typing width on phones → reserve the second track only where branching is offered and check narrow screens.
- Submission resets multiline height → compare positions relative to the field and use matching resting heights for absolute comparisons.
