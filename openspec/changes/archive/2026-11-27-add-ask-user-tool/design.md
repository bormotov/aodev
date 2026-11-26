# Design

## Context

See [proposal.md](proposal.md) for the motivation. The client-mode path in `aodev_core.loop.AgentLoop` persists the assistant's tool-call batch before invoking its calls and appends results one at a time. The loop keeps its cursor, budget, and prompt context in process memory. `aodev_server.runtime.turn_runner.TurnRunner` owns live tasks and event retention, and currently fails orphaned running turns at startup. The SQLite running-turn index already reserves a session across processes.

## Goals / Non-Goals

Keep the model's question and the human's answer in the ordinary transcript and make the interruption recoverable at the tool-call boundary. Limit durable recovery to the user-input checkpoint. Public transports, renderers, provider callback recovery, and recovery of arbitrary in-flight work are outside this design.

## Decisions

### Make human input a turn-scoped harness capability

Use typed immutable question, option, request, and answer values in core. The harness allocates opaque request IDs and stable question and option IDs, binds each request to its session, turn, assistant call, and intended human, and exposes internal operations to discover the wait, submit answers, and cancel. A client adapter can present free text for every question without a synthetic option in the model's arguments. Validate the entire request before waiting and the entire submission before any state change. Treat all supplied text as literal data and keep it out of routine logs.

Inject the capability for eligible turns and gate both registration and dispatch. Keep the shared registry and memory-save tool selection free of implicit human input access. A durable client-mode path provides a completed model step at which the runtime can suspend. Native provider callbacks hold live stream and SDK state across the call, so their integration requires a separate continuation design.

### Pause at a committed tool boundary

Special-case suspension in the client-mode tool dispatch after call resolution and budget accounting. Represent the suspension explicitly at the internal loop-to-runner boundary so the runner can release the task without emitting a terminal event. An in-memory future would keep the original coroutine suspended and would be lost on restart.

Persist a versioned continuation keyed by the original turn. Capture the call and remaining ordered batch position, guarded history position, consumed steps and event count, resolved model binding and per-turn inputs that affect execution, including the assembled prompt context and turn-local tool state needed on resume. Reference committed messages by ID. Store only the context needed to continue, omit credentials and live provider objects, and clear temporary checkpoint data after handoff or cancellation. Resolve live tool dependencies using the recorded selection and normal access checks. Surface an existing backend or tool failure if a dependency has become unavailable.

Publish the waiting state only after the checkpoint transaction verifies the corresponding assistant call is committed. Continue using the existing running-turn reservation, with an internal phase derived from the checkpoint. A pending continuation means waiting for the user. An answered continuation means ready to resume. This keeps the public turn status vocabulary and schemas intact.

### Commit the answer before handing execution back to the loop

In one guarded transaction, verify the request, actor, and expected history position, append the answer as a tool message authored by the registered producer, and mark the checkpoint ready. Preserve the original tool call ID and encode the complete answer as structured text within the existing tool message type. Keep the adapter and answer format outside approval handling.

The runner schedules ready continuations after acceptance and at startup. Claim and consume each ready checkpoint once before dispatching further work. Resume the same turn from its saved cursor and budget, deliver the committed tool result through the normal result path, and complete any unexecuted sibling calls in original order. Repeated `ask_user` calls can create subsequent checkpoints under the same turn. After a worker takes ownership, interruption follows the existing orphan policy for executing work. This boundary avoids replaying a sibling tool with side effects.

Cancellation finalizes the turn and invalidates its checkpoint in a guarded transaction. Preserve the original call and any accepted answer. Close unresolved calls in a suspended batch using executor-authored cancellation diagnostics so a later turn receives coherent tool history. Order competing answer and cancellation transitions by their storage commits.

### Recover durable waits independently of live tasks and event retention

During startup, skip turns with durable continuations when marking orphans. Rehydrate their active session reservations and make pending requests discoverable from storage. Schedule accepted responses even if the process stopped before the first wake-up. During shutdown, preserve pending and ready continuations and apply the current grace period to executing tasks. Use the durable state for busy checks, cancellation and recovery so a waiter with no local task remains active. Keep wait discovery independent of the runner's in-memory event buffer.

## Risks / Trade-offs

- A lost or duplicate wake-up can follow a valid submission. The ready checkpoint remains visible until claimed, and a duplicate submission cannot append a second result.
- A checkpoint adds stored prompt context beyond the transcript. Bound input sizes, reuse transcript references, keep checkpoint content out of routine logs, and discard temporary context when its lifecycle ends.
- An unanswered question keeps its session busy indefinitely. Keep explicit cancellation available in the harness after reopen.

## Migration Plan

Add the continuation storage through the existing ordered SQLite migration and verified versioned backup policy. Existing sessions, turns, and messages open without continuations. Test the storage contract with the in-memory adapter and verify restart behavior with SQLite. Rollback uses the verified pre-migration backup with matching code and discards later writes.
