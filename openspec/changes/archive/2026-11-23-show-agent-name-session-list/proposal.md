# Proposal

## Why

Session rows show a title, activity time, and message count, but not which agent owns the conversation. The word “messages” also takes space without adding useful information in this compact list.

## What Changes

- Show the configured agent's available participant name between last activity and message count in each session row.
- Display a nonzero message count as a bracketed number (for example, `[4]`) without the word “messages”. Preserve the existing behavior of hiding a zero count.
- Use the agent participant label already returned by the API, matched to the session's `agent_id`; omit the name when no label is available.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui`: Define the session row's agent name and compact message count display.

## Impact

Affects the WebUI session list and its formatting, accessible labels, and tests. No API contract or server change is needed because session responses already include agent participant labels.
