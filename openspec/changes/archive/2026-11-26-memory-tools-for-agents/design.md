# Design

## Context

`AgentLoop` already resolves the workspace, project, agent, and user IDs used for automatic recall after it has the persisted user message. `MemoryService` owns write provenance and timestamps for creation and update, and SQLite already supports contextual queries, atomic duplicate detection on add, and soft deletion. Current store mutations by ID have no contextual predicate because the HTTP management routes operate under their own authorization. Regular CLI and server turns already share the durable memory adapter.

## Goals / Non-Goals

Reuse one resolved context and one presentation path for model-facing memory. Keep the existing HTTP Memory management behavior and turn execution protocol. The [proposal](proposal.md) sets the feature boundaries.

## Decisions

1. **Bind tools at turn start.** Build the memory tools once the loop has resolved the persisted user author and session context. Reuse the context already used for recall, including the owning workspace of a stored project and the active workspace for a projectless session. Feed the same turn-local registry to client dispatch and native callbacks. Regular runtime composition opts in when the memory service supports the operations. The backend's tool mode and each agent's selection determine the advertised subset. A composition-time binding would require resolving the user and project twice.
2. **Use five strict, text-oriented schemas.** Search accepts `query` and optional `mode` (`relevant` or `all`), with the existing recall result limit of three per call. Read and delete accept `entry_id`. Add accepts `text` and optional `scope`. Update accepts `entry_id` and `text`. Validate arguments before invoking the service and normalize errors without echoing supplied text. A full copy of the HTTP schemas would expose administrative selectors and fields the tools have no use for.
3. **Keep scope and mutation policy in the harness.** Extend `MemoryService` to resolve an optional add scope level from trusted context and reuse `add_if_absent`. Omitted scope follows the existing project or projectless system default. Explicit non-system scopes require a resolved binding. An update retains the original scope, metadata, and creation provenance. The notion of a duplicate follows the existing add contract, including case, whitespace, and Unicode distinctions.
4. **Keep widened search local to the call.** Relevant mode governs direct reads and mutations even after an all-memory search. Search can return encoded records from the wider store. Use the same eligibility predicate inside the SQLite update or delete transaction, with deleted records eligible only for idempotent delete. A preliminary `get` followed by an unscoped mutation would split authorization from the write. Existing management calls keep their current default mutation behavior.
5. **Reuse the memory renderer and standard tool flow.** Reuse `render_memory` for records returned by search, read, add, and update, including duplicate adds. Return a harness-owned creation status for add and a fixed acknowledgement for delete. Store and replay the encoded tool message through the same event and transcript flow as other tools. The standard client and native execution paths retain their own failure behavior and authorship. Keep text and tool arguments out of INFO logs, and put the memory guidance in the descriptions so it is available wherever the tools are advertised.
6. **Use the existing agent management pattern.** Store a dedicated `memory_tools` selection with durable agent settings and default older settings to empty. Follow the agent integration selection pattern for API validation, advertised capability, and editor controls. Dedicated tool names keep the feature independent of integration credentials and let operators grant reads without writes. Preserve the selection through snapshot reconstruction and CLI continuation.

## Risks / Trade-offs

- A projectless default add creates a system-scoped entry, following the existing session write default. The add description should make that default and the other available scope levels clear.
- A tool result is retained with other tool messages, including entries returned by a widened search. Render before emitting any result so retained and replayed output carries the same encoding as the initial tool response.
- A turn may fail after a tool has changed memory. Commit each write in the store and report it through the ordinary tool path. Add and delete retain their retry semantics, and updates preserve creation provenance.

## Migration Plan

Add the optional selection to existing agent settings serialization. Decode an absent key as empty, so existing agents and sessions preserve their behavior. Current agent settings already support optional keys, and the memory tables already store every required binding and timestamp. The design uses no new tables. Deploy the API and generated clients with capability-gated controls. To roll back, resume with the previous release and retain any memory entries committed while the tools were active.
