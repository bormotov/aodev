# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Define the optional capability, role lifecycle, references, defaults, strict layered requests and provenance responses in OpenAPI. Document omission, reset and legacy behavior with examples and pass `just api-lint`.
- [x] 1.2 Add HTTP-only capability-gated tests for lifecycle, uniqueness, pagination, archival blockers, malformed writes and restore collisions. Verify collection and skips on unsupported servers.
- [x] 1.3 Add conformance cases for empty settings, legacy omissions, pinning, reset and role reassignment. Regenerate server and web types and pass `just web-gen-check`.

## 2. Domain and persistence

- [x] 2.1 Define role IDs, optional membership and typed sparse settings in core. Test exclusions of model, prompt, backend and step limit, precedence and identical-value pins.
- [x] 2.2 Move creation defaults to a server catalog with context-aware Skill selection. Test each default against existing form fixtures, new items, unresolved references and deterministic ordering.
- [x] 2.3 Add transactional persistence and upgrade fixtures. Verify active and archived records migrate once by difference including explicit off, failed catalog discovery, restart, rollback and later equal-value pins.
- [x] 2.4 Implement role and reference operations. Test assignment versus archive races, cross-workspace blockers, duplicate independence, active names and restore conflicts. Document upgrade and backup recovery.

## 3. Server and execution

- [x] 3.1 Wire authenticated routes, validation, capability discovery, compatibility mapping and generated responses. Pass lifecycle and legacy conformance cases.
- [x] 3.2 Resolve one snapshot per turn for HTTP, CLI and delegated execution. Test mid-turn changes, resumed sessions, project Skills, integration-provided Skills, memory policy, delegation and unavailable tools.
- [x] 3.3 Document scope intent and current execution limits. Verify disabled server features stay unavailable even with explicit grants and no workspace eligibility changes occur.
- [x] 3.4 Preserve managed Skill deletion conflicts for explicit agent and role selections, including archives, with atomic checks and HTTP conformance coverage for reset, exclusions and release defaults.

## 4. WebUI and operator guidance

- [x] 4.1 Add role navigation, editor, assignment selector, duplication, archive blockers and restore. Test hidden archived rows, conflict handling and unsupported-server fallback.
- [x] 4.2 Build a reusable accessible switch and layered rows with fixed reset space. Verify keyboard toggles, explicit off, matching pins, scalar reset and narrow layouts.
- [x] 4.3 Connect both editors to server defaults and sparse saves. Test named and empty role columns, draft preservation, role removal, paginated group operations and reset all.
- [x] 4.4 Add worked architect, developer, tester, reviewer, project manager and researcher examples. Verify each illustrates assignment and exceptions. Run `just docs-memory` and `just docs-memory-check` for indexed material.
- [x] 4.5 Align role creation with the shared catalog layout and render each Boolean inheritance layer as a labelled switch, with parent layers disabled and the final layer editable.
- [x] 4.6 Reuse catalog list-entry styling for roles and move Duplicate and Archive/Restore actions to the bottom of the role detail editor.

## 5. Integration verification

- [x] 5.1 Pass `just api-lint`, `just py-lint`, `just py-test`, `just conformance-py` and affected capability profiles including memory.
- [x] 5.2 Pass `just web-lint`, `just web-test`, `just web-gen-check` and relevant browser tests. Inspect desktop and narrow screenshots for alignment, contrast and reset behavior.
