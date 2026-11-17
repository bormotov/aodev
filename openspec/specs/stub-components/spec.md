# stub-components Specification

## Purpose

Provides deterministic stand-in implementations of every external dependency so the agent loop can be
exercised and verified without a model, a database or real tools.

## Requirements

### Requirement: The stub inference backend reports the prompt it received

The stub backend MUST accept a backend name and, for every completion request, stream text that names
the backend, states how many messages the prompt contained, and reproduces every prompt message
verbatim as a `role: content` line. The reply MUST state that no real inference was performed. The
reply MUST be split into several deterministic text deltas that concatenate to the same text.

#### Scenario: Prompt echo

- **WHEN** the stub backend receives a request with a named backend and three prompt messages
- **THEN** the reply names the backend and states that three messages were received
- **AND** the reply contains each message's role and content verbatim
- **AND** the reply states that no real inference was performed

#### Scenario: Deterministic replies

- **WHEN** the same request is sent twice
- **THEN** both replies are identical

#### Scenario: Streamed reply

- **WHEN** the stub backend streams a text reply
- **THEN** it emits several text deltas
- **AND** the concatenated deltas equal the reply text
- **AND** the stream ends with exactly one final chunk

### Requirement: The stub backend can produce a tool call on demand

When the last prompt message is a user message beginning with `/tool <name> <rest>`, the stub backend
MUST stream one tool-call chunk with that name and arguments `{"raw": "<rest>"}` instead of text,
followed by a final chunk. When the last prompt message has role `tool`, it MUST stream the normal
text reply.

#### Scenario: Tool directive

- **WHEN** the last prompt message is the user message `/tool echo hello world`
- **THEN** the stream contains one tool call named `echo` with arguments `{"raw": "hello world"}`
- **AND** the stream ends with a final chunk

#### Scenario: Reply after a tool result

- **WHEN** the last prompt message has role `tool`
- **THEN** the stream contains the normal text reply quoting the prompt

### Requirement: The in-memory session store keeps sessions for the process lifetime

The stub session store implements the full session store protocol in memory for the lifetime of the
process: it creates sessions carrying an immutable agent snapshot, retrieves them, appends messages
in order with an optional expected count, lists sessions newest-updated first with an opaque cursor,
sets and reads titles, deletes sessions, resolves unique id prefixes, and closes idempotently. It
reports unknown sessions through the dedicated session-not-found error and stale writes through
session conflict. It stays available for tests and for `--ephemeral` runs.

#### Scenario: Round trip

- **WHEN** a session is created and a message is appended
- **THEN** retrieving the session returns the same identifier and the appended message

#### Scenario: Unknown session

- **WHEN** an unknown identifier is retrieved
- **THEN** the store raises the session-not-found error

#### Scenario: Create stores the agent snapshot

- **WHEN** a session is created with an agent configuration
- **THEN** the created session carries that agent configuration as an immutable snapshot

#### Scenario: Append with expected count

- **WHEN** a message is appended with an expected count matching the stored count
- **THEN** the message is stored

#### Scenario: Append with stale expected count

- **WHEN** a message is appended with an expected count that differs from the stored count
- **THEN** the store raises session conflict

#### Scenario: List newest-updated first

- **WHEN** sessions are updated at different times
- **THEN** the list returns them in descending update order

#### Scenario: Set and read title

- **WHEN** a title is set on a session
- **THEN** retrieving the session returns the new title

#### Scenario: Delete removes the session

- **WHEN** a session is deleted
- **THEN** retrieving it raises the session-not-found error

#### Scenario: Unique prefix resolves

- **WHEN** a prefix matches exactly one session
- **THEN** the store returns that session's full id

#### Scenario: Ambiguous prefix

- **WHEN** a prefix matches more than one session
- **THEN** the store raises an ambiguous session id error

#### Scenario: Close is idempotent

- **WHEN** close is called twice on the store
- **THEN** both calls complete without error

### Requirement: The stub memory reports the recall arguments it received

The stub memory MUST return exactly one record whose text states the query and the limit it received,
and MUST NOT return different results for the same arguments.

#### Scenario: Recall echo

- **WHEN** memory is queried with a query and a limit
- **THEN** exactly one record is returned
- **AND** its text contains both the query and the limit

### Requirement: The stub tool reports its name and arguments

The stub tool MUST accept a name, return result text that states the tool name and the arguments it
received, and preserve its name for registry lookup.

#### Scenario: Tool invocation

- **WHEN** the stub tool named `echo` is invoked with arguments `{"raw": "hello"}`
- **THEN** the result text contains `echo` and `hello`

### Requirement: The stub tool registry resolves tools by name

The tool registry MUST return a registered tool by its name and MUST report an unknown name through
the tool-not-found error.

#### Scenario: Known and unknown tools

- **WHEN** a tool named `echo` is registered and looked up by that name
- **THEN** the same tool is returned
- **AND** looking up any other name reports the tool-not-found error

### Requirement: Stub components perform no external I/O

Stub implementations MUST NOT contact a network service, read or write files, or require
configuration, so that running a turn with them succeeds on any machine.

#### Scenario: Offline turn

- **WHEN** a turn runs entirely with stub components
- **THEN** it completes without network or filesystem access

### Requirement: Stub can emit reasoning
The stub SHALL emit the text after `/think ` as reasoning before its normal reply.

#### Scenario: Reasoning trigger
- **WHEN** the user input starts with `/think example`
- **THEN** a reasoning delta contains `example` before the reply text

### Requirement: The stub backend reports deterministic generation metadata

When a turn completes, the stub backend's completion MUST carry a stable model identifier, a finish
reason, and token usage, so the resulting assistant message's generation metadata is reproducible
across runs and can be asserted without a real model. The same request MUST always yield identical
generation metadata.

#### Scenario: Generation metadata is present on a reply

- **WHEN** the stub backend completes a normal text turn
- **THEN** the assistant message's generation names the backend and a stable model
- **AND** the generation reports a finish reason

#### Scenario: Generation metadata is deterministic

- **WHEN** the same request is sent twice
- **THEN** both turns report identical model, finish reason and usage

#### Scenario: Generation metadata accompanies a tool call

- **WHEN** the stub backend produces a tool call via `/tool <name> <rest>`
- **THEN** the assistant message carrying the tool call reports generation metadata
- **AND** that metadata is identical to a repeated run of the same request
