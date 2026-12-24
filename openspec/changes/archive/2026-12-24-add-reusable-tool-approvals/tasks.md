# Tasks

## 1. Define the contract

- [x] 1.1 Specify runtime-issued approval requests, authenticated answers, active and pending listing, revocation and per-call attribution in OpenAPI. Run API lint and schema checks.
- [x] 1.2 Add capability-gated HTTP tests for one-off and reusable answers, exact identity, policy precedence, active listing and revocation. Verify that structured informational answers cannot create approvals.

## 2. Implement approval reuse

- [x] 2.1 Add durable active approval and pending request state plus call attribution through the ordered session migration. Test old history, restart expiry, branch and worker isolation, session deletion and rollback.
- [x] 2.2 Connect approval admission to client and native tool dispatch. Test first-answer-wins recovery, cancellation and restart expiry, user-only issuance, ineligible tools, tool-set removal and return, and revocation during a call.

## 3. Connect chat and verify

- [x] 3.1 Regenerate API bindings and display approval choices, the active list, revocation and call attribution in chat. Exercise the flows with browser tests.
- [x] 3.2 Document approval lifetime and precedence. Run Python and WebUI checks, HTTP conformance and documentation memory verification.
