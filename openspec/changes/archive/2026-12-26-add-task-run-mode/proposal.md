# Proposal

## Why

A project board card can lead to several conversations as work evolves. Users need to choose who participates in the next run and return to earlier chats without disturbing work already underway.

## What Changes

- Default new and existing cards to `task`. Accept the task type at creation and allow users to change it in any column.
- Server code selects launch behavior by task type. All four initial types use the same chat flow. One selected agent starts a regular chat and two to four start a group chat. Run opens an editable participant picker seeded from the current session. The selection lasts only for this launch and belongs to the new session once confirmed.
- Require a human to confirm and a nonblank description. Start a fresh project session with that description as its first user message.
- Keep a history of linked sessions with the task type used at launch. Later edits affect future runs only, even while earlier chats are active.
- Exclude scenarios, phases, result documents, automatic board moves and persistent agent assignments.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` gains card classification, type-based launches, user-initiated session creation and run history.

## Impact

Extend the v1 board contract additively behind a capability. Cover the behavior in HTTP conformance, Python domain, SQLite migration and server tests, and the session panel's Board tab. Share the New Chat participant picker. Existing session membership, turn execution and board workflow rules continue to apply. No new dependencies.
