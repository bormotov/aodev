# Design

## Context

The HTTP mapper derives `participants` from the configured agent and committed authors. The contract and `api/conformance/tests/test_authors.py` require an agent-only list on creation and coverage of tool authors later. SQLite version 36 stores ordered roles in `session_roles`. Branches read a shared prefix. Delegation writes assignments and outcomes as user-role messages with agent authors. The turn runner buffers SSE separately from persisted session events.

## Goals / Non-Goals

Keep one source of truth for chat-specific role selection and make attribution independent of transcript pagination. Keep participant metadata out of inference payloads, authorization decisions, scheduling and UI rendering. Preserve existing event retention and replay windows.

## Decisions

### Keep membership separate from producer identity

Add `session_participants` on full sessions, including embedded branch responses. Replacing `participants` would lose tool coverage and change empty sessions. For example, an empty chat with roles enabled can expose the following fields together.

```json
{
  "participants": [{"kind":"agent","id":"a1","label":"Reviewer"}],
  "session_participants": [
    {"kind":"user","id":"p1"},
    {"kind":"agent","id":"p2","agent_id":"a1","session_role_ids":["r1"]}
  ],
  "agent_id":"a1",
  "session_role_ids":["r1"]
}
```

Generate opaque membership IDs through the existing ID provider once per session. Keep the local human identity for viewer resolution. A participant ID carries no authority. Preserve strict request schemas, splitting shared output and input definitions where needed.

### Store membership at creation

Use immutable participant records in core and the in-memory store. In SQLite enforce one row per session and kind, unique IDs, session-scoped references and cascading cleanup. Link the agent membership to the existing session agent reference so agent queries and deletion checks retain a single target. Replace session-owned role rows with ordered agent-participant role rows. Derive existing session role accessors from that selection for current role resolution, unavailable IDs, prompt grants and continuation capture. Dual writes could diverge on restore.

Create the pair inside every creation transaction, including inline, CLI, branch and executor paths. Branch retries reuse the committed pair. Project inherited attribution through matching membership kind and identity into the reading branch at each boundary. Leave the original rows intact. New branch answers use the local agent and inherited call ID. This avoids copying a potentially large prefix or leaking source IDs. Branch roles still start empty.

### Attribute at the producing operation

Carry optional membership references through core messages, output calls, codecs, event records, API mappers and replay. Deriving these at read time from role or author alone would misclassify self-delegation and tool results. Store a call's responsibility with its assistant message and expose it on each output call. Record attribution before publishing or buffering events.

| Operation | Responsible participant |
| --- | --- |
| Direct human input, user command invocation, explicit human answer or dismissal event | User |
| Model request, delta, response, interruption, tool call, tool result, agent question | Agent |
| Linked tool result after a human answer, error or cancellation | Invoking agent, preserving the result producer |
| Runtime lifecycle notices, automatic resolutions, recall, project broadcasts, delegated assignment or delivery | None |

For other session events use the initiating local participant only for their direct actions. Preserve system outcomes and external notifications as such. Keep `author`, `tool_author`, `source` and command or delegation provenance independent. Strip membership metadata at inference serialization boundaries including nested tool calls. Compare captured requests under fixed IDs, clock, configuration, recall and history.

## Risks / Trade-offs

- Older upgrades may have normalized unknown content to user messages → check provenance before assigning IDs, including evidence available before normalization. Leave uncertain records unassigned.
- Identical call IDs can recur → match within the relevant visible call batch and turn boundary where known. Leave ambiguous or orphan results unassigned.
- Additional response fields can break strict decoders → update standalone schemas, embedded variants, generated clients and validation fixtures together. Retain the legacy author list tests.

## Migration Plan

1. Apply the next ordered session database migration after version 36 using the existing verified WAL-consistent backup and transaction. Preserve existing backups and leave the memory database untouched.
2. Populate memberships for every session including empty, archived-agent, branch and executor cases. Transfer role IDs and positions without revalidating unavailable selections. Compare ordered rows before retiring old ownership.
3. Backfill local records from confirmed human input, matching assistant authors, uniquely linked calls and durable event provenance. Exclude automated and delegation records first. Resolve inherited calls against the fixed prefix. Do not synthesize expired SSE records.
4. Verify pair counts, references, role order and unchanged history and boundaries before commit. Abort on invariant failure. Test reopen and skipped-version upgrades on disposable copies.
5. For rollback stop writers and restore the verified pre-upgrade backup with its matching binary. Writes after upgrade would be lost on restore.
