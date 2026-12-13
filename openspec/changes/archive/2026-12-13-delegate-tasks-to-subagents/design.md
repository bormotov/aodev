# Design

## Context

The regular server already starts detached turns and enforces one running turn per session. Structured input can keep that turn occupied. The agent loop already distinguishes a subagent as a tool-result producer. The prerequisite branch change supplies ancestry, user-facing navigation primitives and guarded subtree deletion.

## Goals / Non-Goals

Keep assignment lifetime independent of any one turn or HTTP connection. Project memory, tools and access rules continue to use the executor's ordinary authorized session context. Historical parent messages are available to the launcher when preparing a task.

## Decisions

1. Extend agent configuration, strict request schemas and editor with executor ID/selection guidance pairs, direct concurrency and absolute depth ceilings. Resolve references with existing agent visibility rules at launch. Permit self-registration. Pass the minimum of the inherited chain ceiling and the launching definition's ceiling forward so a child with looser settings cannot raise it.
2. Bind a launch tool to the current session and advertised executor list. Atomically enforce limits, register a delegated child edge, persist assignment and reserve first turn with caller-authored instructions. Use stable invocation identity for replay. A child has an independent prompt and no prefix boundary. Reuse normal model/tool selection, with interactive human input unavailable. The launch returns a handle. Completion arrives separately from this tool response.
3. Model explicit finish as a dedicated terminal event emitted by an executor completion action. Support an explained inability to finish as a failed outcome. Execution failure and authorized stop use the same transactional terminal transition. Bind stop to the assignment even while no turn is running. On an ordinary final assistant reply without an explicit finish or outstanding work, have the harness request an explicit disposition within the turn budget and terminalize as failed if exhausted. A worker waiting for outstanding assignments can yield without completing.
4. Persist terminal assignment state and a unique result envelope in the immediate parent's queue together. Include assignment, child and executor IDs, outcome, result or safe failure reason. Keep an ordered durable sequence per parent. Dispatch the oldest eligible envelope with a transaction reserving one parent turn and recording the result as agent-authored input. Preserve the producer identity and link to the child. An interactive wait retains its turn until human resolution. Terminal parents receive a transcript entry only. Never copy pending envelopes across a branch.
5. Recover committed launches, terminal transitions and reserved deliveries by stable IDs across restart. Integrate with existing orphaned-turn handling so unrecoverable worker execution terminalizes once with a reason. Keep ordinary retries distinct from new assignments. Serialize stop against launch, terminalization and queued dispatch to prevent post-cancellation work in that executor. Previously launched descendants continue.
6. Guard the assignment-root and recursive delete paths using assignment state, including idle workers waiting for results. Report blockers before confirmation and recheck in the delete transaction. Show authorized links in the WebUI. Preserve queued results owned by surviving parent sessions when an already-finished child is independently deleted.

## Risks / Trade-offs

- Parent input or cancellation may race the dispatcher. Reuse the one-active-turn reservation and leave unclaimed results queued.
- Agent configuration can change between discovery and launch. Revalidate authorization on launch and use the effective per-instance bound for the admission decision.
- A crash can occur after an external tool effect. Reuse existing recovery semantics for that turn and deduplicate scheduler transitions independently of external tool behavior.

## Migration Plan

Apply after branch ancestry is installed. Add versioned agent defaults, assignment and result records, unique launch/delivery keys and indexes on parent and status. Existing sessions have no assignments. Advertise delegation only with durable launcher and dispatcher support. Verify upgrades and restore a verified prior-version backup with matching code for rollback.
