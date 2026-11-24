# Tasks

## 1. Contract and conformance

- [x] 1.1 Add `agent-scope`, `Info.active_workspace_id`, and nullable Agent `workspace_id` to the OpenAPI contract and shared schemas. Document list eligibility, scope merge-patch behavior, and the existing Problem responses for invalid scope and ineligible session selection. Regenerate Python DTOs and WebUI types and verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Extend `api/conformance/tests/test_agents.py` with capability-gated HTTP coverage for global defaults, validation without partial writes, and workspace scope creation, editing, listing, and selection. Exercise the checks with and without an active workspace and keep them runnable against an external base URL.

## 2. Server and persistence

- [x] 2.1 Resolve the active workspace in server composition, reusing an explicit context ID or the catalog's opaque canonical-root scope ID for the configured fallback. Expose it through `getInfo` and document fallback identity and no-workspace behavior. Verify the same root keeps its ID across restarts and different roots produce different IDs, including roots without Skills.
- [x] 2.2 Update the Agent DTO mapper and create and patch handlers to validate and persist `workspace_id` with omission and null semantics. Verify through HTTP that the field round-trips, invalid writes leave all fields intact, and existing global rows remain global after reopening SQLite.
- [x] 2.3 Update the store protocol and both stores to apply eligibility before pagination and inside `create_for_agent`. Pass the resolved workspace from the HTTP handlers and reuse `agent_not_found` for ineligible selections. Verify pagination, eligible archive behavior, and concurrency with scope edits. In a shared-store HTTP test, verify listing and new selection across two workspaces and a workspace-free context, and read and resume an existing chat after the agent's scope changes.

## 3. WebUI

- [x] 3.1 Wire the active workspace from connection info into `Agents.tsx`. Add the labelled Global and Workspace choices to Agent settings and use the generated request fields. Extend `Agents.test.tsx` for create, reopen, clear, unrelated edits, no workspace, and older server compatibility.
- [x] 3.2 Update the shared Agents and New chat query identity and invalidation, and guard remembered selection in `NewChat.tsx`. Verify with WebUI tests that switching workspace drops stale results, out-of-scope and archived agents cannot be submitted, and an eligible remembered choice on a later page is retained.

## 4. Integration

- [x] 4.1 Run `just py-test`, `just conformance-py`, `just web-test`, and `just web-build`. Confirm the active-workspace conformance run from task 1.2 passes, and inspect the Agent settings dialog in light and dark themes with the workspace choice available and unavailable.
