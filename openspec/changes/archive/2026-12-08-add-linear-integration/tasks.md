# Tasks

## 1. Linear GraphQL transport

- [x] 1.1 Add `py/packages/server/src/aodev_server/linear.py` with a `LinearTool` base that posts one GraphQL document with variables to `<endpoint>/graphql`, sends the personal key as the raw `Authorization` header, uses 5-second connect and 15-second I/O timeouts, caps decoded responses at 2 MiB, disables redirects and environment proxies, and never retries. Verify with `httpx.MockTransport` tests for URL, header, JSON body, timeout settings, redirects, malformed and oversized bodies, and exactly one outbound request.
- [x] 1.2 Add bounded argument, cursor, identifier and response-text helpers plus safe failure classification for GraphQL `errors`, HTTP 401/403, 429, 5xx, other 4xx, timeouts and invalid envelopes. Verify tests assert fixed diagnostics, one server error record, no upstream message or key in results/logs/events, key echo redaction and no retry after any failure.

## 2. Linear read tools

- [x] 2.1 Implement `linear_list_teams` and `linear_list_users` with limit 1-50 (default 20), opaque cursors of at most 512 characters, ordered provider results, bounded nested workflow states and labels for teams, and `next_cursor` only when another page exists. Verify tests cover default and explicit limits, cursor propagation, empty results and invalid arguments without outbound traffic.
- [x] 2.2 Implement `linear_list_issues` with team, project, assignee and workflow-state UUID filters, a 200-character text query mapped to case-insensitive title/description matching, archived inclusion, `updatedAt` ordering and bounded issue summaries. Verify tests assert the GraphQL filter and variables, empty matches, pagination, archived default, response limits and malformed filter rejection before networking.
- [x] 2.3 Implement `linear_get_issue` for UUIDs and identifiers such as `ENG-123`, with a bounded description and up to `comment_limit` comments (default 10, maximum 20) containing author, body, timestamp and URL. Verify tests cover the default comment limit, a custom limit, bounded text, a missing issue mapped to a safe not-found failure and argument validation.
- [x] 2.4 Implement `linear_list_projects` with archived inclusion, limit 1-50 (default 20), opaque cursors and bounded project summaries. Verify tests cover the default limit, pagination, empty results and invalid arguments without outbound traffic.

## 3. Linear write tools

- [x] 3.1 Implement `linear_create_issue` with required team ID and title, optional bounded description, assignee, state, project, priority 0-4, up to 20 label IDs and parent issue, sending only supplied fields and reporting the created issue summary. Verify tests assert the mutation and variables, validation before networking, text limits, successful mapping and `success: false` as a safe failure with no retry.
- [x] 3.2 Implement `linear_update_issue` with a required issue value and at least one changed field, preserving omitted fields, allowing `assignee_id: null` to clear the assignee and rejecting an empty change set. Verify tests assert the mutation variables, empty-update rejection without networking, successful mapping and `success: false` as a safe failure with no retry.
- [x] 3.3 Implement `linear_add_comment` with a required issue, nonblank body of at most 20,000 characters and optional parent comment ID, returning the created comment identity, URL and creation time. Verify tests assert the mutation and variables, body and parent validation, successful mapping and `success: false` as a safe failure with no retry.

## 4. Catalog and turn contributions

- [x] 4.1 Register `linear` with display name Linear and default endpoint `https://api.linear.app`, registering operation keys and model-visible names for all eight tools. Verify the catalog test asserts the definition, endpoint, operation keys and tool classes, and update the Tavily catalog assertion that currently enumerates only Exa and Tavily.
- [x] 4.2 Add a regular-server API and turn test using a temporary SQLite store and mocked Linear transport. Verify the catalog exposes Linear, the key persists across reopen without being returned, a selected ready connection contributes all eight tools with integration authorship, an optional managed Skill loads on demand, an unready or unselected connection contributes neither tools nor guide, and no key appears in API reads, turn data or model input.
- [x] 4.3 Verify Linear reuses the existing credential lifecycle: changing the endpoint origin clears the key, a same-origin endpoint edit preserves it, explicit null clears it, and an encrypted key is stored beside the database. Cover this through the existing integration-service tests or a Linear-specific case, and confirm no migration or credential-format change is introduced.

## 5. Automatic using-linear guide

- [x] 5.1 Add `py/packages/server/src/aodev_server/built_in_skills/.agents/skills/using-linear/SKILL.md` with instructions for resolving IDs, reading before writing, confirming consequential changes, citing issues, handling untrusted issue text, respecting rate limits and never exposing the key. Verify a skill-discovery test finds `using-linear` as a built-in Skill at `/!/using-linear` and the body names all eight Linear tools.
- [x] 5.2 Add `using-linear` to `GUIDE_SKILL_NAMES` and make `resolve_turn_capabilities` offer the guide automatically when the turn registry contains Linear tools and the backend is tool-capable. Verify tests cover guide availability with Linear tools, no guide without Linear tools, no guide for tool mode `none`, no managed Skill being created, and an effective direct or managed `using-linear` Skill taking precedence.
- [x] 5.3 Update the bundled `configuring-integrations-and-capabilities` Skill to state that a ready Linear selection supplies `using-linear` without a saved attachment. Verify the text by review and by the existing built-in guide tests.

## 6. Documentation and integration checks

- [x] 6.1 Update `docs/integrations.md` with Linear setup, personal API key creation and read/write/team permissions, the eight tools, pagination and rate limits, the automatic `using-linear` guide, write safety, and the explicit absence of OAuth, MCP, webhooks and delete/archive operations. Verify every documented tool name and argument matches the implemented specs.
- [x] 6.2 Run `just py-lint` and `just py-test` and fix failures in the touched server and core tests, including catalog, credential, guide and adapter cases. Confirm the full Python suite passes.
- [x] 6.3 Run `just api-lint` and `just web-gen-check` and confirm the OpenAPI contract, generated API types and WebUI remain unchanged because Linear uses the existing catalog surface.
- [x] 6.4 Run the existing HTTP-only integration conformance profile to confirm the shared integrations contract still passes without contacting Linear.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived result and that `openspec/specs/linear-integration/spec.md` contains the final requirements.
