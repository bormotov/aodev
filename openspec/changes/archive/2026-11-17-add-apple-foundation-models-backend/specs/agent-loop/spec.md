# Spec Delta

## ADDED Requirements

### Requirement: Backend capabilities govern tool execution
Backends SHALL declare tool mode `none`, `client`, or `native`, statefulness and whether they report usage. The loop SHALL reject a request with advertised tools and mode `none` as backend error `rejected` before generation. Native mode receives a loop-owned executor; client mode does not.

#### Scenario: Unsupported tools
- **WHEN** an agent advertises tools to a backend with tool mode `none`
- **THEN** the turn ends with backend error kind `rejected` before calling the backend

### Requirement: Conversation affinity is optional
Completion requests SHALL carry the opaque session id as an optional conversation id while retaining the complete authoritative message list.

#### Scenario: Stateless backend
- **WHEN** a stateless backend receives a conversation id
- **THEN** it can ignore that id and process the complete messages

### Requirement: Native tool execution is visible and bounded
The loop SHALL execute native callbacks through its registry and emit and persist assistant tool calls and tool results in chronological order, interleaved with streamed text. The initial backend call consumes one step; each native tool call consumes one further step before execution. A call without budget SHALL end the turn as `max_steps_exceeded`.

#### Scenario: Native tool call
- **WHEN** a native backend invokes a tool
- **THEN** the loop emits `ToolCalled` and `ToolReturned` and persists the corresponding assistant and tool messages before the final assistant message

#### Scenario: Budget exhausted
- **WHEN** a native tool call would exceed `max_steps`
- **THEN** the call is not executed and the turn ends with `max_steps_exceeded`

### Requirement: Extended backend error vocabulary
Backend errors SHALL additionally support `rate_limited`, `refused` and `unsupported_language`. They SHALL end turns with `backend_error` and the corresponding error kind.

#### Scenario: Refusal
- **WHEN** a backend declines a request on safety grounds
- **THEN** the turn fails with `backend_error` and kind `refused`

## MODIFIED Requirements

### Requirement: Tool calls are executed until a text reply is produced

In client tool mode, when a completion contains tool calls, the loop SHALL execute each call, append the assistant message
and the resulting tool messages, and request another completion. A client-mode turn MUST make at most
`max_steps` backend calls, defaulting to eight, and each backend call and tool execution MUST appear
in the event stream.

#### Scenario: Tool step

- **WHEN** the backend returns a completion containing a tool call
- **THEN** the stream reports the tool call and its result
- **AND** the loop requests another completion whose prompt includes the assistant and tool messages
- **AND** the turn finishes when a completion contains text and no tool calls

#### Scenario: Step limit exceeded

- **WHEN** the backend keeps returning tool calls and `max_steps` backend calls have been made
- **THEN** the turn ends with `TurnFailed` reason `max_steps_exceeded`

### Requirement: Turn failures are reported as events

The loop SHALL report a backend error, a client-mode tool error, an unknown session, an exceeded step limit, a
session conflict and a storage error as `TurnFailed` with reasons `backend_error`, `tool_error`,
`session_not_found`, `max_steps_exceeded`, `session_conflict` and `storage_error` respectively. A
`backend_error` caused by a backend error MUST also carry that error's kind. It MUST NOT raise for
these conditions, MUST retain messages already appended to the session, and MUST let task
cancellation propagate.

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

- **WHEN** a tool raises while executing a requested client-mode call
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

#### Scenario: Session conflict ends the turn

- **WHEN** two turns append to the same session with a stale expected count
- **THEN** the losing turn's stream ends with `TurnFailed` reason `session_conflict`
- **AND** the messages already appended remain in the session

#### Scenario: Storage error ends the turn

- **WHEN** the session store refuses to open or write the database
- **THEN** the stream ends with `TurnFailed` reason `storage_error`

### Requirement: Backend failures expose a machine-readable kind

A backend error MUST carry one of the kinds `unavailable`, `timeout`, `model_not_found`, `rejected`,
`server_error`, `bad_response`, `load_failed`, `context_length_exceeded`, `rate_limited`, `refused` or `unsupported_language`, so callers can react
without parsing message text.

#### Scenario: Error kind is available

- **WHEN** a backend operation fails
- **THEN** the raised backend error exposes one of the defined kinds
- **AND** its message remains human-readable
