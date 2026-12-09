# Proposal

## Why

Work that belongs to a session's project has no place next to the conversation. The project board lives on a separate page, nothing shows what the session's project offers, and a board changed by another session or by an agent only appears after a reload. A second pane on the session page, whose open state and tab belong to the session and whose data updates arrive as session events, gives that work a home and becomes the base for later project-aware panels.

## What Changes

- Add a second pane to the session page with one tab per project-scoped tool. Each tab declares the session context and server capabilities it requires. A tab whose requirements are unmet is unavailable, and the panel offers no control when no tab is available.
- Store on the session whether its panel is open and which tab it shows. The state is readable with the session and changeable through the session merge patch. New and upgraded sessions start closed with no tab, and closing the panel keeps the tab.
- Move the project board into the panel's board tab and remove the separate project board page with its routes. Card links become session-scoped (`#/sessions/<id>/panel/board/cards/<card>`), and the selected card stays in the address.
- Record one durable `board.updated` event for the board's project on every successful board mutation, in the same transaction as the mutation, and deliver it through the session event stream to every session of that project.
- Advertise a new `session-panel` capability and extend the v1 contract additively: `panel` on `Session`, `panel` in the `updateSession` merge patch, and `board.updated` in the session event union.
- Update the WebUI guidelines, review screenshots and the schema notes in `AGENTS.md`.

## Capabilities

### New Capabilities

- `session-panel`: the session side panel — its stored open state and tab, tab availability, panel links, durable panel data update events delivered to a project's sessions, and the panel's layout and accessibility.

### Modified Capabilities

- `project-kanban-board`: the dedicated board view becomes the session panel's board tab, card links become session-scoped, the separate board page is removed, and the board layer records `board.updated` events.
- `webui`: the conversation header offers a panel control instead of a board link.
- `http-api-contract`: `Session` exposes `panel`, and `updateSession` accepts it on implementations advertising `session-panel`.
- `http-api-server`: session resources reflect the stored panel state and apply the `panel` merge patch.
- `session-storage`: session panel state and board change events are durable in both stores.
- `api-conformance`: session patch coverage includes panel state, and the suite covers board change events.

## Impact

Extends the v1 contract (`api/openapi.yaml` and the `session`, `session_event` and `info` schemas), core protocols and domain types, both session stores with a new schema version and its backup and rollback notes, the server composition and the session event stream, and the WebUI routes, chat page and Projects feature. The board's HTTP operations and agent tools are unchanged. Existing deployments gain the panel through capability discovery; a server that does not advertise `session-panel` offers no panel, and the removed board page is not replaced for it. No new dependencies.
