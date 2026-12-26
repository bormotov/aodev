# Proposal

## Why

The focused message field nearly touches Send. As a draft grows the buttons sit at the bottom, and when Stop replaces two send buttons the field widens and moves the primary action.

## What Changes

- Give the field a visible horizontal gap before the actions and align the buttons with its top edge at every height.
- In a single-agent chat keep the field width and gap constant during a turn. Show only Stop in the exact position and size of primary Send, leaving any branch space empty.
- Preserve group cancellation controls and existing submission, focus and resizing behavior.
- Use matching Material Symbols for cancellation and give each composer action a text title.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui` — specify composer spacing, alignment and stable action placement across turn states.

## Impact

WebUI chat footer styling, layout markup if needed, and Playwright coverage. The existing session-branching visibility rules still apply. No HTTP, backend or dependency changes.
