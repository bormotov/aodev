# Spec Delta

## MODIFIED Requirements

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
