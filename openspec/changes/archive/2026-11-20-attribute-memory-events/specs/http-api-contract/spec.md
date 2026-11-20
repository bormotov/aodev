# Spec Delta

## MODIFIED Requirements

### Requirement: Producer-attributable events carry their own author

The v1 API SHALL include `author`, with the same identity shape as `Message.author`, in
`memory.recalled`, `model.requested`, `model.delta`, `model.responded`, `tool.called`, and
`tool.returned`. A recall author SHALL have kind `memory` and the configured memory
implementation's stable opaque id. For events carrying a message, `author` MUST equal
`message.author` and the author in session history.

#### Scenario: A client resumes at a model delta

- **WHEN** a client resumes after the request event and receives a text or reasoning delta
- **THEN** the delta itself identifies the agent producing it by `kind` and `id`
- **AND** the identity agrees with the request and the persisted assistant response for that output

#### Scenario: An authoritative message is delivered

- **WHEN** a client receives `model.responded` or `tool.returned` and later reads the embedded
  message from session history
- **THEN** its event author, embedded message author, and stored message author are equal

#### Scenario: A successful recall is streamed

- **WHEN** a client receives `memory.recalled`
- **THEN** the event carries an `author` with kind `memory` and a stable id matching the author id pattern
- **AND** the event exposes only the recall producer identity alongside its existing event metadata
- **AND** the recall creates no transcript message or session participant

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
| `backend_error` during backend execution | Turn agent, including when the turn uses a backend override |
| `tool_error` during invocation | Resolved tool registration |
| `tool_error` during lookup | Tool registry |
| `max_steps_exceeded` | Turn agent |
| `event_limit_exceeded` | Turn runner |
| `session_not_found` | Session store |
| `session_conflict` | Session store |
| `storage_error` outside memory recall | Responsible store for a storage operation failure, or the turn runner for a general exception that it classifies as `storage_error` |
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
