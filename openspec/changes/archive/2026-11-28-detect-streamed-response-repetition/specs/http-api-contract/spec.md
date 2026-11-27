# Spec Delta

## ADDED Requirements

### Requirement: Repetition interruption is available live and in session history

Implementations advertising `stream-repetition-detection` in `getInfo` SHALL publish `model.interrupted` before `turn.failed` when a repetition stops generation. The interruption event SHALL carry the turn ID, step, assistant author, partial message ID, and an `interruption` object with kind `repetition_detected`, the triggering part (`text` or `reasoning`), and a nonempty sample of at most 80 Unicode code points from one copy of the fragment.

#### Scenario: Live clients receive the interruption
- **WHEN** a model response stops on a detected repetition
- **THEN** the SSE stream publishes one `model.interrupted` event followed by one terminal `turn.failed`
- **AND** the terminal event and `getTurn` report reason `repetition_detected` with human-readable detail and no backend error kind
- **AND** the interruption event's author matches the stored assistant message's author

#### Scenario: Clients recover the interruption from transcript history
- **WHEN** a client reads the interrupted assistant message through `listMessages`, including after SSE retention expires
- **THEN** its generation metadata has `finish_reason: interrupted` and carries the same `interruption` object, including the originating turn ID
- **AND** the message ID matches the live interruption event and its typed content contains the preserved partial generation

#### Scenario: Existing response shapes remain readable
- **WHEN** a client fetches a message with no repetition interruption
- **THEN** the interruption object is absent

### Requirement: Conformance can trigger streamed repetition

Implementations advertising `stream-repetition-detection` in conformance mode SHALL support the reserved prompt `/repeat` on their conformance backend. It SHALL produce incrementally streamed reasoning with an exact loop long enough to exercise detection under the conformance profile, followed by further output only if consumption continues.

#### Scenario: Repetition fixture can be tested over HTTP
- **WHEN** the conformance suite starts a turn containing `/repeat` on an implementation advertising the capability
- **THEN** the suite can observe the interruption event and verify the durable message and turn through the normal HTTP operations

## MODIFIED Requirements

### Requirement: Turn lifecycle - explicit cancellation
Client cancellation SHALL be explicit via `cancelTurn`. In that case only the user message and previously committed output remain. Harness-detected repetition SHALL use the interruption outcome.

#### Scenario: Partial assistant text is not stored on cancel
- **WHEN** a turn is cancelled while assistant text is partial
- **THEN** the partial text is not stored, and the user message remains

### Requirement: Failed turns expose their source

A newly finalized failed `Turn` SHALL expose its recorded `source` in the turn endpoint and in both
source fields of any emitted `turn.failed` event. The shape SHALL match `Message.author`. Runtime
sources SHALL use kind `runtime` with stable opaque ids independent of deployment node and process.
Turns with other statuses SHALL omit the field.

#### Scenario: A newly finalized failure is attributed by reason

- **WHEN** a turn ends with a failure
- **THEN** the recorded source SHALL follow this table, and `reason`, `error_kind`, and `detail`
  retain their semantics

| Failure reason | Source |
| --- | --- |
| Any existing reason for an error raised by memory recall | Configured memory implementation with kind `memory` and the same stable id as on a successful recall |
| `backend_error` | Turn agent, including when the turn uses a backend override |
| `tool_error` during invocation | Resolved tool registration |
| `tool_error` during lookup | Tool registry |
| `max_steps_exceeded` | Turn agent |
| `repetition_detected` | Turn agent |
| `event_limit_exceeded` | Turn runner |
| `session_not_found` | Session store |
| `session_conflict` | Session store |
| `storage_error` | Responsible store for a storage operation failure, or the turn runner for a general exception that it classifies as `storage_error` |
| `server_shutdown` | Turn runner |
| `server_restarted` | Turn runner that reconciles the orphaned turn |

#### Scenario: Attributed failure is available through the turn operation

- **WHEN** a failed event is emitted and the client fetches the failed turn, including after the
  event retention period
- **THEN** the failed event's top-level `source`, its embedded turn's `source`, and the fetched
  turn's `source` identify the same producer or runtime component

#### Scenario: An orphaned turn is reconciled after a restart

- **WHEN** startup reconciliation marks an orphaned turn failed
- **THEN** the durable turn carries reason `server_restarted` and the runtime identity of the
  component that reconciled it

#### Scenario: A legacy failure remains readable

- **WHEN** a client fetches an older failed turn recorded without a source
- **THEN** the turn remains readable with its original reason and an absent `source`
