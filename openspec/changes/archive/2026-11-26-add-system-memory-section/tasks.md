# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Add `memory-scope-filter` discovery and the paired list and search parameters to `api/openapi.yaml`. Document exact matching, accepted combinations, cursor reuse, and filtering before limits. Add nullable `memory.path` to the managed configuration patch schema and update affected examples. Verify with `just api-lint`.
- [x] 1.2 Extend the HTTP-only conformance tests for exact list/search filtering, ID collisions across scope kinds, pagination and limits, deletion visibility, invalid combinations, and authentication. Gate exact-filter cases on discovery and use test data that proves filtering precedes the limit. Verify the cases execute against a supporting Python server in task 2.2.

## 2. Python configuration and memory adapter

- [x] 2.1 Regenerate affected Python API models. Wire `memory.path` into configuration defaults, file loading, environment overrides, effective provenance, and managed patches. Use a shared startup path resolver for regular CLI and server, and validate collisions before opening either database. Update the example TOML and AGENTS.md. Verify with configuration, CLI, and startup tests for default and custom paths, environment precedence, staged save and removal, alias and invalid target rejection, unchanged running stats until restart, and stub profiles.
- [x] 2.2 Implement exact binding selection in the shared memory query and SQLite list/search predicates, and advertise it only when the backing store supports it. Run focused store and server tests plus the capability-gated conformance cases from task 1.2 against a temporary SQLite-backed Python service. Verify existing contextual reads and soft deletion still pass.

## 3. System WebUI

- [x] 3.1 Regenerate WebUI API types with `just web-gen`. Add one Memory tab through the existing System layout and connect the shared path editor, running store diagnostics, and statistics. Verify tab and API gating, nullable and empty statistics, refresh, read-only configuration, and pending path behavior with System component tests.
- [x] 3.2 Add paginated browsing, scope kind and binding ID controls, bounded full-text search, the deletion visibility switch, and details with full text and metadata. Verify filtered request parameters, cursor reset and retry, stale-response handling, accessible states, and inert rendering with component tests.
- [x] 3.3 Add the confirmed soft-delete action for live entries. Verify with WebUI tests that success refreshes statistics and the current query, deleted entries remain inspectable when included, and both cancel and failure preserve the displayed record.

## 4. Integration verification

- [ ] 4.1 Run API lint, generated model and WebUI type checks, and the applicable Python and WebUI test suites. Exercise the browser workflow against a temporary regular server with scoped entries to verify searching, viewing, deleting and inspecting deleted entries, followed by a staged storage-path change and restart that leaves the original database intact.
