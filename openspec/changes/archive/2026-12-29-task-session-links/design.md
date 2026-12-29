# Design

## Context

The current board previews and history derive from project_board_runs. project_board_add and project_board_take bind the project but do not persist the invoking session. The panel route stores session and card IDs. The full board route includes the owner project. A move already preserves the session and launch history. The nullable title patch can clear a previously chosen title.

## Goals / Non-Goals

Provide reliable round trips between a task and every conversation that contributed to it. Keep historical references distinct from current project membership, access, execution and launch records. Preserve existing actions. No message deep links, transcript import, new authorization model, manual unlink or generalized task tracker.

## Decisions

### Identity audit and repair

The default Uuid4IdGenerator returns uuid4().hex. Generation alone cannot guarantee uniqueness across every store or importer. The following findings come from the current session schema in py/packages/store/src/aodev_store/sqlite.py and the in-memory store in sessions.py.

| Resource | Current identity | Change |
| --- | --- | --- |
| Project and session | Each has its own primary key independent of project membership | Preserve IDs. Verify allocator collisions cannot overwrite existing records or resurrect deleted historical targets in either store. |
| Card | SQLite primary key (project_id, id), memory map per project | Enforce a unique canonical card ID across projects and an equivalent memory index. Keep ownership for lookup and authorization. |
| Message | SQLite key (session_id, seq), indexed (session_id, id), legacy IDs may be absent | Retain the original message_id with its stable source session. A message is optional provenance, never a link endpoint or standalone lookup key. |
| Launch and creation request | Scoped retry keys | Keep scoped. Allocate a separate global event ID and deduplicate by the complete source operation key. |

Before installing the unique constraint, scan all projects together. Preserve every unambiguous ID. For actual duplicate card IDs issue fresh canonical IDs for all members of that collision set and reserve the ambiguous original. Retain (owner project, old ID) aliases for existing qualified references. Remap dependent rows transactionally by the full old pair, including launches, results, creation receipts and review bindings. Preserve historical snapshots and original retry matching. Verify foreign keys, aliases, counts and lookup round trips before advancing the schema. Forbid reuse of historical identifiers. Apply the same allocation and collision tests to memory.

Keep full-board links project-qualified. New panel links include an explicit owner project alongside the session and card. For old bare panel addresses use the authorized workspace resolver before selecting a board, including after detachment. If the owner differs, replace the panel destination with the original full-board card route. A genuinely ambiguous legacy link without an owner has insufficient information. Show unavailable instead of guessing. Resolve task links on the server using the stored owner, never by the session's current project. Card-to-chat navigation uses the unchanged session URL.

### One association, many recorded events

Store an indexed pair (canonical card ID, session ID) with immutable owner and first/last timestamps, plus origin rows keyed by event ID. Index in both directions. Save origin, server time, optional source message ID and an internal operation identity. Use the existing scoped launch or creation receipt, successful take call identity or user request ID. Do not manufacture run rows. Replaying creation from another conversation cannot transfer authorship. Map Run to its accepted input, Take into chat to its admitted user message and agent actions to the persisted assistant message containing the call where available. Keep missing references null.

Create links inside the existing successful writes, passing the actual calling session and call metadata through tool binding. Preserve project-only HTTP card creation and ordinary Take without an inferred chat. Deduplicate board.updated per logical operation. A link-only update refreshes the board without bumping the reviewed card's content revision. A real backlog transition advances revision and invalidates pending edits. Refresh current chat, paged session queries, board and history on related tool completion, submission, move, focus and relevant events. No new stream is required.

Session moves update membership only. Disabled boards suspend navigation until enabled again. Preserve source-side unavailable history for deleted sessions without live metadata. Deleting a project removes its board and corresponding associations under existing deletion rules without deleting chats moved elsewhere. Branches do not inherit links merely by inheriting transcript content.

### Literal admission in the current session

Use one new POST instead of separate Take, Send and link requests. Reuse ordinary v1 turn validation, authorization, group default recipients and admission, bypassing v2 command dispatch, mention rewriting and composer state. Validate current membership again at commit. Read one consistent card snapshot. Construct title plus two newlines plus the original description when nonblank. Do not inject status or tool instructions. This is ordinary text even for Ideas, Review or Debate.

Use the current authenticated user as taker only for Backlog. Keep other takers and columns untouched. Commit link, event, first-title claim, optional take, message, turn and receipt together before starting inference. Failure before commit leaves no effects. After admission a failed model reply does not erase accepted input. Preserve the same request ID across uncertain network retries and allocate a new one for a deliberate repeat. Recheck access before receipt replay. Return the accepted Turn with user_message_id and Location. Use existing validation, session_busy, answers_pending and delegated_session_read_only errors, plus 409 task_chat_project_mismatch and task_chat_request_conflict.

### Name once

Persist whether a default title remains eligible. A user-supplied title or explicit title patch, including clear, permanently disables automatic naming. One conditional update claims the first association. New launches copy the card title at admission without changing description-only launch input. Never synchronize subsequent renames. Migration preserves all existing titles. For older empty titles lacking edit provenance, treat unlinked empties as default and already-linked chats as ineligible. An earlier manual clear cannot reliably be distinguished from an untouched empty value.

### HTTP, agents and UI

Use additive summaries and new paginated link operations so legacy clients keep launch-only counts and history. Batch reads for all visible cards or sessions. Return lightweight references in board tool results and describe lookup scope in the Skills. A link alone never permits reading another transcript. Keep linked sessions and run-specific results separately accessible.

Reuse the existing project preference link, type icons, compact card route and full-board focus behavior. Provide up to three task icons and keyboard/touch overflow, with status and origin hints. The Sessions table uses a title for one task. Place Take into chat first in compact cards and details with a left-pointing variant of the existing Take symbol. Use the returned turn to observe the normal chat response. Leave draft text, files and input selection untouched.

## Risks / Trade-offs

- Existing title provenance is incomplete. Document the backfill assumption and test explicit clears after upgrade.
- Moved or deleted destinations could expose stale data. Apply existing independent session and project checks and invalidate both direction caches on moves.
- Large planning conversations can create many links. Limit previews, batch projection reads and page complete lists without per-row HTTP calls.

## Migration Plan

The session schema currently ends at 49. Allocate the next ordered version at implementation. Verify a WAL-consistent original-version backup before upgrade. Repair identity collisions, install indexes, backfill each run by full launch key and use its turn's stored input_message_id where available. Preserve original times, unavailable chat references and existing user titles. Do not infer older tool associations from text. Validate idempotent reopen and multi-version upgrade.

Roll out contract, capable server and generated clients in that order. On older servers hide new controls and retain launch-only views. To restore a previous schema, stop the service and restore the verified original backup with matching code. This discards subsequent session database writes and leaves the memory database and external effects unchanged.
