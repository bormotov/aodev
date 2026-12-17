# Spec Delta

## MODIFIED Requirements

### Requirement: Turn lifecycle - terminal status
A turn SHALL end in exactly one terminal status: `finished`, `failed` or `cancelled`. A failed turn SHALL carry `reason`, `error_kind` and `detail`. Reasons include `backend_error`, `tool_error`, `max_steps_exceeded`, `session_conflict`, `storage_error` and `server_restarted`. Clients MUST tolerate unknown reasons. A tool failure SHALL NOT end a turn: its diagnostic is delivered as a tool result and the turn continues. `tool_error` remains a known reason for turns recorded by earlier releases.

#### Scenario: Turn ends in exactly one terminal status
- **WHEN** a turn completes
- **THEN** the turn has exactly one of `finished`, `failed`, `cancelled`

#### Scenario: A tool failure does not fail the turn
- **WHEN** a tool call fails during a turn
- **THEN** the turn can still end with status `finished`

### Requirement: Conformance backend profile
To test turns deterministically without a model, an implementation started in conformance mode SHALL expose a backend with id `conformance`: the reply contains the text of the last user message delivered in at least two `model.delta` events; a user message starting with `/tool <name> <rest>` causes one tool call, its result and a final reply; `/fail` makes the backend fail; `/slow` keeps the turn running until cancelled. The reserved conformance tool name `fail` causes a resolved tool invocation to fail, and that failure is reported as a tool result without failing the turn.

#### Scenario: Conformance backend echoes last user message
- **WHEN** the `conformance` backend receives a turn
- **THEN** the reply contains the last user message text in at least two `model.delta` events

#### Scenario: Conformance exercises both failure sources

- **WHEN** separate turns submit `/fail` and `/tool fail example`
- **THEN** `/fail` produces `backend_error` with the model producer as its source
- **AND** `/tool fail example` returns the tool diagnostic as a result and the turn finishes
  without `turn.failed`

#### Scenario: Conformance exhausts the step budget

- **WHEN** a turn submits `/tool echo example` with a per-turn `max_steps` of one
- **THEN** the turn fails with `max_steps_exceeded`
- **AND** the model request, failed event, and fetched failed turn identify the same agent

### Requirement: The event stream reports the diagnostic of an attempted client tool call

An attempted client-mode tool call that fails with a recorded diagnostic SHALL emit `tool.returned`
with the persisted message and the same call id, and the turn SHALL continue. The return event
author SHALL identify the diagnostic's executor. Every sibling call SHALL be represented by its own
reply in session history. The `tool_result` text SHALL match the plain-language diagnostic in the
linked tool message in the event and in session history.

#### Scenario: A resolved tool invocation raises

- **WHEN** a client observes a failed invocation
- **THEN** it receives a linked diagnostic in `tool.returned`
- **AND** no `turn.failed` follows and a later `model.responded` shows the model reacting to it

#### Scenario: A sibling call follows a failure

- **WHEN** the stored call list contains a failed call and a later call
- **THEN** the later call is invoked and has its own linked reply in session history

#### Scenario: The client reads a known error after reopening a chat

- **WHEN** a failed invocation has a known safe cause and the client later reads the session messages
- **THEN** the linked tool message contains the same cause in words as the streamed `tool_result`
