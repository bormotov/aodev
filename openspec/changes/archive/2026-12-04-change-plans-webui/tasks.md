# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Add `change-plan-review`, typed proposal and preview schemas, and the session-only `status=all` filter to OpenAPI. Add examples for a linked proposal and a pending conflict. Verify with `just api-lint`, including regenerated system description where required.
- [x] 1.2 Extend capability-gated HTTP conformance tests for proposal fields, safe conflict and dependency signals, read-only preview, late conflicts, status history, cursor binding, reviewer access, and existing default filters. Verify the new cases against the enhanced Python server and retain base capability cases.

## 2. Python review reads

- [x] 2.1 Extend plan serialization and the session list query using existing stored records. Verify ordered projection and outcome keys, both successful decision responses, status pagination, and previously stored plans in the HTTP and SQLite tests.
- [x] 2.2 Implement scoped, read-only checks for current name and directory conflicts, including dependency propagation, unavailable checks, and no-follow traversal. Verify scoped collisions, hidden-target nondisclosure, unchanged filesystem and journal state on GET, and actual outcomes after a target changes.
- [x] 2.3 Wire enhanced detail and session history into the authenticated API and advertise the capability only when supported. Run the change-plan HTTP conformance and server plan suites, including existing apply, decline, and SSE tests.

## 3. WebUI plan reads and synchronization

- [x] 3.1 Regenerate WebUI types using `pnpm gen` in `web/`. Wire typed list and detail queries with capability gating, reviewer cache isolation, and local error handling. Verify generated types and test that older servers receive no plan requests.
- [x] 3.2 Implement open-session SSE and reconcile history, detail and pending state on events, reconnect, and expired cursors. Test submission around subscription, reconnect with and without a cursor, duplicate events, stale responses, and session switch cleanup.
- [x] 3.3 Add chat and session-row pending indicators from authoritative paginated pending data. Test multiple pending plans, plans beyond the first page, updates on decisions and focus, and normal session navigation during a plan read failure.

## 4. Review cards, decisions and audit

- [x] 4.1 Render agent-attributed cards with proposal fields, workspace and Skill links, advisory conflicts, unavailable checks, and disclosures for prompts and Skill bodies. Test all four item kinds, a backend-default model, both new and existing references, and inert markup.
- [x] 4.2 Wire bodyless Apply and Decline and explicit Resume application, with in-flight controls and authoritative error reconciliation. Test mixed and all-failed outcomes, decline persistence, safe residual directory display, concurrent decisions and lost responses, and the absence of automatic POSTs.
- [x] 4.3 Implement Applied change plans navigation and paginated list and detail routes with shared read-only audit content. Test direct reload, identity and approval time, unavailable and missing states, keyboard and drawer navigation, and audit access without the source session.

## 5. End-to-end verification

- [x] 5.1 Exercise a live proposal in chat with an authorized deterministic proposer, a conflict and independent success. Verify live card and sidebar indicators, a reload before decision, partial outcomes after Apply, a second plan remaining declined after reload, and reopening the first plan from audit.
- [x] 5.2 Run `just api-lint`, the targeted Python and HTTP suites, and WebUI generated-type, lint, test, and build checks. Verify keyboard operation and usable layout in desktop and narrow views.
