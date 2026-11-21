# Tasks

## 1. System tab navigation

- [x] 1.1 Extend the shared route table and carry the selected section through `App.tsx` into System. Verify encoded tab hrefs round-trip and existing System, backend detail, login and unknown routes retain their behavior.
- [x] 1.2 Add the accessible tab list and panels to System. Keep the runtime overview and backend readiness controls in the default panel. Verify initial selection, direct links, reload, browser Back and Forward, unknown sections and keyboard focus at a narrow viewport.

## 2. Configuration panels and editing

- [x] 2.1 Derive section tabs and descriptions from the existing snapshot and UI strings. Group backend rows and runtime metadata by backend ID. Test additional sections, equal option names on different backends, and disablement reasons for a backend absent from the runtime list.
- [x] 2.2 Keep a page-wide snapshot and editor, and derive tab indicators and the restart notice from the same row state. Update System and Playwright tests to verify pending removals, overrides, clearing indicators, save and read-only behavior, revision conflicts, masked values and keyboard focus return.

## 3. Configuration sources and Refresh

- [x] 3.1 Load startup sources with capability gating and render the source order, locations, read or applied statuses, precedence explanation and managed file note on System. Verify missing managed files, multiple explicit file layers, unsupported servers and isolated source errors in the System tests.
- [x] 3.2 Use the shared icon button and tooltip for Refresh in the header. Verify the accessible name, reload of supported data, and preserved tab selection.

## 4. Integration checks

- [x] 4.1 Run `just web-lint`, `just web-test`, `just web-build` and `just web-e2e`. Use `just web-shots` and inspect System, including the tab strip and header, at narrow and wide widths in both themes.
