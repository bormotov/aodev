# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Extend api/openapi.yaml with capability discovery, strict group creation, ordered membership, recipients, pending turns, attribution and message-scoped cancellation. Specify cancelled partial answers and readable pre-dispatch cancellations separately from pending work. Document `409 answers_pending` for both submission versions and run `just api-lint`.
- [x] 1.2 Add capability-gated HTTP conformance cases for valid and invalid creation, repeat agents, role isolation, defaults, targeting and single-agent compatibility. Verify collection and skips against a server without the capability.
- [x] 1.3 Add controlled HTTP cases for ordered handoff, failure, stream attribution, approval waits and queue reads. Verify one stored question links to multiple turns and Stop current advances the queue.
- [x] 1.4 Test both submission versions over HTTP during group generation and approval waits, including a single selected recipient. Verify `409 answers_pending` leaves history and selection unchanged, approvals and stops still work and single-agent `session_busy` behavior is unchanged.
- [x] 1.5 Exercise Stop all during streaming and approval over HTTP. Re-read history and outcomes after retry to verify one cancelled partial answer when text exists, no output from cancelled queued participants, closed approvals and no effect on later messages.

## 2. Membership and storage

- [x] 2.1 Extend core membership and role resolution. Unit test bounds, name normalization, stable IDs and separate grants for two participants using one agent.
- [x] 2.2 Migrate SQLite membership and selection state with verified backup. Document recovery and test failure rollback, repeated opens and preservation of legacy roles, history and checkpoints.
- [x] 2.3 Implement atomic creation and admission in both stores. Run parity tests for invalid final members, competing submissions, ordered defaults and one shared input.
- [x] 2.4 Serialize handoff and Stop all in both stores. Atomically retain visible partial text marked cancelled, close waits, cancel queued entries and release the reservation. Test rollback, retries and cancellation before dispatch without a start time or execution snapshot.
- [x] 2.5 Reconcile interrupted group turns and queued entries in both stores. Verify repeated recovery preserves completed answers and recipient defaults, releases reservations and leaves no group work eligible to resume.

## 3. Context and execution

- [x] 3.1 Filter sibling contributions in participant_context before author labeling. Capture provider requests for repeated agents, tools, resumed waits and the next question to verify isolation and later visibility.
- [x] 3.2 Apply the same view to history accounting, summaries, recall and caches. Test forced compaction across hidden answers and unchanged single-agent prompts.
- [x] 3.3 Adapt TurnRunner to resolve each actor and snapshot settings at dispatch. Test one active turn, setup and inference failures, per-turn overrides and absence of peer-triggered runs.
- [x] 3.4 Bind waits and stops to the originating message and participant. Test Stop current discards uncommitted text and advances. Race Stop all against completion, handoff and approval resolution. Verify one terminal outcome, no late writes and no execution from a late approval.
- [x] 3.5 Check group membership and unfinished answers atomically at admission, including handoffs. Test that competing user sends fail before mutation while approval answers, structured input and stops remain available.
- [x] 3.6 Preserve delivery and defer processing of system and cross-session input. Test arrivals during approval stay out of subsequent participant prompts and summaries, then process once in order after completion, Stop all or restart cleanup.
- [x] 3.7 Reconcile groups before restoring single-agent waits at startup. Restart during generation, approval, structured input and after an answer commits before resumption. Verify interrupted turns fail with `server_restarted`, queued turns are cancelled, stale requests close, committed results remain and a new send succeeds. Confirm single-agent waits still resume.
- [x] 3.8 Wire creation, submission, reads and cancellation through HTTP and advertise support. Document admission, stop scopes, deferred input and recovery in docs/sessions.md. Run the new conformance cases including literal v1 and parsed v2 input.

## 4. WebUI

- [x] 4.1 Regenerate the client from OpenAPI and verify `just web-gen-check`.
- [x] 4.2 Extend NewChat with ordered participant and role controls. Test duplicate agents, invalid names, the four-agent limit and unchanged single-agent requests.
- [x] 4.3 Add recipient selection, named replies and errors, approval attribution and both stop controls. Test empty selection, remembered subsets and busy behavior in component tests.
- [x] 4.4 Keep the group draft editable while disabling button and keyboard sends. Test draft retention on `409 answers_pending`, edits during submission, usable stop and approval controls and unchanged single-agent sending.
- [x] 4.5 Reconcile streams, history and queue state on terminal events and reconnect. Browser-test reload during approval, fast handoff, failure and Stop all. Verify partial text appears once with a cancelled marker and queued cancellations have no answer.
- [x] 4.6 Test reconnect after restart in the browser. Verify stale waits clear, the draft remains and sending works again. Check group and single-agent layouts and update chat usage documentation.

## 5. Integration checks

- [x] 5.1 Run `just py-lint`, `just py-test` and `just conformance-py` with relevant role and approval profiles. Verify group tests execute on the enabled server.
- [x] 5.2 Run `just web-lint`, `just web-test` and `just web-e2e`. Check the full comparison flow and legacy chats.
- [x] 5.3 Run `just docs-memory` and `just docs-memory-check` for indexed documentation and validate the change with `openspec validate add-multi-agent-chats --strict`.
