# Proposal

## Why

The chat transcript gives background bands, raw role headings, and generation metadata enough visual weight to interrupt reading. A shared document surface and indented activity rows would make the dialogue easier to scan and show which actions belong to each agent contribution.

## What Changes

- Keep one document with a palette-derived background band for user messages. Use the shared document surface for agent text and activity, align user and agent prose, and indent activity.
- Start user contributions with their text. Identify the agent by its participant name and a small Lucide Bot icon at the start of a contribution.
- Give Thinking, tool calls, and tool results separate expandable rows. Align linked calls and results, add compact argument and result previews where useful, and place the disclosure chevron after the label or preview.
- Put routine model and token metadata behind a document icon. Use icons and hover titles for activity types while keeping tool names and previews readable. Add a subtle pulse to the active Thinking icon with reduced-motion support.
- Apply the same visual structure to live and persisted messages, preserving their independent identities and chronological order.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` — Transcript surface, author presentation, and inline activity for live turns and stored history.

## Impact

The change affects the WebUI chat renderer, its theme styles, labels, and existing transcript and layout tests. It uses the existing Lucide dependency, participant data, and tool call IDs. HTTP payloads and storage stay unchanged. Personalized agent avatars are outside this change.
