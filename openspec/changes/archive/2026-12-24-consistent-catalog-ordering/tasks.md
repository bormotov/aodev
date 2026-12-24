# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Add the capability and optional sort parameter to OpenAPI for all seven operations in the HTTP delta. Document comparison, cursor reuse, missing anchors, errors and unchanged defaults in API conventions. Regenerate system information and run `just api-lint`.
- [x] 1.2 Add capability-gated HTTP tests with fixtures whose IDs and names sort differently. Verify default order, scope filtering, numeric and case ties across pages, invalid sort and unknown anchors. Confirm existing default-order tests still run without the capability.

## 2. Python server and storage

- [x] 2.1 Implement shared natural ordering and cursor traversal. Unit-test Unicode case folding, long digit runs, leading zeros, equal names, absent anchors and final pages.
- [x] 2.2 Support name queries for agents, roles, role references, projects and managed Skills in both stores. Verify parity under archive and workspace filters and check that only requested Skill bodies are loaded.
- [x] 2.3 Apply name ordering to disk and contextual Skill catalogs after eligibility checks. Test pagination with duplicate names across scopes and unchanged resolution precedence.
- [x] 2.4 Wire query validation and capability advertisement. Run `just py-lint`, `just py-test` and `just conformance-py` with affected profiles and confirm each supported operation exercises the new cases.

## 3. WebUI directories

- [x] 3.1 Regenerate the client with `just web-gen`. Gate sorted queries and isolate cache keys by order and scope. Test older servers, continuation requests and invalidation on rename. Run `just web-gen-check`.
- [x] 3.2 Extract the Skills display comparator and cover numeric order, case, locale, fallback labels, stable ties and unchanged input arrays in unit tests.
- [x] 3.3 Audit Skills and native/MCP integration views, Agent and Role forms and relationship pickers. Apply shared ordering and test groups, merged pages, filtering, creation, bulk actions and retained submission order.
- [x] 3.4 Apply the same rule to agent, role, project, backend and model directories and their selectors. Verify defaults, archived groups and selected identities in component tests.
- [x] 3.5 Verify directory and picker order in browser tests with out-of-order fixtures and run `just web-lint`, `just web-test` and relevant `just web-e2e` cases. Refresh indexed documentation with `just docs-memory` and verify with `just docs-memory-check` if affected.
