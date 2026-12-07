# Proposal

## Why

The conversation header currently spends scarce space on a backend badge and
prefixes the agent and project names with "Agent" and "Project" labels, so the
identity information users scan for is visually noisy and the header is taller
than it needs to be. Users also cannot jump from a conversation to the project's
Kanban board even when that board is enabled, forcing a detour through the
Projects screen. Tightening the header and adding a board shortcut improves
scanning and navigation without changing any underlying data.

## What Changes

- Remove the backend badge from the conversation header. The per-turn backend
  selector in the composer stays, and Details still reports the session backend.
- Show the agent chip as the agent name only (drop the visible "Agent" prefix).
- Show the project chip as the project name only (drop the visible "Project"
  prefix) and give the project name a `title` attribute of "Project" so the
  category stays discoverable on hover.
- When the session's project has Kanban board enabled and the connected server
  advertises `project-kanban-board`, show a board icon link (from the existing
  icon set) immediately after the project name that opens the project board
  route, with an accessible label naming the project.
- Preserve existing behavior for unavailable projects, projectless and legacy
  sessions, and servers that do not support boards.

## Capabilities

### New Capabilities

<!-- None: this refines existing WebUI behavior. -->

### Modified Capabilities

- `webui`: the "Compact conversation header", "Conversation identity and
  details", and "Show a session's project" requirements change to remove the
  header backend badge, use unlabeled agent and project chips, and add the
  optional project board shortcut.

## Impact

- `web/src/features/chat/Chat.tsx`: header actions, chip rendering, icon import.
- `web/src/features/projects/useProjects.ts`: reuse `supportsProjectBoard` and
  `projectWorkspaceId` (no behavior change).
- `web/src/style.css`: styling for the project board icon link.
- `web/src/features/chat/Chat.test.tsx`: update header identity assertions.
- No API, conformance, or backend changes. The UI only reads the existing
  optional `Project.board_enabled` field and the existing project board route.
