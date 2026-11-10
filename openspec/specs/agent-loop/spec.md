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

The loop SHALL report a backend error, a tool error, an unknown session and an exceeded step limit as
`TurnFailed` with reasons `backend_error`, `tool_error`, `session_not_found` and
`max_steps_exceeded` respectively. It MUST NOT raise for these conditions, MUST retain messages
already appended to the session, and MUST let task cancellation propagate.

#### Scenario: Unknown session

- **WHEN** a turn is started for a session id the store does not know
- **THEN** the stream ends with `TurnFailed` reason `session_not_found`

#### Scenario: Backend failure keeps partial history

- **WHEN** the backend raises during a turn after the user message was appended
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** the session still contains the appended user message

#### Scenario: Tool failure

- **WHEN** a tool raises while executing a requested call
- **THEN** the stream ends with `TurnFailed` reason `tool_error`

#### Scenario: Cancellation propagates

- **WHEN** the task running a turn is cancelled
- **THEN** cancellation propagates instead of being converted into a failure event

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
asynchronous operations for anything that may perform I/O, and the loop MUST await them.

#### Scenario: Async execution

- **WHEN** the loop calls the backend, store, memory or a tool
- **THEN** the call is awaited rather than executed synchronously
