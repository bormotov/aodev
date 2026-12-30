# Tasks

## 1. Calendar dates across the HTTP boundary

- [x] 1.1 Update v1 OpenSpec schema sources and examples for optional nullable created with format date in summary, state, archive and detail. Check resolved schemas and regenerate the installed system description as needed for `just api-lint`.
- [x] 1.2 Extend HTTP-only openspec conformance fixtures and tests for quoted and unquoted dates, archive prefix differing from creation, unknown dates and summary/detail parity. Verify the enabled profile exercises these assertions.
- [x] 1.3 Regenerate Python API models and share date handling across reads. Add unit tests for native dates, quoted dates, missing values, invalid dates, timestamp rejection and continued listing of unaffected changes. Run `just py-lint` and `just py-test`.
- [x] 1.4 Regenerate clients with `just web-gen` and check every OpenSpec date consumer. Use a validated calendar-date type when generated types only express strings. Test legacy omissions, invalid input and stable display across time zones. Run `just web-gen-check`.

## 2. View conventions and shared components

- [x] 2.1 Replace the identical-flow rule in docs/ui-guidelines.md with Project view and Session view definitions, priorities, common behavior, accessibility, adaptive layouts and review expectations. Check Board and OpenSpec examples against both hosts.
- [x] 2.2 Separate project and session compositions with shared data and content helpers. Test capability gates, compatibility errors, refresh, active deep links and session-only event and command wiring.

## 3. OpenSpec Project view

- [x] 3.1 Build the sidebar-style Current and Archived navigator. Test independent collapse, keyboard selection, filtering, counts, name hints, archive identity, date ordering, ties and undated rows.
- [x] 3.2 Integrate resizable list-detail panes with narrow stacking. Test saved sizing, independent scrolling, selection, Back, reload, empty results and one list failing independently.
- [x] 3.3 Render metadata, progress, copy and refresh controls, artifact tabs and delta selection. Test skipped and missing artifacts, safe Markdown and a single read-only Tasks rendering with sections and nested checkbox states.
- [x] 3.4 Scope prose wrapping and table and code overflow to the reader. Add browser coverage for long tokens, independently scrollable wide content and no page overflow. Verify project browsing never selects a chat or offers turn commands.

## 4. OpenSpec Session view

- [x] 4.1 Register missing Material Symbols and map commands centrally. Convert navigation and action controls to buttons while preserving readable resource names. Test icon-only command rendering, localized titles, accessible names, focus hints and disabled explanations.
- [x] 4.2 Cover list, detail, archive, copy, refresh and return by keyboard in the panel. Verify correct single command submission, agent-turn indicator, live refresh and retained chat context in browser tests.
- [x] 4.3 Update docs/web-ui.md and visual fixtures for both contexts. Run `just web-shots` and inspect wide and narrow layouts, icon recognition, focus and long content in both themes.

## 5. Integrated verification

- [x] 5.1 Run `just api-lint` and `just conformance-py` with OpenSpec enabled. Confirm date cases actually run and responses match generated clients.
- [x] 5.2 Run `just web-lint`, `just web-test`, `just web-gen-check` and relevant `just web-e2e` flows. Verify shared Board and panel navigation remain intact.
- [x] 5.3 Run `just docs-memory` and `just docs-memory-check` for indexed guidance. Check the final diff with `git diff --check`.
