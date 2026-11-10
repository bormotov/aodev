# Spec Delta

## MODIFIED Requirements

### Requirement: Turn failures are reported as events

The loop SHALL report a backend error, a tool error, an unknown session and an exceeded step limit as
`TurnFailed` with reasons `backend_error`, `tool_error`, `session_not_found` and
`max_steps_exceeded` respectively. A `backend_error` caused by a backend error MUST also carry that
error's kind. It MUST NOT raise for these conditions, MUST retain messages already appended to the
session, and MUST let task cancellation propagate.

#### Scenario: Unknown session

- **WHEN** a turn is started for a session id the store does not know
- **THEN** the stream ends with `TurnFailed` reason `session_not_found`

#### Scenario: Backend failure keeps partial history

- **WHEN** the backend raises during a turn after the user message was appended
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** the session still contains the appended user message

#### Scenario: Backend failure carries its kind

- **WHEN** the backend fails with an error of kind `timeout`
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** its `error_kind` is `timeout`

#### Scenario: Tool failure

- **WHEN** a tool raises while executing a requested call
- **THEN** the stream ends with `TurnFailed` reason `tool_error`

#### Scenario: Cancellation propagates

- **WHEN** the task running a turn is cancelled
- **THEN** cancellation propagates instead of being converted into a failure event
- **AND** the backend stream is cancelled

#### Scenario: Closing the event iterator cancels generation

- **WHEN** the consumer closes the event iterator while the backend is still streaming
- **THEN** the backend stream is cancelled and its connection is released promptly
- **AND** partial assistant text is not appended to the session
- **AND** the user message already appended stays in the session

## ADDED Requirements

### Requirement: The inference backend streams completion chunks

An inference backend MUST expose an asynchronous stream of completion chunks instead of returning a
single completion. A chunk is a text delta, a complete tool call, or a final chunk carrying a finish
reason and optional token usage. A stream MUST contain exactly one final chunk. A shared helper SHALL
collect a chunk stream into a completion for callers that need the aggregated result.

#### Scenario: Streamed completion

- **WHEN** a backend produces text for a prompt
- **THEN** the consumer receives one or more text-delta chunks in order
- **AND** the stream ends with exactly one final chunk

#### Scenario: Tool-call chunk

- **WHEN** the model requests a tool call
- **THEN** the stream carries a complete tool-call chunk with its name and arguments
- **AND** partial tool-call arguments are not streamed

#### Scenario: Collected completion

- **WHEN** a chunk stream is collected
- **THEN** the resulting completion contains the concatenated text, every tool call and the final
  finish reason
- **AND** it carries token usage when the stream reported it

### Requirement: Completion requests carry optional sampling parameters

A completion request SHALL carry the prompt messages, the advertised tool specs, and the optional
sampling parameters `temperature` and `max_tokens`. A completion SHALL report its finish reason and
optional token usage.

#### Scenario: Sampling parameters passed through

- **WHEN** a request specifies a temperature and a maximum token count
- **THEN** the backend receives both values with the prompt

#### Scenario: Completion metadata

- **WHEN** a completion is produced
- **THEN** it carries a finish reason
- **AND** it carries token usage when the backend reported it

### Requirement: A turn emits text deltas before the aggregated response

Between `ModelRequested` and `ModelResponded`, a turn MUST emit one `ModelDelta` event for each text
delta received from the backend, in the order received. `ModelResponded` MUST still carry the fully
aggregated completion, so consumers that ignore deltas keep working.

#### Scenario: Delta ordering

- **WHEN** the backend streams several text deltas during one step
- **THEN** the turn emits one `ModelDelta` per delta in the same order
- **AND** every `ModelDelta` appears after `ModelRequested` and before `ModelResponded`

#### Scenario: Aggregated response

- **WHEN** the deltas for a step have been emitted
- **THEN** `ModelResponded` carries the concatenated text and all tool calls
- **AND** the terminal event is unchanged

### Requirement: Backend failures expose a machine-readable kind

A backend error MUST carry one of the kinds `unavailable`, `timeout`, `model_not_found`, `rejected`,
`server_error` or `bad_response`, so callers can react without parsing message text.

#### Scenario: Error kind is available

- **WHEN** a backend operation fails
- **THEN** the raised backend error exposes one of the defined kinds
- **AND** its message remains human-readable
