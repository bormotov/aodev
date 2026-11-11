# agent-loop Specification

## Purpose

Defines the vocabulary and behaviour of an agent turn: the domain objects exchanged between
components, the interfaces the loop drives, the event stream a turn produces, and how turns fail.

## Requirements

### Requirement: A turn emits a typed event stream with exactly one terminal event

Running a turn SHALL produce an ordered stream of typed events. The stream MUST end with exactly one
terminal event: `TurnFinished` on success or `TurnFailed` on failure. No event may follow the terminal
event.

#### Scenario: Successful turn

- **WHEN** a turn completes with a text reply
- **THEN** the stream contains a `TurnStarted` event and ends with exactly one `TurnFinished` event
- **AND** no `TurnFailed` event is emitted

#### Scenario: Failed turn

- **WHEN** a turn cannot complete
- **THEN** the stream ends with exactly one `TurnFailed` event carrying a reason and detail
- **AND** no `TurnFinished` event is emitted

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session, append the user message to its history, recall memory exactly once
with the user input as the query and a default limit of three records, and build the backend prompt
from the agent system prompt, one system message containing the recalled memory, and the session
history in order.

#### Scenario: Prompt composition

- **WHEN** a turn starts with a user input
- **THEN** memory is queried exactly once with that input and a limit of three
- **AND** the prompt begins with the agent system prompt followed by one system message containing
  the recalled records
- **AND** the prompt then contains the session history ending with the new user message

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session
- **THEN** its prompt contains the user and assistant messages from the first turn before the new
  user message

### Requirement: Tool calls are executed until a text reply is produced

When a completion contains tool calls, the loop SHALL execute each call, append the assistant message
and the resulting tool messages, and request another completion. A turn MUST make at most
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

The loop SHALL report a backend error, a tool error, an unknown session, an exceeded step limit, a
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

#### Scenario: Session conflict ends the turn

- **WHEN** two turns append to the same session with a stale expected count
- **THEN** the losing turn's stream ends with `TurnFailed` reason `session_conflict`
- **AND** the messages already appended remain in the session

#### Scenario: Storage error ends the turn

- **WHEN** the session store refuses to open or write the database
- **THEN** the stream ends with `TurnFailed` reason `storage_error`

### Requirement: Turns are read-only with respect to memory

A turn SHALL only read memory. It MUST NOT store anything in memory, even though the memory contract
exposes a write operation for future use.

#### Scenario: Completed turn stores nothing

- **WHEN** a turn finishes successfully
- **THEN** no memory record is written

### Requirement: Time and identifiers are injected

A turn MUST obtain the current time and every new identifier only from injected clock and identifier
generator dependencies, whose defaults are UTC now and a random 32-character hex string. Two runs
with the same inputs and the same injected values MUST produce the same identifiers and event order.

#### Scenario: Deterministic run

- **WHEN** the same turn is run twice with a fixed clock and identifier generator
- **THEN** both runs produce the same message and session identifiers
- **AND** both runs produce the same event order

### Requirement: Domain objects are immutable and node-agnostic

The domain objects exchanged between components MUST be immutable, use opaque string identifiers, and
carry no node, host or placement concept. A turn MUST be able to run for any caller-supplied opaque
session identifier without additional host context.

#### Scenario: Opaque session identifier

- **WHEN** a turn runs for a session whose identifier is an arbitrary opaque string
- **THEN** the turn completes without requiring a node or host field

### Requirement: Messages support four roles

A message MUST carry one of the roles `system`, `user`, `assistant` or `tool`, and its content MUST be
preserved verbatim by the components that pass it through.

#### Scenario: Tool result message

- **WHEN** a tool call is executed
- **THEN** the resulting tool message has role `tool` and its content is the tool result text

### Requirement: Component interfaces are asynchronous where they perform I/O

The inference backend, session store, memory, tool and tool registry contracts MUST expose
asynchronous operations for anything that may perform I/O, and the loop MUST await them. Backends
that hold external resources SHALL expose `aclose()` to release them.

#### Scenario: Async execution

- **WHEN** the loop calls the backend, store, memory or a tool
- **THEN** the call is awaited rather than executed synchronously

#### Scenario: Backend close releases resources

- **WHEN** `aclose()` is called on a backend that holds external resources
- **THEN** those resources are released
- **AND** calling `aclose()` again is safe and has no effect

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
`server_error`, `bad_response`, `load_failed` or `context_length_exceeded`, so callers can react
without parsing message text.

#### Scenario: Error kind is available

- **WHEN** a backend operation fails
- **THEN** the raised backend error exposes one of the defined kinds
- **AND** its message remains human-readable

### Requirement: The loop passes the stored message count on every append
The loop remembers how many messages the session holds and passes it as the expected count on each
append, so concurrent writers cannot silently interleave messages in one conversation.

#### Scenario: Expected count matches on continue
- **WHEN** a turn continues a session whose message count has not changed since it was loaded
- **THEN** the append uses the stored count and succeeds

#### Scenario: Expected count mismatch ends the turn
- **WHEN** a turn continues a session that another writer has appended to in the meantime
- **THEN** the append raises `SessionConflict` and the turn ends with `TurnFailed` reason
  `session_conflict`
