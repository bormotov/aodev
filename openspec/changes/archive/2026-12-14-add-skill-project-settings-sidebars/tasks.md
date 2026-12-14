# Tasks

## 1. Settings navigation

- [x] 1.1 Extend routes.ts, app dispatch and Shell highlighting. Test base links, encoded IDs and qualified references, malformed links and capability gates in route and app tests.
- [x] 1.2 Document both detail addresses in docs/web-ui.md and verify the examples round-trip through routeHref and resolveRoute.

## 2. Skills

- [x] 2.1 Standardize Skill catalog IDs as UUIDs. Preserve stored managed IDs and derive stable discovered IDs from origin, scope and canonical source identity. Test stability across refreshes and uniqueness across catalogs and project scopes.
- [x] 2.2 Compose Skills with BackendsLayout, dedicated width preference, labelled sections, filter and linked rows. Test group order, unsupported catalogs, namesakes, source labels, no matches and independent retry in Skills.test.tsx.
- [x] 2.3 Resolve the targeted catalog selection across pages. Test later-page links, missing records, interrupted lookups, retry and read-only detail boundaries.
- [x] 2.4 Move managed editing and relationships into the detail pane. Test draft retention, creation, cancel, save selection, deletion focus and installation review with catalog refresh.
- [x] 2.5 Document grouping in docs/web-ui.md and add a Playwright flow verifying keyboard selection, reload and Back across groups.

## 3. Projects

- [x] 3.1 Compose Projects with BackendsLayout, separate width preference and filtered workspace links. Test directories, later-page selection, retry, empty states and workspace changes in Projects.test.tsx.
- [x] 3.2 Bind ProjectForm and membership to the selected project. Test switching, feature gates, create, cancel, save, errors, confirmed deletion and related cache updates.
- [x] 3.3 Document project navigation in docs/web-ui.md and both layouts in docs/ui-guidelines.md. Add Playwright coverage for project history, narrow-screen focus and independent width persistence and reset across pages.

## 4. Integration checks

- [x] 4.1 Run just web-lint, just web-test, just web-gen-check, just web-build and just web-e2e and resolve regressions.
- [x] 4.2 Run just web-shots and review both screens at wide and narrow widths in both themes for wrapping, scrolling and selection visibility.
- [x] 4.3 Run just docs-memory and just docs-memory-check and verify indexed documentation is current.
