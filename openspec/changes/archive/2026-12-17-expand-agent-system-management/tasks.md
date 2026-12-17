# Tasks

## 1. HTTP contract and compatibility

- [x] 1.1 Define independent proposal settings, defaults and inheritance in OpenAPI. Regenerate models and clients and verify strict requests with HTTP conformance cases for pins and reset.
- [x] 1.2 Specify change-plan-edits, reviewer routes, typed operations, previews, events and outcomes. Document coexistence with legacy plans and run `just api-lint`.
- [x] 1.3 Add capability-gated HTTP tests for reviewer isolation, legacy decision rejection, immutable approval, stale targets, decline, history and event replay. Verify unsupported profiles skip these cases.

## 2. Permissions and inspection

- [x] 2.1 Resolve and persist both permissions through roles and agents. Test upgrade, restart, all four combinations, individual tool filters, stored ceilings and next-turn changes.
- [x] 2.2 Document settings and add role and agent controls. Verify inheritance, explicit false, reset and unsupported servers in WebUI tests.
- [x] 2.3 Classify HTTP operations, configuration and resource fields, tools and capabilities. Wire coverage checks into CI and prove missing policies, stale entries and unknown fields fail safely.
- [x] 2.4 Extend system_describe, system_list, system_get and system_get_config with catalog routes, roles, scoped assignments, defaults, effective values, session and project features and staged settings. Test pagination, hidden references and secret filtering.
- [x] 2.5 Bind system_self to actual turn resolution. Test overrides, disabled tools, delegation limits, safe reasons and the absence of inspection in propose-only turns.
- [x] 2.6 Update system guides and server reference. Verify identifiers and exercise beginner scenarios for inheritance, unavailable tools and proposal review.

## 3. Submission and review

- [x] 3.1 Extend submit_change_plan with strict creation and edit adapters for roles, agents and Skills. Test linked role assignment, reset, explicit pins and malformed references.
- [x] 3.2 Add workspace, project and session adapters. Test supported settings, scope boundaries and rejection of directory moves.
- [x] 3.3 Add backend, integration and managed configuration adapters. Test staged changes, restart indicators, secret rejection and host policy exclusions.
- [x] 3.4 Simulate affected state and validate authority. Test indirect self-escalation, partial execution, global grants, hidden assignments and propose-only diagnostics.
- [x] 3.5 Persist immutable review data, revisions and dependencies. Test migrations, restart, reviewer-only access, inert text, pinned exceptions and no submission effects on targets.
- [x] 3.6 Implement reviewer discovery, detail, notifications and decline. Verify HTTP isolation, pagination, replay and legacy compatibility. Document the extended review lifecycle.

## 4. Human decisions and recovery

- [x] 4.1 Bind approval to the exact reviewed plan and human actor. Test impersonation, replacement payloads, concurrent decisions, revoked permissions and missing agent approval tools.
- [x] 4.2 Implement conditional database edits and audit outcomes. Test changed membership, stale inheritance, dependency skips, independent success and restart recovery.
- [x] 4.3 Implement conditional managed configuration updates and journaling. Inject interruptions around writes and verify recovery preserves subsequent edits.
- [x] 4.4 Integrate both feeds in WebUI chat, pending and applied views. Document approval and rollback. Test safe diffs, conflicts, decline, approval and capability fallback in browser tests.

## 5. Integration verification

- [x] 5.1 Run `just py-lint`, `just py-test`, `just api-lint`, `just conformance-py` and affected capability profiles. Verify legacy creation and new edit flows together.
- [x] 5.2 Run `just web-lint`, `just web-test`, `just web-gen-check`, relevant `just web-e2e` cases, `just docs-memory` and `just docs-memory-check`. Confirm an inspected role exception changes only after human approval.
- [x] 5.3 Show qualified Skill references and retained exclusions in layered editors, and respect exclusions when offering automatic guides. Cover unassigned agents and guide exclusion in tests.
