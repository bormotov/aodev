# Proposal

## Why

A conversation can produce several tasks, and a task can involve several conversations. Run history alone cannot recover the discussion that created a task or help someone return from a moved chat to the original board.

## What Changes

- Record durable many-to-many links for Run, agent creation, agent take and Take into chat. Retain every origin, time and available message ID separately from launch history.
- Make linked task and session identities stable across projects. Enforce global card identity, preserve old addresses and backfill existing launches.
- Add Take into chat to the compact panel. Admit a literal user message directly in the existing chat and take backlog work as the user. Keep the composer untouched.
- Name new runs and previously untitled chats from the first task. Respect user-provided and deliberately cleared titles.
- Add task links in the chat header and project Sessions table, make the project chip navigable and surface linked conversations with provenance on cards.
- Return references from existing board tools and explain them in bundled Skills.

## Capabilities

### New Capabilities

- `task-session-links` — identity, association history, title rules and literal submission in the current chat.

### Modified Capabilities

- `projects` — preserve navigable associations across reassignment and detachment.
- `project-kanban-board` — linked session presentation, panel actions, agent tools and guidance.
- `session-storage` — enforce stable identities, atomic admission, migration and replay.
- `http-api-contract` — negotiate bidirectional reads and Take into chat.
- `api-conformance` — verify link behavior, movement, literal input and compatibility over HTTP.
- `webui` — project and task links in chat and project session rows.

## Impact

Affects v1 OpenAPI, conformance, Python core, both session stores, server, bundled Skills, generated clients and WebUI. No new dependency or memory database change. Preserve Run history and existing board lifecycle rules. Defer message navigation, result entry for manual work, new permissions, automatic context injection and standalone link management.
