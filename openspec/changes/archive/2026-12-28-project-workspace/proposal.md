# Proposal

## Why

People need to see work across a project and launch a task before any chat exists. The narrow session panel works alongside a conversation but hides the horizontal flow of the board and makes related sessions hard to reach.

## What Changes

- Open a project from its sidebar name or Board shortcut. Preserve session-first startup and the Projects editor.
- Offer Board, Sessions and OpenSpec according to project settings. Show agent names in Sessions and reuse the OpenSpec reader at full width.
- Keep the compact board. Add three horizontal columns in the project view with concise cards, inline expansion, icon actions and links to recent or active sessions.
- Extend board and history reads with session activity and titles. Use one Run dialog in both views with explicit participant selection from the project and chat defaults from the panel.
- Use local Material Symbols for board actions and existing settings pencils.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell` — independent project links and disclosure, routes and tab restoration.
- `webui` — project session list and consistent icon controls.
- `project-kanban-board` — full and compact views, card links, inline history and shared launch dialog.
- `openspec` — project-level access to the existing reader.
- `http-api-contract` — optional linked session summaries and enriched history.
- `api-conformance` — HTTP coverage for ordering, activity, availability and compatibility.

## Impact

OpenAPI, HTTP fixtures, Python board reads in both stores and server, generated clients, WebUI navigation, views and tests. Local SVG assets avoid a runtime dependency or external font request. No schema migration or Rust work is planned.

Exclude drag and drop, a task viewer dialog, a dedicated task page or drawer, Results tab, OpenSpec redesign and new streaming infrastructure.
