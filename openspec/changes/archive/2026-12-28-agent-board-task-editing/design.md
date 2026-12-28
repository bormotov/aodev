# Design

## Context

The board tools in kanban_tools.py bind the session project. Adding currently forwards only creation ID, title and description. The store already supports typed creation and type-only HTTP edits. The existing approval runtime can suspend a call and recover pending requests, but authorize currently looks up reusable grants before examining eligibility. Both chat loops can skip approval when a handler is missing. The generic approval UI displays the tool label and disappears after resolution.

## Goals / Non-Goals

Let agents propose edits from interactive project chats. Make the reviewed text, user decision and committed values inseparable. Preserve ordinary approvals, ask_user, manual board operations and scenario history. Exclude user-facing board editing, bulk edits, automatic merges and reusable edit grants.

## Decisions

### Separate proposal preparation from execution

Extend project_board_add with the supported task_type enum derived from the active server's existing creation rules. Omitted type and explicit task are equivalent. Reuse the current project binding and creation ID rules.

Register project_board_update only where an authenticated interactive approval can be delivered. Both single and group chat paths resolve the canonical registered tool before approval. Enforce requires_approval and disable reusable eligibility. Skip grant lookup as well as issuance. Missing handler, participant, board or review support must fail closed even if execution bypasses normal registration. Never expose an unguarded update through BoardTool.invoke.

Validate a strict object containing card_id, reason and a nonempty subset of title, description, task_type. Reject unknown inputs, invalid values and effective no-ops. Distinguish omitted description, null and text. Enforce the board's existing type gates. Treat reason as display text only. Teach the editing Skill to read the card first and turn the relevant exchange into one short phrase in the user's language, without copying the full transcript.

### Generate one immutable preview

Prepare before publishing tool_approval.requested. Bind the authoritative snapshot and exact candidate values to the runtime request and its opaque preview ID. Persist before notification after checking the revision again. Use standard-library difflib.unified_diff separately for title, type and description in stable order, with fixed field headers and context lines. Represent null, empty strings, trailing newlines and control characters unambiguously. Preserve original values for the write. Render plain text and line classes only. Neither the model nor the client supplies the diff.

A plain ask_user answer conveys information only. Use the existing authenticated tool approval answer endpoint. The preview ID ties acceptance to a specific preview and blocks accidental approval by an older generic client. It is not a substitute for authentication. Require the ID for allow_once, permit deny without it and reject mismatched supplied IDs. Reject preview IDs on ordinary answers. Preserve existing non-edit request and response behavior.

### Commit an approved edit atomically

Use optimistic concurrency per card. Holding a mutex through a human decision would block independent work and would not protect against another process. Begin a short transactional write only on decision. In memory use the same atomic boundary for all card writers. SQLite uses a conditional revision update in the session database transaction.

The in-memory adapter supports the basic board and card operations needed to prepare and resolve reviews. Board launches and their scenarios remain in SQLite.

1. Resolve an already answered request first for deterministic replay. Otherwise verify caller, live turn, exact request, preview, project binding, enabled board, current access and type eligibility.
2. Denial closes the request without a write to the card. Approval requires the reviewed revision. Apply only validated persisted values and increment the revision once.
3. Commit the successful request resolution, result receipt and one board.updated event together. Close all other pending reviews for that card's previous revision as stale in the same transaction. Route every direct mutation including type change, take and finish through the same invalidation logic. Metadata changes to another card do not interfere.
4. After commit notify affected turns across sessions, resolve their waiters and reconcile from durable state if notification races registration. Do not hold multiple turn locks while notifying. Map stale to failed plus edit_outcome stale. Wake the losing agent with a conflict, never a successful admission.
5. Return the committed receipt as the exact tool result. Do not dispatch a second mutation through the normal post-approval invoke path. Deduplicate using request and tool call identity. A lost response, cancellation after commit or restart cannot apply the patch again.

Serialize cancellation and approval on the pending request. A nonpending request cannot authorize new work. Disabling the board or losing access closes outstanding edits without applying them. Reject stale submissions with the existing closed-request conflict. A fresh proposal always needs another user decision.

### Recover decisions in chat

Keep the pending-only listing intact. Add a capability-gated, cursor-paged terminal review resource under the session so history survives reload independently of live streams. Return request, turn, participant and tool-call IDs, preview and terminal outcome. Page by resolution time with request ID as a deterministic tie-breaker. Reconcile by request ID and position by turn and call in the transcript. Follow existing authorization and session retention, avoiding extra project disclosure through foreign IDs. A disabled or unknown preview renderer must not expose generic Allow controls for the proposal.

Reuse FormActions with the primary Apply changes button first on the left and neutral Reject in optOut on the right. Use the same reading and tab order on narrow layouts. Preserve focus, draft and independent group requests. Do not autofocus acceptance or bind it to composer shortcuts. After a decision keep a read-only comparison with its outcome. Reconcile errors against pending and terminal reads before retry.

## Risks / Trade-offs

- Reuse or unattended dispatch could bypass confirmation. Test both chat loops, injected grants, missing handlers, direct invocation and noninteractive turns.
- Review data can include arbitrary text. Escape it, keep reason out of card and launch content, avoid logging transcripts and never truncate changes silently.
- An edit can race launch admission. Read a consistent card snapshot at launch and preserve admitted inputs and prior results. Never rewrite a running session.
- A stale form may still be visible before notification. The conditional write remains authoritative even after a lost event.

## Migration Plan

The session SQLite schema is currently 48. Allocate the next ordered version at implementation. Add per-card revision starting at 1 and immutable creation title and nullable creation description, backfilled from existing values. Retain creation_task_type. Persist typed review data linked to the owning request and session, indexed for pending reviews by project, card and revision. Keep history independent of mutable card values. Legacy approvals have no preview. Memory database is unaffected.

Verify the WAL-consistent original-version backup, preserve existing backups and test fresh, populated, interrupted and multi-version upgrades. Deploy additive API and server support before consuming the capability. Older clients may deny but cannot approve unseen edits. For rollback stop the service and restore the verified original backup with matching code. Document loss of later session database writes in docs/storage-migrations.md.
