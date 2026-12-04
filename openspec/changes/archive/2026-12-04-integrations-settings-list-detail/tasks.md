# Tasks

## 1. Route and System tab

- [x] 1.1 Add the typed integration detail hash in `routes.ts` and wire it through `App.tsx` and `System.tsx`. Extend the route and System tests to verify valid and malformed IDs, capability gating with and without configuration support, and the legacy bookmark redirect.

## 2. Integration list and editor

- [x] 2.1 Reuse the Backends split pane for Integrations with a separate width preference. Render accessible list links and text status from the shared catalog. Update integration tests to cover the initial selection prompt, active row, filtering, loading, empty and no-match results, missing IDs, and fetch retry.
- [x] 2.2 Mount the existing endpoint, Markdown, and write-only key controls for the selected ID. Update the shared catalog from successful saves and refresh it. Adapt the integration form tests to check set, replace and clear key, edit and clear instructions, validation feedback, and isolation of both unsaved values and late save results when switching entries.

## 3. Browser verification

- [x] 3.1 Add a browser flow for the full System page with Exa and Tavily that verifies keyboard selection, history Back and Forward, reload, and the stacked narrow layout. Run the System configuration browser tests for Backends regressions.
- [x] 3.2 Run WebUI lint, unit tests, and build. Review the Integrations tab with and without a selected row at wide and narrow widths in light and dark themes.
