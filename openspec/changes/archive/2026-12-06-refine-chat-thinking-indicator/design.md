# Design

## Context

The Thinking lightbulb inherits the muted chat foreground when collapsed. Its animation already reaches full opacity and runs on a 2.8-second cycle. The live step renders the placeholder through the same prose component as the reply. The composer already switches to Stop during an active turn, including before a backend emits any reasoning or text.

## Goals / Non-Goals

Keep the Thinking disclosure readable in each chat palette and mode. Use the existing stream state to control the pulse and the existing composer state to indicate that a turn is running.

## Decisions

- Keep the current timing and active-state conditions. At the peak, use a palette-aware foreground with stronger contrast than the collapsed icon's resting foreground and a restrained glow on the icon. Adjusting opacity alone can only dim the existing peak. Keep the animated styling inside the existing reduced-motion media query.
- Render the live prose component only when the step has reply text. Keep the existing step, author grouping, disclosures, and generation details so prose rendering has no effect on replay or reconciliation. Remove the unused placeholder string. The separate waiting-for-user status and its question cards continue to come from the structured input state.

## Risks / Trade-offs

- A glow can wash out the outline on light backgrounds. Keep the stroke legible at both ends of the pulse and compare the two states in the supported palettes with the disclosure both collapsed and expanded.
- A backend may go straight to reply text. While the transcript has no Thinking disclosure, the existing Stop control still indicates the active turn.
