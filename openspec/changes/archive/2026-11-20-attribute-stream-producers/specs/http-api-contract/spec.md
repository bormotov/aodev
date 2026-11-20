# Spec Delta

## ADDED Requirements

### Requirement: Producer-attributable events carry their own author

The v1 API SHALL include `author`, with the same identity shape as `Message.author`, in `model.requested`, `model.delta`, `model.responded`, `tool.called`, and `tool.returned`. For events carrying a message, `author` MUST equal `message.author` and the author in session history.

#### Scenario: A client resumes at a model delta

- **WHEN** a client resumes after the request event and receives a text or reasoning delta
- **THEN** the delta itself identifies the agent producing it by `kind` and `id`
- **AND** the identity agrees with the request and the persisted assistant response for that output

#### Scenario: An authoritative message is delivered

- **WHEN** a client receives `model.responded` or `tool.returned` and later reads the embedded message from session history
- **THEN** its event author, embedded message author, and stored message author are equal

### Requirement: Tool call events name the caller and resolved executor

The `author` of `tool.called` SHALL identify the invoking agent. When the executor is resolved, `tool_author` MUST identify that producer using the same source-qualified identity as its output. `tool_author` SHALL be omitted if no producer resolves. Result linkage SHALL continue to use the call id.

#### Scenario: A resolved tool is about to run

- **WHEN** a source-qualified tool or a subagent registered as a tool is called
- **THEN** `tool.called` identifies the caller and executor before the result is available
- **AND** output produced by the tool is attributed to that executor in `tool.returned`

#### Scenario: A call names an unresolved tool

- **WHEN** `tool.called` reports a call for which no tool is resolved
- **THEN** it identifies the invoking agent and omits `tool_author`

### Requirement: Failed turns expose their source

A newly finalized failed `Turn` SHALL expose its recorded `source` in the turn endpoint and in both source fields of any emitted `turn.failed` event. The shape SHALL match `Message.author`. Runtime sources SHALL use kind `runtime` with stable opaque ids independent of deployment node and process. Turns with other statuses SHALL omit the field.

#### Scenario: A newly finalized failure is attributed by reason

- **WHEN** a turn ends with a failure
- **THEN** the recorded source SHALL follow this table, and `reason`, `error_kind`, and `detail` retain their semantics

| Failure reason | Source |
| --- | --- |
| `backend_error` | Turn agent, including when the turn uses a backend override |
| `tool_error` during invocation | Resolved tool registration |
| `tool_error` during lookup | Tool registry |
| `max_steps_exceeded` | Turn agent |
| `event_limit_exceeded` | Turn runner |
| `session_not_found` | Session store |
| `session_conflict` | Session store |
| `storage_error` | Responsible store for a storage operation failure, or the turn runner for a general exception that it classifies as `storage_error` |
| `server_shutdown` | Turn runner |
| `server_restarted` | Turn runner that reconciles the orphaned turn |

#### Scenario: Attributed failure is available through the turn operation

- **WHEN** a failed event is emitted and the client fetches the failed turn, including after the event retention period
- **THEN** the failed event's top-level `source`, its embedded turn's `source`, and the fetched turn's `source` identify the same producer or runtime component

#### Scenario: An orphaned turn is reconciled after a restart

- **WHEN** startup reconciliation marks an orphaned turn failed
- **THEN** the durable turn carries reason `server_restarted` and the runtime identity of the component that reconciled it

#### Scenario: A legacy failure remains readable

- **WHEN** a client fetches an older failed turn recorded without a source
- **THEN** the turn remains readable with its original reason and an absent `source`

## MODIFIED Requirements

### Requirement: Conformance backend profile

To test turns deterministically without a model, an implementation started in conformance mode SHALL expose a backend with id `conformance`: the reply contains the text of the last user message delivered in at least two `model.delta` events; a user message starting with `/tool <name> <rest>` causes one tool call, its result and a final reply; `/fail` makes the backend fail; `/slow` keeps the turn running until cancelled. The reserved conformance tool name `fail` causes a resolved tool invocation to fail.

#### Scenario: Conformance backend echoes last user message

- **WHEN** the `conformance` backend receives a turn
- **THEN** the reply contains the last user message text in at least two `model.delta` events

#### Scenario: Conformance exercises both failure sources

- **WHEN** separate turns submit `/fail` and `/tool fail example`
- **THEN** `/fail` produces `backend_error` with the model producer as its source
- **AND** `/tool fail example` produces `tool_error` with a source equal to the call's `tool_author`

#### Scenario: Conformance exhausts the step budget

- **WHEN** a turn submits `/tool echo example` with a per-turn `max_steps` of one
- **THEN** the turn fails with `max_steps_exceeded`
- **AND** the model request, failed event, and fetched failed turn identify the same agent
