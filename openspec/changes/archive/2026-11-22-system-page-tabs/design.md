# Design

## Context

`System.tsx` loads the runtime overview and uses the shared `Page` action slot. `ConfigurationSection.tsx` owns the configuration snapshot, strong ETag, PATCH reconciliation, and editor. The generated API client already exposes startup sources and runtime disablement metadata. Backend option keys can be relative to the backend, with the owning ID supplied separately.

## Goals / Non-Goals

**Goals**

- Keep one configuration snapshot and editor for the whole System page so its notice, tabs and rows reflect the same server revision.
- Keep bookmarks and browser history in the shared routing model.

**Non-Goals**

- Backend enablement writes and API changes are deferred to a separate change.

## Decisions

1. **Use the System route to carry tab selection.** Extend the typed System route in `web/src/app/routes.ts` with an optional section key. Keep the default at `#/system` and encode section keys after the second hash, for example `#/system#backends`. Parse that suffix only on the System page route. Use the existing navigation helpers to push a history entry on activation. Resolve dynamic sections against the loaded snapshot and show System while a section is unavailable. Retaining the requested URL allows a later successful refresh to resolve that section. Component-only selection would limit navigation to the mounted page.
2. **Keep page-wide state mounted.** Reuse the existing configuration request, revision, PATCH reconciliation and editor logic at the System page level. Derive the list of sections and their indicators from that state. Share the existing override predicate between rows and indicators, including revision-matched PATCH results and the pending-value fallback. Count pending options by field presence so explicit null and identical masked values are included. Per-panel loaders would require shared coordination for the notice and edit revision.
3. **Group by section key and backend ID.** Use the first key segment for non-backend options and the explicit `backend_id` for backend options. Show the three named configuration tabs even with empty sections. Append other returned sections in key order. Keep copy in `strings.ts`, with descriptions for known sections and a short generic description for unfamiliar sections. Build backend groups from the union of configuration option IDs and runtime metadata IDs, joining disablement reasons by their exact ID. The runtime backend list continues to serve the overview and its readiness checks.
4. **Load startup sources independently.** Gate both configuration reads on `system-configuration`. Load sources on entry and on page Refresh, preserving the API order and distinguishing read/unread files from applied/unapplied non-file layers. Use the configuration snapshot's `managed_path` for the managed file note. An independent error state keeps the rest of System usable if source history cannot be loaded. A combined success state would couple these resources unnecessarily.
5. **Reuse the shared page actions and dialog behavior.** Use `Page.actions` with `IconButton` and `Tooltip` for Refresh. Keep a labelled horizontal tab list with visible focus and keyboard selection. Arrow keys and Home/End move focus, and Enter/Space activate the focused tab. Keep focus on the selected tab when activating within System, while page entry retains the existing title focus. Closing the editor returns focus to its trigger when available and to the selected tab if the trigger has been removed.

## Risks / Trade-offs

- A tab change or refresh could interrupt a save or lose the revision. Keep the editor and revision lifecycle at page scope and verify the existing save, conflict and masking behavior from the new layout.
- Long section names can crowd narrow viewports. Keep the tab strip keyboard reachable and ensure the selected or focused tab remains in view.
- Startup disablement describes runtime eligibility. Display the safe reason beside the backend group independently of its saved option values.

## Migration Plan

Deploy with the WebUI bundle. Existing System and backend detail bookmarks remain valid. Roll back by restoring the prior WebUI bundle. Configuration written through the existing editor follows the existing persistence rules.
