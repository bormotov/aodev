# Proposal

## Why

The chat composer’s send action can appear as an empty button when there is no draft, and the active-turn Stop action is presented as text. This makes the primary controls inconsistent and makes Stop harder to recognize at a glance.

## What Changes

- Keep a recognizable send icon visible in the composer action button, including when the draft is empty.
- Present Stop as a square stop icon in the same composer action position, with a red treatment matching the existing Cancel styling in settings forms.
- Preserve accessible action names and the existing send/stop behavior.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui`: Define the visible, accessible icon and color treatment for the chat composer’s send and stop actions.

## Impact

WebUI chat composer markup and styles, plus focused WebUI interaction and presentation coverage. No API or dependency changes.
