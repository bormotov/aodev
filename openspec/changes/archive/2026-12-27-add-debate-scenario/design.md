# Design

## Context

Board launches derive behavior from task type. Ideas supplies independent collection and saved results. Review supplies repeated serial turns but advances automatically. Debate needs a durable wait even when no turn is executing. See proposal.md for motivation.

## Goals / Non-Goals

Keep the server authoritative for phase transitions, identity, pause ownership and publication. Preserve ordinary group chat, Ideas and Review. Exclude general workflow scripting, semantic similarity services and separate Board cards for individual ideas.

## Decisions

### Extend the Board launch

Use the capability and limits in the Board delta. A separate mode field would allow conflicting launch instructions. Reuse the ordered roster and effective round limit in replay checks. Add Debate progress under the session scenario, with running status and a distinct waiting phase retaining the last settled step counts. This keeps the existing positive total and terminal status rules.

### Schedule by membership

Implement a Debate coordinator alongside the Ideas and Review runtimes. Seed once so later discussion cannot contaminate independent proposals. Use isolated structured requests with the brief, reference, accumulated constraints and a frozen snapshot per phase. Accept lists of nonblank proposals. Assign stable IDs in roster and submission order. Keep independent duplicates attributable and suppress subsequent duplicate ideas.

Batch each phase by eligible membership in roster order. During critique include next-round questions for every member, even if no peer card remains. Collect answers by question ID. Require one response per assigned question, one reply per outstanding objection unless withdrawing the card, at most one revision per card per round and one verdict per answered objection from its critic. Validate the entire batch against scheduled membership and eligible IDs before applying it. Skip empty schedules. Always offer the final new-ideas phase, even after every withdrawal. Keep invalid raw output private.

Derive status in priority order withdrawn, disputed, revised, open. Retain all revisions and decisions. Treat user closure as attributed withdrawal because a separate closed state would obscure the requested four-state model. Archive outstanding threads on withdrawal without claiming resolution.

### Detect progress in code

Separate optional fresh reasoning from repeated explanations and decision fields. Require explicit argument text for new critiques. Compare trimmed arguments and ideas using the scenario delta rules. A model judge would add latency and make the stopping rule harder to reproduce. Prefer the limit as stop reason when both conditions hold. Build the result from committed records with kind `debate`, Debate detail, shared failures and empty legacy ranking arrays. Keep absent kind readable as Ideas. Publish once atomically with completion.

### Persist the pause

Use one human-only POST under the project board at `/cards/{card_id}/runs/{launch_id}/debate/continue`. A strict body carries the completed round, closures by idea ID with reasons, constraints and questions. Empty lists allow unchanged continuation. Stage edits locally with a clear warning that only Continue saves them. Separate mutation calls would require ordering concurrent edits.

Check access, enabled board and run scope before replay. Hide unavailable targets with 404, reject malformed edits with 422 and stale or conflicting actions with 409. Bind attribution to the authenticated human. In one transaction validate active cards and nonblank input, record the accepted payload by run and round, persist edits, advance and enqueue the next work. Emit one board update on success. Return current progress on identical retry by the same actor without redispatch.

Persist run state and accepted continuations in SQLite keyed by run. Guard model writes by running status, round, phase and turn ID. Release inference resources while paused. Use persistent running state for busy checks, deferred delivery and Stop. Serialize Stop and publication with continuation. Reconcile unfinished runs on restart including waits with no current turn.

## Risks / Trade-offs

- Paraphrases can extend debate → show stop reason and enforce the round cap.
- Long discussions can exhaust context → scope reply and verdict inputs to relevant threads and disclose failed submissions.
- Multiple tabs can hold stale edits → refresh after conflicts and never silently resubmit to a later round.

## Migration Plan

Use an ordered session database migration to widen task type and phase checks and add Debate storage. Preserve launch snapshots, indexes, foreign keys and old results. Test upgrades on disposable databases. Deploy compatible readers before capability advertisement. For rollback disable new launches and cancel unfinished runs. Keep compatible readers or restore the matching pre-upgrade backup before starting older code.
