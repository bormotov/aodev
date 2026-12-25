# Proposal

## Why

Users want to compare independent answers to the same question in one chat. Participant identity and context views already exist, but users can only choose one agent at creation.

## What Changes

- Create a fixed, ordered group of one to four agent participants with distinct names and individual session roles. One agent can fill multiple seats.
- Address one, several or all participants. Remember the last accepted selection per chat, initially everyone.
- Run selected turns in membership order. Each sees the question and prior conversation, with peers’ answers available from the next user message.
- Continue after failure or Stop current. Pause for approval and identify the requester.
- On Stop all, retain the current partial answer and mark it cancelled, close pending approvals and mark every queued turn cancelled without starting it.
- In chats with multiple agents, reject new user messages with `409 answers_pending` while any answer is running or waiting, even when only one agent was selected. Disable sending while preserving the draft, stop controls and approval actions.
- Keep existing delivery of system and cross-session input and process it after the answer queue closes.
- Expose recipients and waiting work over HTTP. Show authors and progress in the WebUI across reloads.
- After a server restart, close interrupted and queued group turns, including suspended waits. Release the chat for new messages without resuming those turns.

## Capabilities

### New Capabilities

- `multi-agent-chats` covers named participants and independent role resolution.
- `turn-selection` covers addressing, scheduling, waits and stopping.

### Modified Capabilities

- `session-participants` expands fixed membership.
- `session-roles` assigns roles separately at creation.
- `session-storage` commits ordered membership, selection state and cancellation outcomes.
- `http-api-contract` extends creation, submission, observation and cancellation.
- `http-api-server` enforces group admission, cancellation and restart cleanup.
- `agent-user-input` closes suspended group turns on restart while preserving single-agent recovery.
- `turns` links several executions to one input and distinguishes cancellation before and during execution.
- `participant-context-view` isolates answers to the same input.
- `webui` adds group creation, targeting, attribution and progress.

## Impact

Update OpenAPI and HTTP conformance, Python core, stores and server, generated WebUI client and chat components. Keep single-agent behavior and presentation intact. No new dependency or Rust implementation is planned.

Exclude scenarios, phases, scoring, anonymization, automatic peer replies, parallel execution and membership edits.
