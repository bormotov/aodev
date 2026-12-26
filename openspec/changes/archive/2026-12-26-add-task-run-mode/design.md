# Design

## Context

The board is project-owned and opened inside a session panel. BoardCard currently carries title, optional description, column and taker. SQLite compares creation retries with the stored title and description. NewChat already supports repeated agent references with distinct names and roles. Session memberships are fixed at creation. The API currently creates sessions and admits turns through separate requests.

## Goals / Non-Goals

Use the task type as the only card property that selects launch behavior. Give each launch a single durable outcome and reuse ordinary session execution. Keep the existing take/finish workflow, description editing scope and session permissions unchanged.

## Decisions

### Task type and launch behavior

Extend ProjectBoardCard and its creation schema under `project-board-runs`. Accept optional `task_type` at creation, defaulting to `task`. A strict merge PATCH on the existing card URL changes the type in any column independently of take/finish. Preserve the original creation type for retry comparison.

Resolve the current type in server code at launch. Map `task`, `bug`, `feature` and `improvement` to the same chat creation function. Use the single-agent creation path for one confirmed membership and the group path for two to four. Count memberships even when several reference the same agent. A future type can select another function without adding a mode column, API field or UI selector. Existing sessions retain their own membership and never consult this mapping again.

### Selection lifetime

Extract the agent selection controls and validation from NewChat for use in BoardCardContent. Initialize each opening from the viewing session's ordered agent memberships, including applicable names and roles. Use fresh membership IDs in the new chat. Never copy grants, transcript, taker or previous launch choices. Revalidate agents, names and roles at confirmation. Validate the one-to-four limit inline. Preserve manual choices when the card type changes during review. Cancel discards the selection. A card with blank description explains why Run is disabled. Description editing remains outside this proposal.

### Launch and history

Add GET and POST at the existing card URL plus `/runs`. GET returns newest-first history with opaque session references, availability and task type at launch. Construct links through the existing WebUI router. Keeping history separate bounds the normal board response. Store one row per launch scoped to its project and card. Resolve deleted chats as unavailable without blocking session deletion or exposing inaccessible sessions. Remove history with the project.

POST takes a caller-generated launch ID, expected task type, and the confirmed session creation membership fields. Derive project and message from the card. Require the normal authorized human viewer, reject nonhuman actors, and expose no start operation to agent tools. The MVP maps HTTP viewers to the local human. Bearer credentials identify that viewer and cannot establish physical presence. Never trust an actor supplied in a body.

Validate access and board availability before replay lookup. Compare retries by normalized request digest scoped to the card and launch ID. Return the existing result on a match, conflict on reuse with different input. For a fresh launch compare the expected type with the stored card type and reject stale confirmation with a conflict requiring review. Reject blank descriptions and invalid rosters before writing. Return the accepted session and launch metadata.

Use one store transaction for session creation, membership, first user input, initial turn admission, history and board event. Factor shared persistence steps from ordinary session and turn admission. Submit the literal description to normal turn processing with the initial group audience. Dispatch after commit using existing runtime handling. A client sequence of create, send and link can leave orphan chats. A later inference failure remains visible in the linked session. The run record contains no agent list and needs no mirrored turn status.

## Risks / Trade-offs

- Concurrent edits → compare and capture the task type in the admission transaction. Keep the picker open on conflict.
- Partial failure → inject failures before commit and verify rollback. Exercise retry after commit and normal interrupted-turn recovery.
- Unavailable agents or legacy display names → show validation in the shared picker and require explicit repair before launch.
- Mixed versions → advertise only with board, session and group support. Older servers receive the original creation payload and no new requests.

## Migration Plan

Add a versioned session-store migration for current and original task types and indexed run rows. Backfill both types with `task` without synthesizing history. Preserve card IDs, takers, creation IDs and disabled boards. Deploy storage and API before enabling the WebUI. For rollback disable the capability and retain rows. Restore the pre-upgrade backup if an older binary cannot open the upgraded schema.
