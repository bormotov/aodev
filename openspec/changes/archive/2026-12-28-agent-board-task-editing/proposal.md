# Proposal

## Why

Agents can create cards but cannot select a task type or refine an existing assignment after a conversation. A user needs to review the exact change before an agent can alter shared work, even when other agents are editing the same card.

## What Changes

- Accept optional task_type on project_board_add with the existing default and creation retry semantics.
- Add project_board_update for title, description and type in any column. Require a concise reason summarizing the discussion.
- Require one explicit user decision for each valid proposal through Tool Approvals. Show a server-generated unified diff inline in chat, with Apply changes on the left and Reject on the right. Retain the decision in history.
- Reject stale proposals on any intervening card mutation. Preserve card identity, launch history and existing take and finish behavior.
- Add the editing Skill and update board and creation guidance.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` — typed creation, editable fields and project-bound Skill offers.
- `tool-approvals` — exact one-use review and conflict handling.
- `session-storage` — durable previews, card revisions, atomic writes and replay.
- `http-api-contract` — typed approval preview, answers and history.
- `api-conformance` — HTTP checks for interactive edits and competing proposals.
- `webui` — inline comparison, decision controls and transcript recovery.

## Impact

Changes affect v1 approval schemas, generated clients, Python tools and runtime, bundled Skills, both session stores, session database migration and chat. Use existing approval infrastructure and standard-library diff support. No new dependency. The board editor, public card PATCH, ask_user semantics and Rust implementation stay unchanged.
