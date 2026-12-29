# Design

## Context

The board already has three stable workflow roles, a historical taker, many-to-many session links and launch receipts. Several launches may overlap. The SQLite session schema at version 51 stores immutable BoardResult records, optional author and summary, and an optional paired launch and session source. Only published scenario documents are selectable as input. Today Run preserves the column and Finish accepts no body, so an older client cannot identify a worker or provide the required summary.

## Goals / Non-Goals

Track concurrent work and accumulate useful context without a persistent attempt entity. A card owns only its current worker list and immutable terminal results. Preserve task links, task edit approval rules, scenario algorithms, first user messages and separately selected input documents. No stored counter, timeout-based cleanup, new board column, result editing or separate Results page.

## Decisions

### State is evaluated at commit

Use stable column roles even after renaming. Maintain active_workers as the source of truth for current work. Keep taker for original attribution and backward-compatible display. Populate it on the first ordinary take using existing actor rules, never pick an arbitrary group member. A later start cannot replace an existing taker. A launch may have a roster without a historical taker.

| Accepted operation | Active list after commit | Column |
| --- | --- | --- |
| Create | Empty | Backlog |
| Any start, including from Done | Append one worker | In progress |
| Completed | Remove target, others remain | In progress |
| Completed | Remove last worker | Done |
| Failed or cancelled | Remove target, regardless of others | In progress |

Stalled is derived exactly from In progress and zero workers. Old results, elapsed time, an idle chat or missing activity indicators do not change this rule. A failure followed by the last success ends in Done. Reversing those commits leaves a stalled card. A later start needs no explicit Reopen command.

### Worker identity and ownership

Use one opaque worker_id per accepted source operation. Record origin, start time, initiating actor, applicable session, participant and launch IDs and ordered agent membership snapshots. Preserve repeated agent memberships. A group shares a worker. Each deliberate new start gets a distinct identity. Card ID, agent ID and session ID alone cannot distinguish simultaneous work.

| Start | Worker | Terminal path |
| --- | --- | --- |
| Human Take | Authenticated human | Shared Finish dialog |
| Agent project_board_take | Invoking membership and chat | Explicit project_board_finish |
| Take into chat | Human and receiving chat | Human Finish or eligible agent finish in that chat |
| Ordinary Run | Selected membership or group | Explicit agent finish |
| Ideas, Review, Debate | Scenario roster | Automatic publication or terminal failure |

Keep existing project participant permission to explicitly finish another contributor's ordinary work. Always require the exact worker and record the actual finisher separately from the starter. Never manually finish a scenario-controlled worker. Automated tool guidance should select the worker bound to the current work and ask for clarification on ambiguity. No work starts from inspect, add, edit, link creation alone or an automatic follow-up turn.

### Terminal events and context

A completed ordinary chat turn, request for user input or group pause leaves work open. Track worker attribution on the initiating Run or Take into chat input and its group turns, and on the invoking turn of an agent take. Only a definitive failure or cancellation of attributed work produces an automatic non-success outcome. For a group, settle the shared work once at the group boundary, never per participant. Cancellation of the group wins over failure. Individual failures with successful responders remain available for explicit finish. Do not infer a terminal event from an unrelated later turn, closing a tab, moving a session or a missing heartbeat. Explicit finish that committed first wins over a late callback.

Pass worker IDs and the admitted task context through the existing runtime context path. In ordinary chats make the relevant open worker IDs discoverable again through inspection after reload. A later Finish targets the ID even after the initiating turn has finished. Surface unavailable source links without losing attribution. An interrupted scenario uses existing restart failure handling. Leave ordinary open work intact unless its bound work actually terminates.

Freeze the current title, description and ordered prior result references at admission. Use a per-card monotonic result sequence and a captured upper bound over immutable entries to avoid repeatedly copying history. Present summaries oldest first, labelled with author, outcome and time, as project data outside the literal message and command parser. Keep references to full reports separate from explicit input attachments. When history exceeds the model budget, include a clearly marked chronological suffix that fits and expose the remaining snapshot through paged, worker-scoped tool reads. Never silently drop older results or substitute the live history. Human users can inspect the whole history from the board.

### One result per terminal worker

