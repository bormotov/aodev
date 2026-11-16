# Tasks

## 1. Routing and startup

- [x] 1.1 Introduce a shared hash route table and resolver, preserving login fragments, deep links and `#/sessions` compatibility; verify route and malformed-id tests including reload and not-found.
- [x] 1.2 Implement guarded root lookup, history replacement, retry and 401 handling while preserving protected credential verification; test sessions present, empty, failure, retry, navigation races and Back behavior.
- [x] 1.3 Move session creation to the new-chat page and persist the last successfully used backend with an available fallback; test creation, fallback and existing configuration options.

## 2. Shared shell and session navigation

- [x] 2.1 Add CSS design tokens and shared Button, IconButton, Card, StatusDot, Badge, KeyValueList and EmptyState primitives; verify their accessible rendering and light/dark styling in component tests.
- [x] 2.2 Implement Page composition, landmarks, skip link, focus management, fixed header and optional footer; test page transitions, footer collapse and focus behavior.
- [x] 2.3 Move chat, session and not-found views into the shell without losing composer state, transcript auto-scroll or streaming recovery; update and run their component tests.
- [x] 2.4 Implement wide sidebar collapse persistence and narrow overlay drawer with keyboard dismissal and focus restoration; verify with responsive component tests.
- [x] 2.5 Group and filter loaded sessions by local calendar date while retaining paging, rename and delete; test fixed-clock midnight, timezone and grouping boundaries, filtering and limited-search messaging.
- [x] 2.6 Document the shell, Page API and route-table convention in AGENTS.md; verify the documented interfaces match the implementation.

## 3. System and backend pages

- [x] 3.1 Track most recently completed API request outcomes centrally without exposing credentials, retaining global 401 handling; test success, HTTP and network failures and concurrency ordering.
- [x] 3.2 Add System snapshot with manual refresh, timestamps, failure states, connection information and optional Vite build metadata; test using API example fixtures, including partial refresh failure and absent values.
- [x] 3.3 Add backend cards and detail route with breadcrumbs and manual Check on both pages; test optional node, successful and failed readiness, request errors and missing backend.

## 4. Integrated verification

- [x] 4.1 Add axe Playwright integration as a dev dependency and scan shell and System, failing on serious or critical violations; verify the scan executes against the conformance server.
- [ ] 4.2 Extend Playwright coverage for login to latest session and composer focus, empty database, System and backend navigation, reload, drawer and unknown route; run the full WebUI end-to-end suite against `aodev serve --conformance`.
- [x] 4.3 Run `just web-test`, `just web-lint`, and `just web-build`, and resolve regressions; confirm existing chat and authentication behavior remains covered.
