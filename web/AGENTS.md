# WebUI development

- A pure client of the HTTP API. No server-side coupling to `py/` or `rs/`.
- Must work unchanged against a single-host server and a cluster.
- Follow [the WebUI guidelines](../docs/ui-guidelines.md) for new pages and shared controls.
- Do not show or require node-level concepts unless the API exposes the optional node dimension.
- TypeScript, React, Vite and pnpm live in `web/`, with Node pinned in `.node-version`.
  Use Biome, Vitest/Testing Library and Playwright for checks. Generate API types from
  `api/openapi.yaml`; never edit them by hand. Fix contract gaps in `api/` first.
- `just web-install`, `web-gen`, `web-gen-check`, `web-dev`, `web-build`, `web-test`,
  `web-lint`, `web-e2e` and `web-shots` are the web workflow entry points.

## Routing and shared components

- Hash routes have one source of truth in `web/src/app/routes.ts`: a declarative `ROUTE_TABLE`
  (first match wins), `resolveRoute(hash)` into the typed `Route` union, `routeHref(route)`, and
  `pushRoute`/`replaceRoute`. Add or change a route there instead of parsing hashes in components;
  `#/sessions` remains an alias for the landing route, and `#/new/<project-id>` preselects a project
  on the New chat form. Startup and landing redirects use `replaceRoute` so Back does not revisit a
  redirecting entry.
- Everything authenticated renders inside `web/src/app/Shell.tsx`. The shell owns the skip link,
  banner header, navigation and main landmarks, the fixed header and the responsive sidebar.
  Wide-screen collapse persists in `localStorage` under `aodev.sidebar`; on narrow screens the
  sidebar is an overlay drawer that closes on Escape, overlay activation or navigation and restores
  focus to the menu button. Connection and sign-in screens stay outside the shell.
- Pages use `web/src/app/Page.tsx`, which provides the title, optional breadcrumbs and actions, the
  scrollable `.page-content`, and an optional `.page-footer` that is omitted entirely when absent.
  Focus moves to the first `[data-autofocus]` element (for example the chat composer), otherwise the
  page title; pass `focusKey` when a mounted page changes destination. Keep the chat composer in the
  footer, and auto-scroll `.page-content` rather than the window.
- Shared visual primitives live in `web/src/components/ui.tsx` (`Button`, `IconButton`, `Card`,
  `StatusDot`, `Badge`, `KeyValueList`, `EmptyState`). Menus, popovers, tooltips and confirmation
  dialogs live in `web/src/components/overlays.tsx`. Style shared controls with the CSS custom
  properties in `web/src/style.css` and keep UI copy in `web/src/strings.ts`.
- Use `FormActions` for final controls and `InlineActions` for compact local controls from
  `components/actions.tsx`. Put the filled primary action first, use `optOut` for the neutral
  last action, and use `ActionButton` when a familiar icon can replace a narrow label.
  Use `ConfirmDialog` for irreversible actions and keep form handlers in the feature.
- Use the shared `Switch` in `components/ui.tsx` for independent on/off settings such as backend
  enablement, memory filters, project options and agent settings. Keep multi-item
  selection (agent Skill, integration and memory-tool choices; multiple-answer question options),
  Markdown task lists, OpenSpec task checklists and external document checkbox content as
  checkboxes; keep single-choice radio groups and one-off actions as radio buttons and buttons.
  Switch labels own the setting text, while hints, validation and save timing stay with the
  surrounding form. For inherited settings, keep override indicators and Reset as separate sibling
  controls. The chat text composer uses adjacent Send and Send in new branch buttons.
  Send and Enter retain ordinary command handling, while the branch button submits literal text.
  Use `ChatSubmissionActions` from `features/chat/ChatActions.tsx` for the paired Send and
  Submit answers controls. Enter in a question field submits to the current request.
- When adding, changing or removing a configurable relationship or direct membership,
  follow the [settings relationship guidelines](../docs/ui-guidelines.md#settings-relationships)
  and update both sides in the [settings relationship map](../docs/web-ui.md#settings-relationship-map).

## Review

Run `just web-lint`, `just web-test` and `just web-gen-check`. Use `just web-e2e`
for browser flows and `just web-shots` for visual review. See the
[WebUI reference](../docs/web-ui.md) for session navigation and capability gates.
