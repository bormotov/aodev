# inference-backends Specification

## Purpose

Defines the first real inference adapter: streaming text and tool calls from Ollama over HTTP,
mapping between the domain objects and Ollama's chat format, classifying failures, releasing
connections on cancellation, and reporting readiness.

## Requirements

### Requirement: The Ollama backend streams completions over HTTP

The `ollama` kind SHALL send a chat request to the configured `base_url` and `model` and stream
newline-delimited JSON responses. Text fragments MUST be emitted as text deltas and the stream MUST
end with exactly one final chunk carrying a finish reason and optional token usage.

#### Scenario: Streamed text

- **WHEN** the server streams several content fragments followed by a done message
- **THEN** the backend emits one text delta per fragment in order
- **AND** the stream ends with exactly one final chunk

#### Scenario: Token usage

- **WHEN** the server reports prompt and completion token counts
- **THEN** the final chunk carries those counts

### Requirement: Domain messages and tools map to Ollama's chat format

The backend SHALL convert system, user and assistant messages, assistant tool calls, tool results and
advertised tool specs to Ollama's chat format, and convert its tool calls back to domain tool calls.
The mapping MUST be isolated so it can be verified without a live server.

#### Scenario: Tool call round trip

- **WHEN** the server returns a tool call for a name and arguments
- **THEN** the backend emits a tool-call chunk with that name and those arguments

#### Scenario: Tool result mapping

- **WHEN** the prompt contains a message with role `tool`
- **THEN** the outgoing request represents it as a tool result linked to its call identifier

#### Scenario: Tool specs mapping

- **WHEN** the request advertises tool specs
- **THEN** the outgoing request includes their names, descriptions and parameter schemas

### Requirement: Missing tool-call identifiers are generated

When the server does not supply an identifier for a tool call, the backend MUST generate one through
the injected identifier generator, so the resulting call is linkable to its tool result.

#### Scenario: Generated call identifier

- **WHEN** the server returns a tool call without an identifier
- **THEN** the emitted tool call has a non-empty generated identifier

### Requirement: Ollama failures are classified

The backend MUST translate transport and protocol failures into the shared backend error kinds:
`unavailable` for connection refused or DNS failure, `timeout` for an idle read timeout,
`model_not_found` for a missing model, `rejected` for HTTP 4xx, `server_error` for HTTP 5xx, and
`bad_response` for malformed or truncated streams. The error detail MUST name which timeout fired.

#### Scenario: Missing model

- **WHEN** the server answers that the configured model is not available
- **THEN** the backend raises an error of kind `model_not_found`

#### Scenario: Connection refused

- **WHEN** no server listens at the configured address
- **THEN** the backend raises an error of kind `unavailable`

#### Scenario: Idle timeout

- **WHEN** the server stops sending data for longer than the read timeout
- **THEN** the backend raises an error of kind `timeout`
- **AND** the detail identifies the read timeout

#### Scenario: Truncated stream

- **WHEN** the response ends before a final chunk arrives
- **THEN** the backend raises an error of kind `bad_response`

#### Scenario: HTTP status mapping

- **WHEN** the server returns a 4xx or 5xx status
- **THEN** the backend raises `rejected` or `server_error` respectively

### Requirement: Cancellation releases the HTTP connection

Cancelling or closing the chunk iterator MUST abort the HTTP request and release its connection
promptly. The backend MUST NOT continue consuming the response after cancellation.

#### Scenario: Cancel mid-stream

- **WHEN** the consumer stops iterating while the server is still streaming
- **THEN** the underlying request is closed
- **AND** no further chunks are emitted

### Requirement: The backend reports readiness

The backend SHALL expose a readiness check returning whether the server answers and whether the
configured model is available locally, with a human-readable detail on failure. The check MUST NOT
load or generate with the model.

#### Scenario: Ready backend

- **WHEN** the server answers and the configured model is present
- **THEN** the readiness check reports success

#### Scenario: Model missing

- **WHEN** the server answers but the configured model is absent
- **THEN** the readiness check reports failure with a detail naming the model

### Requirement: Backend logging omits prompt and response text

Backend records at `INFO` MUST carry the backend identifier, model, durations and token counts only.
Prompt text, response text and tool arguments MUST appear only at `DEBUG` level, and a resolved secret
MUST never appear at any level.

#### Scenario: Streaming turn logs metadata

- **WHEN** a streamed turn completes at `INFO` level
- **THEN** the records contain the backend identifier, model, duration and token counts
- **AND** they contain no prompt or response text

### Requirement: The backend does not retry or fall back

A failed request MUST surface as a backend error. The backend MUST NOT retry the request, switch to
another model, or fall back to another backend in this change.

#### Scenario: Single attempt

- **WHEN** a request fails with a classified error
- **THEN** the error is raised without a retry
- **AND** no other backend is invoked
