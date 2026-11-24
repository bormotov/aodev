# Tasks

## 1. Contract and conformance

- [x] 1.1 After integrating `agent-scope`, add the `skill-references` capability, attachment schemas, and catalog metadata to OpenAPI and the shared examples. Generate Python models and WebUI types through the existing generators and verify with `just api-lint`.
- [x] 1.2 Extend HTTP-only conformance with capability-gated tests for managed paths, ordering, rename, legacy writes, replacement, and atomic failures. Verify collection against the shared operation IDs with `just api-lint` and exercise these tests in the integration run.

## 2. Reference model and storage

- [x] 2.1 Implement the canonical codec, scope matching, and legacy selectors in the domain. Cover escaped delimiters, noncanonical paths, duplicate managed names, and workspace and project identity in focused core tests.
- [x] 2.2 Update both stores and add the ordered SQLite migration with the existing verified backup flow. Test prior database versions, archived agents, legacy ordering, retained selectors, rename, atomic replacement, and deletion races. Update the attachment and rollback guidance in `AGENTS.md`.

## 3. Runtime and HTTP wiring

- [x] 3.1 Produce selectable catalog paths through the shared scope logic and resolve the ordered attachments in live CLI and server turns. Verify same-name shadowing, explicit fallback, sibling isolation, catalog and live identity agreement, and lost and restored files in discovery and runner tests.
- [x] 3.2 Wire qualified and legacy fields through Agent and Skill operations. Verify mixed-list round trips, scope changes, missing retained references, archived agents, and unchanged session behavior in server tests.

## 4. WebUI

- [x] 4.1 Add the capability-gated unified Agent attachment picker and retain support for legacy servers. Verify scope labels, paginated selection, retained missing references, unchanged PATCH behavior, and a managed-only server in component tests.

## 5. Integration checks

- [x] 5.1 Run `just api-lint`, `just py-lint`, `just py-test`, and `just conformance-py`, plus WebUI lint, tests, and build. Verify that a re-opened migrated agent and a new agent can each use the expected Skill in a follow-up turn.
