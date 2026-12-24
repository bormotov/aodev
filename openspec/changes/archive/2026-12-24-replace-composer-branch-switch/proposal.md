# Proposal

## Why

The composer puts the destination switch next to the backend selector, away from Send. Branching takes two actions and changes where Enter sends the draft.

## What Changes

- Replace the composer’s New session switch with a secondary fork-arrow button immediately to the right of the primary Send button.
- Send and Enter in the text field continue the current session. The secondary action sends the draft directly into a new branch and opens it.
- Keep the separate New session switch for complete ask_user answers.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `session-branching` — change how the user chooses the destination of a text submission.

## Impact

WebUI chat composer, styles, labels, interaction tests, UI guidelines and WebUI contributor instructions. Existing HTTP endpoints, capabilities and dependencies stay unchanged.
