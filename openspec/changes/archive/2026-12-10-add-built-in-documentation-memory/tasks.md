# Tasks

## 1. Documentation compiler and artifact

- [x] 1.1 Add the devtools build manifest selecting `README.md`, `AGENTS.md`, `docs/**`, `api/CONVENTIONS.md`, `web/README.md`, and `openspec/specs/**`, with file defaults and section overrides for mixed documents; verify every selected source is classified and `workspace/README.md`, changes, archives, and generated output are excluded.
- [x] 1.2 Implement Markdown selection and heading chunking with fenced-code preservation, repeated-heading occurrence indexes, and a title fallback for headingless documents; verify unit tests for nested headings, duplicate headings, code fences, and empty documents.
- [x] 1.3 Implement structural chunk IDs, content hashes, multi-audience records, and deterministic JSONL plus manifest emission; verify tests for text-edit ID stability, heading-rename and document-move ID changes, dual-audience single identity, and identical rebuilds.
- [x] 1.4 Implement build validation for unclassified chunks, invalid UTF-8, size limits, and recognized secrets; verify failing builds identify the source and never echo a matched secret.
- [x] 1.5 Add `just docs-memory` and `just docs-memory-check`, git-ignore the generated artifact directory, and wire generation into `just sync` and the package build; verify generation, freshness failure on stale output, ignored status, and artifact presence in a built wheel.
- [x] 1.6 Document the build commands, manifest ownership, and artifact lifecycle in `AGENTS.md`; verify the documented commands run as written.

## 2. Runtime documentation source

- [x] 2.1 Add memory origin, audience, document, and heading fields plus the documentation chunk and source models; verify domain tests for stored defaults and built-in invariants.
- [x] 2.2 Implement artifact loading into an in-memory FTS5 source with list, search, and get operations; verify tests for a valid load, missing or corrupt artifact degradation, and read-only source behavior.
- [x] 2.3 Compose the documentation source behind Memory with stored-only defaults, audience and origin selection, documentation ID resolution, read-only mutations, and no user database writes; verify service and store tests for each path.
- [x] 2.4 Add documentation availability and per-audience chunk counts to memory statistics while leaving stored totals, scope counts, and last write time unchanged; verify statistics tests with and without documentation.
- [x] 2.5 Document runtime source behavior, capability degradation, and rollback in `AGENTS.md`; verify the documented behavior against the runtime tests.

## 3. Memory tools and prompt

- [x] 3.1 Add the `audience` argument to `memory_search`, resolve documentation IDs in `memory_read`, and include origin, audiences, document, and heading in built-in results; verify tool tests for default stored search, user and developer search, and direct read.
- [x] 3.2 Reject `memory_update` and `memory_delete` on documentation IDs with the read-only error; verify tool error tests and that the source is unchanged.
- [x] 3.3 Append the compact documentation catalog to the trusted system prompt after Skill summaries and before the digest, and keep the digest stored-only; verify prompt tests for placement, counts-only content, stability across model requests, and absence without documentation.
- [x] 3.4 Update the built-in `using-memory` guide with audience selection, read-only status, catalog use, and the no-duplication rule; verify guide content tests and prompt assertions.

## 4. HTTP API and conformance

- [x] 4.1 Extend the OpenAPI schema with the `built-in-documentation` capability, Memory entry origin and audience fields, document and heading fields, origin and audience parameters, `409 memory_read_only`, and documentation statistics; run `just api-lint` and verify generated Web UI types are current.
- [x] 4.2 Wire HTTP list, search, detail, and statistics operations plus capability advertisement to the composed source; verify API tests for stored defaults, documentation selection, invalid filters, pagination, read-only mutations, statistics, and capability presence and absence.
- [x] 4.3 Add capability-gated conformance tests for documentation selection, fields, direct read, pagination, invalid filters, read-only mutations, and statistics; verify them against a supporting local server and verify the unsupported-server skip path.
- [x] 4.4 Update the API summary in `AGENTS.md`; verify operation names, parameter names, error code, and capability match the contract.

## 5. WebUI

- [x] 5.1 Regenerate WebUI API types and add the source selector, audience filter, and documentation list and search calls; verify component tests for stored default, documentation selection, filters, and the no-capability fallback.
- [x] 5.2 Render documentation rows and details as read-only with origin, audiences, document, heading, and timestamps, and show documentation counts separately; verify tests for the absent delete and edit actions and separate statistics.
- [x] 5.3 Keep Include deleted and exact-scope controls scoped to stored memory; verify switching to documentation ignores them and switching back restores the stored filters and first page.
- [x] 5.4 Run `just web-lint`, `just web-test`, and `just web-build`; verify the Memory panel in light and dark palettes.

## 6. Integration verification

- [x] 6.1 Run `just py-test`, `just py-lint`, `just api-lint`, `just web-test`, `just web-lint`, and `just web-build`; verify all pass.
- [x] 6.2 Start a regular server with the generated artifact and verify the capability, prompt catalog, stored-only digest, audience search and read, read-only mutations, statistics, and System Memory source filter end to end.
- [x] 6.3 Verify a built wheel loaded without the source repository serves the packaged documentation and degrades safely when the artifact is removed.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived specs and the generated documentation artifact behavior.
