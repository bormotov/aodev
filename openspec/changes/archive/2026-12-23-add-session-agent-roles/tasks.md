# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Run `just sync` and follow the contract change workflow. Document capability discovery, both creation schemas, Session fields, defaults and errors in OpenAPI. Verify with `just api-lint`.
- [x] 1.2 Add capability-gated HTTP tests alongside test_sessions.py and test_agent_roles.py for both modes, duplicate and overlapping IDs, empty defaults, malformed requests, unknown and archived roles, atomic failure and immutable assignments. Verify collection and skips on older servers.
- [x] 1.3 Cover create, list, get and rename after global membership changes, archival and restoration. Verify the tests assert separate sources, unavailable IDs and unchanged agent configuration.

## 2. References and migration

- [x] 2.1 Add immutable role IDs to core Session and store creation interfaces. Test empty defaults for legacy callers, branches and delegated sessions.
- [x] 2.2 Implement ordered reference storage and atomic validation in memory and SQLite using the migration workflow. Run shared store tests for deduplication, concurrent archival, failed creation, deletion and session isolation.
- [x] 2.3 Test verified backup, migration failure, upgrade and reopen using existing database fixtures. Assert prior history survives and new assignments persist without copying role values.

## 3. Resolution and authority

- [x] 3.1 Extend turn settings capture with normalized positive Skill and integration grants before agent pins. Test overlapping sources, conflicting choices, unrelated permissions, automatic guides and registry edits between turns.
- [x] 3.2 Use the captured selection throughout Skill loading and tool assembly. Verify with runtime tests for duplicate registrations, disabled tools, missing credentials, project scope and unavailable roles.
- [x] 3.3 Carry Skill provenance through prompt assembly and durable continuation. Inspect recorded model inputs before and after pause, edit, restart and resume. Assert precedence, unchanged history and unchanged prompts without session roles.
- [x] 3.4 Keep assignment fields outside agent tools and change plans. Test rejected attempts through submission, plan edits and application with no stored changes.
- [x] 3.5 Document additive grants, explicit pins, precedence and restoration in docs/agent-roles.md. Check the example against the resolver tests.

## 4. Session endpoints

- [x] 4.1 Wire both creation paths, error mapping and batched session reads. Verify server tests for missing IDs, archived roles, implicit agents and strict PATCH rejection.
- [x] 4.2 Advertise session-roles and run the new HTTP tests against Python. Document creation, reporting and empty branches in docs/sessions.md and verify the example response against conformance.

## 5. New chat

- [x] 5.1 Regenerate the WebUI schema with `just web-gen` and verify `just web-gen-check` passes.
- [x] 5.2 Add the accessible read-only membership and multi-select to NewChat.tsx. Extend NewChat.test.tsx for pagination, remembered agents, stale responses, switching agents, project selection and older servers.
- [x] 5.3 Submit only selected extras and handle rejected roles. Verify browser tests for keyboard selection, refresh without automatic retry and successful chat creation. Check the picker at narrow and wide widths and document its use in docs/agent-roles.md.

## 6. Integration checks

- [x] 6.1 Run `just py-lint`, `just py-test` and `just conformance-py` with applicable capability profiles. Confirm the new cases execute on a supporting server.
- [x] 6.2 Run `just web-lint`, `just web-test`, relevant `just web-e2e` coverage, `just docs-memory` and `just docs-memory-check`. Verify all checks pass.
