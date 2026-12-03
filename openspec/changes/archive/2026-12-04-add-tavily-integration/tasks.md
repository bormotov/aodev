# Tasks

## 1. Tavily tools

- [x] 1.1 Add the async Tavily HTTP adapter with Bearer authentication, timeouts, body size limits, cancellation and sanitized failures. Verify with `httpx.MockTransport` and timeout fixtures that auth goes to the configured endpoint, redirects make no follow-up request, and HTTP errors, malformed or oversized bodies, and echoed credentials yield safe results and logs.
- [x] 1.2 Implement `tavily_search` and `tavily_extract` with strict arguments and bounded result mapping. Verify request JSON, limits, invalid arguments without outbound traffic, empty search, and partial and complete extraction failures in the focused adapter tests.
- [x] 1.3 Implement `tavily_research` with one task submission, bounded status polling and a capped report with sources. Use mocked transport and a controlled clock to verify request validation, a pending-to-completed sequence, truncation, provider failure, malformed status responses, deadline and cancellation. Assert that only one submission is made and polling stops when the call ends.

## 2. Catalog and operator workflow

- [x] 2.1 Register Tavily in the regular server catalog and adjust the Exa registration regression test to look up Exa by ID. Verify both definitions, endpoints, local names and model-visible tools, including `tavily_research`.
- [x] 2.2 Add `docs/skills/tavily-research.md` and document setup, key rotation and clearing, agent selection, tool arguments, partial extraction, and the Research wait and report in `docs/integrations.md`. Check that the sample explains which tool to use and how to cite sources, and exercise saving and loading it in the regular-server test.
- [x] 2.3 Add a regular-server API and turn test using a temporary SQLite store and mocked provider. Verify the default catalog entry, persisted key presence and Skill body after reopen, tool invocation and authorship, delivery of the Research report and sources in the same turn, on-demand Skill loading, coexistence with Exa, and absence of Tavily tools and Skill after clearing the key or removing the selection. Verify no key appears in API reads, turn data or model input.
- [x] 2.4 Verify the catalog-driven WebUI renders Tavily alongside Exa, saves Tavily's key and Skill, leaves the key field empty on reload and can select both providers for an agent. Cover this using the existing Integrations and Agents test fixtures.

## 3. Integration checks

- [x] 3.1 Run `just py-lint`, `just py-test`, `just api-lint`, and the WebUI Integrations and Agents tests. Run the HTTP-only integration conformance checks against the deterministic profile to verify the shared contract without contacting Tavily.
