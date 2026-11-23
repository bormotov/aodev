# Tasks

## 1. Shared HTTP contract

- [x] 1.1 Add Skill, SkillCreate, SkillPatch, and SkillPage schemas, five operations, capability documentation, and Problem codes to OpenAPI and shared schemas. Add validated examples and update api/CONVENTIONS.md. Verify with just api-lint.
- [x] 1.2 Extend Agent response/create/patch schemas with skill_ids and session agent snapshots with captured skills, using additive response fields and strict request rules. Verify examples cover empty and populated attachments and legacy snapshots with just api-lint.
- [x] 1.3 Add HTTP-only capability-gated conformance cases for lifecycle, pagination, authentication, whitespace name conflicts, invalid writes, attachments, archived references, and immutable captures. Verify collection without product imports and that every tested operationId exists through just api-lint.

## 2. Store support

- [x] 2.1 Add store protocol methods for managed Skill creation, atomic callback patching, and bounded cursor pagination with typed name conflicts. Implement both stores and verify focused tests for concurrent create/rename, disjoint patches, full strip whitespace semantics, stable pagination, and legacy duplicate preservation.
- [x] 2.2 Verify attachment/deletion and session creation races in both stores. Add focused regression tests for rejected multi-field agent changes and deletion blocked by archived references, and confirm existing schema version 7 databases reopen without migration or history changes.

## 3. Server and generated consumers

- [x] 3.1 Generate Python DTOs from the contract and implement protected Skill handlers, capability reporting, request validation, Location headers, and Problem mapping. Verify server tests cover each operation and validation/conflict outcome against schemas.
- [x] 3.2 Wire skill_ids into Agent create/patch and response mapping and captured skills into all session response paths. Verify server tests cover omitted, empty, null, duplicate, and unknown attachments and sessions created before and after shared Skill edits or deletion.
- [x] 3.3 Regenerate WebUI API types with just web-gen and verify just web-gen-check and just web-build. Update AGENTS.md with HTTP Skill operations, capability, and managed naming conventions, and verify documentation matches the contract.

## 4. Integration acceptance

- [x] 4.1 Run the conformance suite against the Python server's deterministic profile with and without bearer authentication. Verify Skill tests pass when advertised and skip on implementations lacking the capability, and existing Agent/session conformance still passes.
- [x] 4.2 Run focused core/store/server tests, just py-lint, and just api-lint. Verify generated files are current and the delivered behavior matches every delta scenario.
