# Proposal

## Why

A human can launch an ordinary task, then the assigned agent can accidentally take the same work again and finish only the duplicate. The original Run remains active because the agent mistakes its initiator for its executor and loses the assignment on follow-up turns.

## What Changes

- Give agents explicit current card and worker identity, assignment, state and Finish guidance on the initial turn and later turns in the same session.
- Make project_board_take return the existing active worker for the same card, session and assigned participant. Preserve legitimate parallel work, separate user actions and scenario control.
- Distinguish who is working, who started the work and who historically took the card in both board views and the Finish dialog.
- Keep result publication, artifact handling, OpenSpec Skills, Run Skill selection, permissions and existing historical records unchanged. No automatic cleanup of old duplicates.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` — ongoing assignment context, safe repeated agent Take, session link origins, tool and bundled Skill guidance.
- `webui` — clear worker attribution on Project and Session boards and disambiguation at Finish.

## Impact

Python board domain, both session stores, server turn context, board tools and packaged Skills, HTTP-only regression tests, WebUI and docs. Reuse existing worker and roster fields, authenticated access, work receipts and board events. No new public operations, database migration, dependency or Rust implementation.
