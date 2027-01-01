# Design

## Context

An ordinary Run creates a worker with a human actor and a roster of agent memberships. Run leaves the historical taker alone. An agent Take uses a separate operation ID and currently starts another worker, even when the agent already belongs to that Run. Finishing the duplicate leaves the launched worker active.

The current turn context contains a worker ID and a frozen brief but lacks the card ID and an explanation of who is doing the work. get_turn_board_work selects workers by admitting turn or input message. The terminal failure and cancellation path uses that same distinction. Existing board responses already contain active_workers, roster, actor, origin, session, participant and scenario control data.

## Goals / Non-Goals

Make work assignment explicit across follow-ups and make a redundant agent Take harmless even when the model ignores guidance. Preserve distinct sessions, different members, explicit human actions, original snapshots and existing Finish authorization. Leave historical duplicate repair, automatic completion, artifact publication, new lifecycle states and upstream Skills outside scope. Keep task-artifact-references changes intact.

## Decisions

### One assignment rule

Define a shared predicate for the board domain, both stores and tool projection. Scope first by authorized workspace, enabled project, canonical card and current session. For each active worker compare the acting session membership to its recorded participant_id or roster membership_id. A roster member matches the shared worker once. An actor identifies the starter. An agent ID, display name, linked chat, historic taker or another session using the same agent is insufficient. Resolve missing runtime membership from the actual single eligible session member when unambiguous. If ownership cannot be established safely, request inspection instead of guessing.

Use separate facts for assigned_to_you and can_finish. The former describes participation. The latter follows existing Finish eligibility for this caller and tool availability, including the prohibition on manual scenario settlement. Do not introduce an actor-equals-finisher restriction. Do not encourage an agent to settle unrelated work just because it can technically finish it.

### Live context alongside the admitted brief

Add a scoped active-assignment read to the existing store protocol, backed by existing worker, card and column records. Use a small projection with card_id and worker_id because BoardWork currently lacks the card ID. Keep get_turn_board_work and the turn-bound terminal lookup scoped to the original admission. Broadening those queries could cause unrelated later failures to cancel earlier work.

When assembling a model request, combine that turn's normal context with the acting membership's current assignments and deduplicate by worker ID. Include current card title, task_type, column ID, stable role and display label, origin, started_at, initiator, executor names and membership IDs, scenario_controlled, assigned_to_you, can_finish and whether admitted for this input. Keep the frozen brief distinct from current card fields. On follow-ups include compact assignment metadata and retrieval guidance instead of reloading every historical result. Preserve the existing scoped worker snapshot paging, history budget, relation and artifact references, and literal opening message.

Refresh at request time including after tool execution, recovery, restart and compaction. A stale worker can still finish elsewhere between requests. Recheck at mutation time and surface the existing conflict. Avoid logging task content or exposing data after session moves or board disablement. Do not turn a historical association into an assignment.

Place short runtime guidance outside the quoted data. For example

> You are already working on the listed assignments. Do not take them again. The person who started a Run may differ from its executors. To record completed ordinary work, use project_board_finish with the exact card_id, worker_id and summary. If several assignments fit, inspect and clarify the target. Scenarios finish automatically.

Keep role and permission checks in force. Use the same terminology in project_board_inspect, project_board_take, project_board_finish and the bundled overview, taking and finishing guides. Add derived fields to agent-facing projections only. Preserve explicit Finish with a summary and any existing optional fields.

### Atomic agent Take

In both stores perform the following under the same serialization guard as worker admission.

1. Validate the actor, project, enabled board, session membership and card. Resolve an authorized matching operation receipt first and preserve changed-input conflicts.
2. For a new agent Take find assigned active matches. Return a structured ambiguity result with safe worker choices for multiple matches, including old duplicates and intentional repeated Take into chat. For a single scenario-controlled match report controlled work without manual Finish. Neither path mutates work.
3. For one ordinary match return its original work snapshot and ID with the current card at lookup and reused=true. Preserve original turn, time, initiator, links, state and counters. Save only a private receipt for this call so a lost response retried after completion cannot reopen it. Do not generate a Take event, change card revision, invalidate reviews or emit board.updated. Returning existing work does not require satisfying dependencies again.
4. With no match, use the existing dependency checks and atomic fresh start path. Report reused=false for a fresh agent admission. Manual Take, Run and Take into chat remain unchanged.

Persist the reuse flag in the existing receipt JSON with false as the legacy default. Retrying an original operation returns its original receipt. A distinct later Take after the worker has finished can start new work. Serialize Take against Finish so the result follows one committed order. Do not rewrite or silently merge old workers. No schema migration or new client request field is required.

### Board presentation

Share formatting across ProjectBoardCard, BoardCardContent, BoardWork and BoardFinishDialog. For one active Run show the executing name even when collapsed. For groups preserve one count per execution and show the ordered roster in details. For parallel work show the count and separate entries. Prefer roster display names, falling back to the actor for manual work. Use distinct localized labels such as “Working on”, “Started by” and “First taken by”. Avoid redundant labels for identical starter and executor. Keep the historical taker visually secondary and separate from the actual result author.

Use origin, time, accessible session link and, when needed, a short unique worker identifier to distinguish otherwise identical options. Preserve the exact opaque selection value, keyboard navigation, explicit multiple-target choice, scenario badges, unavailable chats, stalled warnings and legacy rendering. Existing HTTP projections suffice.

## Risks / Trade-offs

- Two pre-existing matching workers cannot be safely collapsed. Return both and require explicit selection, without creating a third.
- Extra context can grow in long planning conversations. Keep follow-up data compact and let inspect fetch details.
- A task can close between inspect and Finish. Preserve the conflict and never retry a different worker automatically.
- A reused Take is read-like for board state but needs a durable replay record. Test that retries after reopen do not create work or events.

## Migration Plan

No backfill. Existing rows supply membership, session and worker identity. Deploy the server and bundled guidance together. The WebUI uses existing response fields and can roll back independently. Preserve the previous behavior on legacy boards without task-result-history.
