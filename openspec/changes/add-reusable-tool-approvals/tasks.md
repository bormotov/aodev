# Tasks

## 1. Define the contract

- [ ] 1.1 Specify runtime-issued approval requests, authenticated answers, active listing, revocation and per-call attribution in OpenAPI. Run API lint and schema checks.
- [ ] 1.2 Add capability-gated HTTP tests for one-off and reusable answers, exact identity, policy precedence, active listing and revocation. Verify that structured informational answers cannot create approvals.

## 2. Implement approval reuse

- [ ] 2.1 Add durable approval state and call attribution through the ordered session migration. Test old history, restart, branch and worker isolation, session deletion and rollback.
- [ ] 2.2 Connect approval admission to client and native tool dispatch. Test user-only issuance, ineligible tools, tool-set removal and return, and revocation during a call.

## 3. Connect chat and verify

- [ ] 3.1 Regenerate API bindings and display approval choices, the active list, revocation and call attribution in chat. Exercise the flows with browser tests.
- [ ] 3.2 Document approval lifetime and precedence. Run Python and WebUI checks, HTTP conformance and documentation memory verification.
