# Design

## Context

See `proposal.md` for the motivation. `System.tsx` mounts `IntegrationsEditor` when the Integrations tab is active. The editor maps the full `GET /integrations` response to mounted forms. Each entry already carries the endpoint, linked Skill body, and safe credential status. The agent editor shares this catalog query. Backend selection already uses the typed hash router and a responsive split pane.

## Goals / Non-Goals

Use the existing integration read and merge-patch contracts for the System editor. The server defines the built-in catalog, and System edits settings for entries in that catalog. Agent attachment remains a separate multi-selection flow.

## Decisions

1. **Keep selection in the route.** Add an integration detail route to `routes.ts` and render it through the existing System page in `App.tsx`. Carry the integration ID into `System.tsx` with the active tab and handle hash/history transitions alongside backend routes. A link restores the selection after reload. The tab-level hash is the entry point with no selection. Use the existing ID parser, whose allowed pattern matches the integration contract. Preserve legacy bookmark replacement and the global unauthorized handler.
2. **Share layout and keep row data specific to each catalog.** Generalize the split pane in `BackendsLayout.tsx` and its responsive styles to accept the pane labels and a per-tab width preference. Retain the existing backend preference key. Reuse the backend list's visual and keyboard conventions for integration links, with existing localized credential status text and an accessible current marker. The filter narrows the visible rows independently of selection. Use text feedback for credential status so color is supplementary.
3. **Derive list and selected settings from one catalog.** Keep the shared query keyed to the connected server. Resolve a selected ID after the list loads successfully. Read the selected entry's details from the existing list representation, which already includes the fields in the editor. This keeps navigation responsive and lets the agent picker and System use the same data.
4. **Bind editable fields and saves to the integration ID.** Mount a single form keyed by the selected integration. On navigation, visiting an entry starts from its saved values and a blank key input. Use the existing merge-patch behavior for the endpoint, Skill, and key. On success, reconcile the submitted ID in the shared catalog using the response and invalidate for refresh. Reset the saved form's baseline from the response and retain its success notice while it remains selected. Scope feedback to the initiating form and keep in-flight updates tied to their submitted IDs.

## Risks / Trade-offs

- A late catalog read can carry an older status → reconcile successful saves with the shared query and revalidate so the updated entry is visible without a reload.
- Navigation can leave an unfinished draft behind → keep drafts local to the open detail. The existing explicit Save action commits changes and switching entries starts a fresh form.
- Shared layout changes affect Backends → keep the existing Backend route, width preference, and action controls covered by its regression tests.

## Migration Plan

Ship the updated WebUI through its usual build. Existing integration links and persisted configuration work with the new UI. The previous WebUI build can be restored using the same API and data.
