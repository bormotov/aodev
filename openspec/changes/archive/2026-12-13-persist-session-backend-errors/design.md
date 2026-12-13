# Design

## Context

TurnRunner already passes backend failures to the terminal store transition. The stores retain reason, optional kind, detail, source, timestamps and an optional input message ID. Chat.tsx pages through listMessages and displays draft.terminal separately. The draft disappears on remount. getTurn requires a known ID and SSE replay expires.

## Goals / Non-Goals

**Goals**

Recover terminal backend failures through one paginated session query, with stable ordering across restarts and no duplicate text storage.

**Non-Goals**

No new message role, event replay policy, provider logging, CLI history format or recovery of failures that never committed. Leave other failure reasons and repetition interruption records alone.

## Decisions

1. **Project stored turns into a dedicated read model.** Use the capability and endpoint in the contract delta. A synthetic assistant or system message would affect prompt construction, transcript counts and branching. Adding side data to message pages would couple independent pagination to visibility filters and leave anchorless failures awkward to retrieve. Reuse the session read guard, including ancestor access, and standard cursor validation.

2. **Record ordering at the terminal transition.** Add a nullable failure sequence and nullable after_message_id to turns and an index supporting session scans. Allocate from the shared session event sequence in the same guarded transaction as a backend failure. Mirror this in memory. Capture after_message_id in that transaction from the last visible message in composed history using listMessages visibility. Message positions and event sequences are independent. The input alone can precede several tool exchanges. Traverse fixed lineage sequence boundaries just as for inherited events. Keep this projection out of all message consumers.

3. **Read legacy failures without guessing branch membership.** For rows lacking a sequence, use owning-session scope only, ordered by finish time and turn ID before sequenced rows. Prefer the visible input ID, otherwise return null. Encode the ordering group and last key in the opaque cursor. Avoid reconstructing precise positions from clocks.

4. **Limit disclosure.** The runtime can receive exception text. Project only public fields, reuse reviewed user-facing diagnostics for known safe failures and derive a bounded explanation from the error kind for untrusted or legacy detail. Fall back to a generic backend failure when necessary. Keep turn identity and attribution intact. Render plain text.

5. **Reconcile by identity.** Fetch all pages under a connection and session scoped query. Refresh alongside messages on terminal SSE and getTurn recovery. Keep a live fallback keyed by turn ID until history covers it. Merge at visible message boundaries before grouping chat activity, preserving page order for shared anchors. Suppress the duplicate draft alert only for a rendered failure. A separate query lets chat remain usable during a failed history read. Preserve the current path on older servers.

## Risks / Trade-offs

- Legacy placement is approximate → use the input fallback and label unplaced entries with finish time.
- Responses can arrive out of order → isolate query keys, retain live errors during refresh and recompute placement when both lists resolve.
- A sequence gap can occur in unrelated feeds → verify existing replay consumers tolerate skipped sequence values and emit no new SSE event.

## Migration Plan

Upgrade session schema 29 to 30 using the existing verified backup and transactional migration procedure. Leave existing rows unsequenced. Test fresh creation, upgrades, interrupted migration and reopening. Deploy server and client independently through capability discovery. To downgrade, stop the service and restore the verified pre-upgrade backup with matching code. Restoring loses subsequent session writes.
