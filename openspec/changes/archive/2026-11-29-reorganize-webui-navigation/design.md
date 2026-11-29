# Design

## Context

`Shell` renders the primary links. `App` currently renders Integrations as its own `Page`. `System` already owns tab selection, keyboard navigation, and hash history. Its Memory tab can come from either the Memory API capability or a configuration snapshot.

## Goals

Reuse the existing integration forms and their request, save, and error handling within a single System page and tab panel.

## Decisions

- Reorder the gated links in `Shell`. Remove its Integrations link and availability prop. Keep the existing Agents, Skills, and Projects availability checks.
- Reserve the Integrations tab key in `System` and use the capabilities from the authenticated connection to make the tab available on the initial render. Insert it after Backends and put an available Memory tab right after it, including when Memory comes only from configuration. Continue to derive the remaining configuration tabs from the snapshot.
- Render the existing Integrations form content in the selected System panel. Use System's page header and keep the integration query, mutation, and authorization callback with the editor. Keep the generic configuration rows and their unavailable message out of this panel.
- Use the shared System hash route for selection and tab history. Replace the legacy hash through the existing history replacement helper so bookmarks open the same panel and Back moves to the preceding entry.

## Risks / Trade-offs

- Bookmark replacement must also update the rendered route because history replacement does not fire a hash-change event. Cover direct opens and history navigation in the existing route and app tests.
- Configuration-only Memory is discovered asynchronously. Cover the final tab order and check that resolving configuration preserves the selected Integrations panel.
