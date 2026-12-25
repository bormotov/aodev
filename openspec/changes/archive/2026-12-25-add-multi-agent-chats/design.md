# Design

## Context

See proposal.md for motivation. The current Session schema caps session_participants at two. NewChat holds one agent selection and TurnRunner resolves a singular agent participant. The stores already track per-participant context, and participant_context.py projects a shared log. Existing createTurn and ordinary v2 submitSessionInput return one running Turn with a Location. Approval requests already identify their participant.

## Goals / Non-Goals

Preserve one active turn, one transcript and current stream semantics. Keep queue ownership independent of browser connections. Limit isolation to conversation context. Shared project resources and external tool effects remain shared. Leave command parsing, worker delegation and branch behavior outside group scheduling.

## Decisions

### Keep identity separate from agent configuration

Use ordered membership records with stable IDs, trimmed names and per-member role references. Reuse existing eligibility checks under the creation transaction. Compare names by case folding. Store a group name independently of later agent edits. Key role resolution, grants, caches, waits and event attribution by session and participant. An agent ID alone collides when the same definition is selected twice.

Extend the existing membership array under the advertised capability. The first agent supplies legacy singular fields for compatibility only. Preserve the author-derived list independently. Use the existing single-agent request for one selection in NewChat. A parallel group-only endpoint would duplicate listing, history and streaming semantics. Regenerate clients because strict readers may enforce the previous array bound.

### Admit one execution at a time

Persist the accepted ordered recipient IDs against the user message and retain the latest selection per session. Commit input, first running turn and waiting entries atomically. Use (session, message, participant) as the unique dispatch key. Waiting entries have no start time or fabricated execution snapshot. Precreating running turns would violate the active-turn constraint.

Serialize admission, completion and cancellation per session across entry points. At terminal commit, claim the next participant and publish its active ID in the same transition, or release the session. Resolve settings for each new actor at start and record setup errors on that actor's turn. Keep the original message link for every turn. Apply explicit message overrides independently to each selected execution. Keep v1 literal handling and v2 command parsing ahead of ordinary message scheduling. Reject recipient targeting on commands without changing the remembered set.

### Distinguish new messages from ongoing work

Count agent memberships, even when several refer to one agent or only one recipient was selected. In groups, check for unfinished answers under the same session lock as admission in both submission versions. Return `409 answers_pending` for new user messages throughout execution, approval and structured input waits, and handoffs. Reject before appending input or updating recipients. Preserve existing single-agent admission and `session_busy` behavior. Route stop requests and answers to existing waits independently.

Keep normal delivery and attribution for system and cross-session input. Track arrivals during a group response by their existing delivery identities and defer processing until the queue closes. Exclude deferred records from the current answers' context, including continuations and summaries. On completion, cancellation or restart cleanup, release them to the normal processing path in delivery order without changing the remembered recipients. A blanket session write lock across inference would also block approvals and delivery.

In the current Python implementation, cross-session input is represented by the durable ordered delegation result envelopes. They remain undelivered while any turn owns the parent session and are admitted after the group reservation is released in their existing sequence. Add a separate durable inbox for system-originated input because no system delivery path currently exists. Its opaque delivery ID is the idempotency key; each record stores the session, text, source identity, and monotonically ordered receipt sequence. Receiving input appends the inbox record even while the session is busy. Draining is serialized with turn admission, runs only while the session has no active group work, and consumes each record exactly once. The drained record becomes an internal user input authored by its system source and uses the session's last accepted recipient selection; it never changes that selection. A restart leaves inbox records pending and startup drains them only after group reconciliation. The inbox is internal and does not add an HTTP operation. System deliveries preserve order within their own source; delegation results preserve their existing independent sequence.

### Stop current or stop all

Stop current uses `cancelTurn` for the named execution. Close its waits, discard uncommitted partial text under existing rules and allow the next selected participant to run. A failed turn also allows handoff.

Serialize Stop all with handoff and approval resolution by session and originating message ID. Check that the message still owns the queue. Block further dispatch and capture only the active turn's visible text streamed since its last committed output. In one store transaction, persist any such text once with a cancelled marker, cancel the active turn, close pending approvals and input requests, mark every waiting entry cancelled and release the reservation. Preserve prior answers. Never create an empty answer or persist private reasoning as visible output.

Publish the committed outcome and signal the running worker to stop. Reject late writes using the original execution identity. A retry reads the existing outcome without affecting a newer message. Keep cancelled queue entries readable by message and participant outside `pending_turns`, with no execution start time or snapshot. Deleting them would lose the distinction between an unselected participant and one cancelled before dispatch.

### Release interrupted groups on restart

Before restoring continuations or accepting submissions, reconcile unfinished group work transactionally. Fail interrupted active turns with `server_restarted`, close outstanding requests, mark queued entries cancelled and release reservations. Keep terminal outcomes, committed answers and recipient defaults. Skip group continuations even when an input answer committed just before interruption. Repeating cleanup must leave a released chat ready for new messages. Preserve normal durable wait recovery for single-agent sessions.

### Filter by input identity

Join contributions through their producing turn to the shared user message. Before projecting history for the current answer, exclude sibling turn output from the same input. Preserve the shared question even though it carries the first turn ID. Include the actor's own tool batches on subsequent calls. A simple transcript cutoff would lose those batches.

Use this view for labels, sizing, compaction, history-derived recall and cache reuse. Keep summary boundaries before excluded contributions so the next question can recover peer answers. Invalidate incompatible cached prefixes. Test both first and subsequent requests against captured provider input, including after a wait.

### Recover through HTTP

Read active_turn_id, the corresponding Turn and pending_turns from the session and turn resources. Resolve names by membership ID. Follow existing turn streams, refresh session and history at terminal events and reconnect, and reconcile by message and turn IDs when a fast participant finishes before subscription. A browser-driven send loop would lose work on disconnect.

Keep the editable draft separate from group send availability. Disable button and keyboard submission while the group has active or waiting answers. Keep stop controls and applicable approval actions enabled. Clear only an accepted draft, preserving later edits. On `409 answers_pending`, retain the draft and refresh queue state. On reconnect replace streamed partial text with its persisted version and distinguish cancelled answers from cancellations before dispatch. Clear stale waits and re-enable sending when the server confirms the queue has closed.

## Risks / Trade-offs

- A completion racing Stop all could start another answer → serialize both operations and check the cancellation fence before dispatch.
- A crash could replay a tool call → reconcile group reservations before the single-agent wait recovery pass and test restart immediately after an answer commits.
- Duplicate agents could share authority accidentally → exercise grants, approval reuse and private context with two memberships referencing one agent.
- Older clients may assume a pair → preserve single-agent payloads and ship regenerated WebUI support alongside group capability advertisement.

## Migration Plan

Use the existing verified backup and transactional SQLite migration policy. Replace any single-agent uniqueness constraint with membership and order constraints. Preserve original IDs, role order, history, checkpoints and active links. Give existing chats an implicit sole recipient and no pending work. Mirror semantics in memory. Verify repeated opens and failed migration rollback. Enable the capability after server and client checks. For rollback, disable new group creation, drain active work and preserve the upgraded database before restoring the verified pre-upgrade backup with the previous release. Later writes require reconciliation.
