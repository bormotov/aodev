# Proposal

## Why

Skills and Projects currently place editors and potentially long lists in a single column. Users lose sight of the selected item and its neighbours while editing. Agents and Integrations already keep navigation beside the settings.

## What Changes

- Give Skills and Projects a secondary list pane beside the selected item, with filtering, resizing, linked selections and a stacked layout on narrow screens.
- Keep Managed Skills, Project Skills and Disk Skills as labelled groups within one list. Preserve origin labels, independent pagination and read-only boundaries.
- Keep Projects as one list for the active workspace. Show the selected project's existing form and membership alongside it.
- Retain creation, installation review, confirmed deletion, capability gates and existing page links.
- Use UUIDs for Skill IDs across managed and discovered catalogs. Preserve stored IDs for managed Skills and derive stable IDs for discovered Skills from their source and scope.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui` — define list navigation and detail states for Skills and Projects, including grouped Skill selection.

## Impact

WebUI routes, shell navigation, Skills and Projects screens, shared layout usage, strings, tests, UI documentation, and Python server Skill discovery/catalog ID generation. Existing API fields suffice; no new dependencies, response fields, Rust changes or changes to chat navigation or attachment pickers.
