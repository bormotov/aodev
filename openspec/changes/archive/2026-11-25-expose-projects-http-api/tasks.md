# Tasks

## 1. Shared HTTP contract

- [x] 1.1 Define project operations, DTOs, location and Problem responses in `api/openapi.yaml` and `api/schemas/`. Add examples of directoryless creation, directory clearing and conflicts. Verify with `just api-lint`.
- [x] 1.2 Define capability discovery, project selectors and membership on sessions, and contextual catalog schemas with origin and qualified reference examples. Verify that old session and Skill examples still validate with `just api-lint`.
- [x] 1.3 Regenerate the Python DTOs and Web API declarations from the contract. Verify generated output with the repository's generation checks, including `just web-gen-check`.

## 2. Project records and HTTP operations

- [x] 2.1 Add workspace-scoped project pagination, update and delete in both stores. Test name comparison, legacy duplicates, workspace isolation, persistence and racing writes against both stores.
- [x] 2.2 Add capability-gated routes, bearer handling, validation and workspace-relative directory mapping using the project registration rules. Verify success and Problem responses with HTTP tests for strict input, missing and inaccessible directories, containment, conflicts and unchanged state after rejection.
- [x] 2.3 Add capability-gated project lifecycle conformance tests and document configured workspace fixture inputs. Verify the lifecycle cases against a configured Python server using only HTTP.

## 3. Project sessions

- [x] 3.1 Wire `project_id` into both creation paths and all session representations. Test projectless and pre-existing sessions, invalid and out-of-scope references, no inline-agent side effects on failure, and both outcomes of a project deletion racing with session creation.
- [x] 3.2 Filter sessions by stored project before pagination and combine with the existing agent filter. Verify across page boundaries in both stores and add HTTP conformance checks for membership responses, immutable membership and deleting a project after the last session is removed.

## 4. Contextual Skill catalog

- [x] 4.1 Add the protected metadata listing and resolve its selectors with the existing workspace and agent scope rules. Test origin and project labels, directoryless fallback, distinct same-name entries, pagination, selector errors and visibility after editing or deleting projects.
- [x] 4.2 Make currently offered contextual references available to Agent writes through the shared discovery and eligibility checks. Test attachment by a newly emitted reference and verify that current definitions apply to subsequent project turns while retained legacy references and the existing listing operations still work.
- [x] 4.3 Extend the documented fixture with workspace and project Skills and add HTTP conformance coverage for selector combinations, labels, qualified references, paging and live project edits. Verify it against the configured Python server.

## 5. Integration verification

- [x] 5.1 Update the repository API guidance with Projects support, workspace setup and the new capabilities. Run `just api-lint`, Python checks, disk-free `just conformance-py` and the new conformance cases against the configured workspace fixture. Verify that existing clients can still use unscoped sessions and the existing Skill listings.
