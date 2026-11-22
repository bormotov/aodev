# Tasks

## 1. Shared HTTP contract

- [x] 1.1 Define Agent operations, schemas, `agents` discovery, and Problem codes in `api/openapi.yaml` and `api/schemas/`. Update `api/CONVENTIONS.md` and add validated Agent examples. Verify with `just api-lint`.
- [x] 1.2 Define both strict session creation forms, deprecated inline fields, and the additive session response fields. Update the session examples and document defaults, archived agents, and historical null snapshots. Verify with `just api-lint`.
- [x] 1.3 Add capability-gated black-box Agent and session reference tests in `api/conformance/`, with independent checks that legacy session creation still works. Verify HTTP-only test collection and operation coverage with `just api-lint`.

## 2. Store behavior

- [x] 2.1 Add paginated Agent listing to the store interface, SQLite, and memory. Verify page limits, stable order, archived records, and continuation after a rename or archive in store tests.
- [x] 2.2 Add managed name conflict checks and atomic partial updates alongside archival and session creation. Verify duplicate create and rename, name reuse after archive, competing writes, and compatibility with historical duplicates and implicit inline successors in store tests.
- [x] 2.3 Match `listSessions` filters against persisted agent references and preserve historical matches. Verify legacy rows whose historical filter key differs from the durable reference and verify current rows in store tests.

## 3. Python HTTP implementation

- [x] 3.1 Generate Python contract DTOs and wire Agent routes to the shared store with bearer protection, paging, validation, and Problem mapping. Verify lifecycle and failure cases in server tests.
- [x] 3.2 Route by-reference creation through `create_for_agent`, preserve the inline branch and its defaults, and map session responses from persisted references and snapshots. Verify both forms, mixed-field rejection, model bindings, filtering, and resumed sessions after archival in server tests.
- [x] 3.3 Advertise `agents` in regular and conformance servers when the feature is present. Update repository guidance and verify discovery in both profiles.
- [x] 3.4 Regenerate WebUI API types from OpenAPI and verify `just web-gen-check` and the existing WebUI test suite.

## 4. Integration verification

- [x] 4.1 Run `just api-lint`, `just py-lint`, and `just py-test`, then run `just conformance` against the Python server in conformance mode. Verify the Agent capability tests execute and the existing legacy session tests pass.