Reuse the shared writer from refactor-board-result-storage. Extend result metadata with outcome, sequence, immutable worker attribution and an optional author for system outcomes. For direct or ordinary chat work use a text kind. Preserve session-only provenance in worker metadata without manufacturing a BoardResultSource. Bind actual launches through their existing source. Require a trimmed nonempty summary on new writes.

For successful scenarios attach a deterministic textual synopsis to the same document record, without another inference call. Summarize ranked findings and unscored options for Ideas, draft changes and open blockers for Review, surviving proposals and outstanding disputes for Debate. Include caveats and failure counts where relevant. On unsuccessful termination store a text-only result with a safe stage and reason, never a partial report or raw exception. Apply this to inline failure paths, Stop and restart as well as normal publication. Filter every existing result join used by scenario progress, run history, document lookup and attachment to published document kinds. A text outcome must never masquerade as a scenario document.

### Atomicity and replay

Use the same store operation boundary for all writers. Serialize per card in memory and use the existing SQLite write transaction. On start validate eligibility, capture context, add the worker and commit admission, title, links and receipt together. On finish verify access and receipt, select the scoped worker, append its unique result, remove the worker and decide the column from the remaining rows. Complete related scenario changes in that same transaction. Advance revision, invalidate pending edits and record one board.updated event for each committed start or terminal mutation. Publish notifications only after commit.

Scope manual keys to the authenticated actor, project and operation, comparing card, worker and payload on replay. Preserve launch_id, Take into chat request_id and canonical call identity for other sources. Return prior receipts after access checks even after removal of a worker. A different operation targeting a consumed worker conflicts. Use worker_id uniqueness on results to protect against late completion after a new start. Receipt data is for idempotency only.

### Contract and client rollout

Follow the repository's capability-gated v2 write precedent. On supporting servers use /v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id} with POST suffixes /take, /finish, /runs and /take-into-chat. The last two remain conditional on their existing capabilities. The four replaced v1 POST routes return an authorized 410 with the replacement URI. Preserve GET /runs and all existing v1 reads and unrelated writes. Expose new v1 GET /results under the card, separate from the project document catalog. Keep legacy behavior when the capability is absent.

Use additive card fields, worker provenance, nonblank required summary on Finish, strict bodies and project-local authorization. Return the original admission payload plus worker_id for Run and Take into chat. Use cursor pagination over descending sequence. Client cache keys include connection, workspace, project and card. Invalidate history and worker views on board changes and focus. Do not fetch every card's full history on board load.

Reuse the existing dialog and FormActions primitives. Show one target or require selection among eligible workers. Place primary Finish left and neutral Cancel right. Preserve the summary on conflict and never retarget silently. Keep task action controls on both surfaces, with independent expandable working and result sections, visible stalled warning and compact parallel count.

## Risks / Trade-offs

- Older clients cannot supply a summary or target. Ship regenerated clients with the supporting server and show an actionable version error. Do not synthesize empty successes.
- Distinct source chats can contain several linked tasks. Require explicit identity in every finish and avoid matching by latest chat activity.
- Worker membership and history can grow. Batch board metadata reads, page older results and avoid duplicating document payloads in snapshots.
- A stuck worker is different from a stalled task with zero workers. Recovery actions and automated timeouts remain outside this change.

## Migration Plan

1. Allocate the next ordered session schema after 51, currently 52. Preserve original-version verified WAL-consistent backups. Add card-scoped active worker rows, receipt storage and immutable outcome, source and ordering metadata on results. Index by card and enforce unique worker consumption. Keep storage details out of core protocols.
2. Preserve canonical ownership, timestamps, document bytes, session links, run history and captured inputs. Classify prior successful documents as completed in stable ascending created_at and ID order. Keep missing historical summaries and authors absent. New results require summaries. Do not invent old failures or human assignments.
3. Preserve existing columns and takers for cards without confirmed active work. For persisted running scenarios only, reconstruct one source-bound worker per live launch before normal interruption handling. Ensure one failed summary and no duplicated recovery at restart. In progress with no worker is visibly stalled.
4. Check fresh creation, upgrades through 50 and 51, constraints, rollback on failure, retry with existing backup, reopen and refusal of newer schemas. Deploy after verifying the capable and legacy HTTP profiles. Rollback requires stopping the service and restoring the verified starting-version backup with matching code. Later session database writes are lost. Memory and external side effects are unaffected.
