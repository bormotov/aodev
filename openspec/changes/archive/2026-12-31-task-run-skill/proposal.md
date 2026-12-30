# Proposal

## Why

Users can already give an agent a task and ask it to use an attached Skill in chat. The Run dialog should let them make that request in the opening message and later see which Skill they requested for each launch.

## What Changes

- Offer an optional searchable Skill picker for a single agent running task, bug, feature or improvement from either board. Derive choices from that agent's effective attachments in the project with the selected session roles.
- Prefix the ordinary opening user message with a request to use the selected Skill. Keep the description intact. Let the agent decide when to call load_skill through the normal chat loop.
- Record the requested qualified reference and launch-time name in launch and result history. Keep selection local to one launch.
- Preserve plain runs, group chat, Ideas, Review, Debate, Take and Take into chat. No new task types, execution modes, permissions, persistent session instructions, forced loading, OpenSpec wrappers or upstream Skill changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` — shared Run picker, initial user message and durable record of the requested Skill.
- `http-api-contract` — capability-gated effective choices, optional v2 Run input, replay and history fields.

## Impact

OpenAPI and schemas, HTTP conformance, Python board admission and Skill resolution, SQLite session storage, generated WebUI client, shared Run dialog and history, tests and documentation. No new dependency. Existing clients can continue to omit the selection.
