# Proposal

## Why

Existing chats use the current settings of their agent when a turn starts. An agent edit can therefore change how an ongoing conversation responds, including through a new system prompt. The edit form should show the reach of the change before the user saves.

## What Changes

- Show affected chats immediately above Save when editing an existing agent.
- Show titles for up to five chats updated in the past 24 hours, most recently updated first, and show “and N more” for any remaining recent chats.
- Show older chats only as a count using “Earlier: M chats”. Explain that changes apply from each chat’s next turn.
- Use the existing agent-filtered sessions API to calculate the summary.
- Out of scope: save confirmations or blocking, per-chat overrides, and change history.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` adds an affected-chat summary to the agent edit form.

## Impact

The Agents WebUI will read paginated session summaries and display a compact advisory near Save. The existing sessions API provides the agent filter, cursor, titles and update timestamps needed for the calculation.
