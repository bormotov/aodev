# Spec Delta

## ADDED Requirements

### Requirement: Reflection streams chat completions

Reflection SHALL stream chat completions from the hosted API. It SHALL expose answer and reasoning fragments as distinct incremental deltas in provider order. A successful stream SHALL emit exactly one final chunk with the finish reason, provider model identity when supplied, and prompt and completion token counts when reported.

#### Scenario: Usage arrives after the finish reason

- **WHEN** Reflection emits reasoning, answer text, a finish reason, a usage chunk with no choices and the `[DONE]` marker
- **THEN** the backend emits the reasoning and text separately and includes the reported counts in the final chunk

#### Scenario: Send existing conversation history

- **WHEN** the prompt includes previous assistant messages without reasoning
- **THEN** the backend submits the supported conversation history using Reflection's missing-reasoning strategy
- **AND** it omits stored reasoning and unknown transcript parts from the request

### Requirement: Reflection integrates with client tool calling

Reflection SHALL declare client tool mode, stateless generation and usage reporting. It SHALL submit advertised function definitions, reconstruct fragmented tool calls, and preserve the provider call IDs in subsequent assistant and tool messages. The existing agent loop SHALL execute complete calls.

#### Scenario: Round-trip multiple tool calls

- **WHEN** Reflection returns interleaved fragments for multiple indexed calls in a successfully completed stream
- **THEN** the backend emits one complete call per index in ascending index order with its original ID, name and decoded object arguments
- **AND** the next request carries each resulting tool message linked to its original call ID

#### Scenario: Incomplete or malformed tool call

- **WHEN** a call has no ID or name, or its assembled arguments do not form a JSON object
- **THEN** the stream fails with `bad_response` before any call from that completion is exposed for execution

### Requirement: Reflection exposes its current model catalog and readiness

Reflection SHALL publish case-sensitive provider model IDs in sorted, deduplicated order through the existing model catalog, independently of readiness and the default model. Readiness SHALL check access to the configured default using model metadata without generating. Each completion SHALL use the effective turn model if present, then the configured default.

#### Scenario: Discover models without a default

- **WHEN** Reflection returns a valid model list and no default model is configured
- **THEN** the catalog succeeds, including when the list is empty
- **AND** readiness reports the missing default and a completion without a model reports `model_not_found` without contacting Reflection

#### Scenario: Use a model selected by an agent

- **WHEN** an agent uses a model selected from the live catalog
- **THEN** every provider request in its turn, including after tool results, uses that exact model ID without changing the backend default

#### Scenario: Default model is unavailable

- **WHEN** the model metadata check reports that the default is missing or inaccessible
- **THEN** readiness reports failure with a safe diagnostic

### Requirement: Reflection failures use shared backend errors

Reflection SHALL classify provider and transport failures into the existing backend error kinds and use safe diagnostic text. Each request SHALL make one attempt. Cancellation and iterator closure SHALL release the underlying request promptly.

#### Scenario: Provider rejects a request or becomes unavailable

- **WHEN** the provider reports an unknown or inaccessible model, a context overflow, a rate limit, or an authentication or permission failure
- **THEN** the backend reports `model_not_found`, `context_length_exceeded`, `rate_limited`, or `rejected`, respectively
- **AND** the detail contains no credential, provider response body, prompt or tool arguments

#### Scenario: Transport fails or a stream terminates early

- **WHEN** a connection cannot be established, a configured timeout fires, or a stream ends without a valid finish and `[DONE]`
- **THEN** the backend reports `unavailable`, `timeout`, or `bad_response`, respectively
- **AND** a failed stream emits neither a successful final chunk nor any buffered tool calls

#### Scenario: Provider sends an in-stream error

- **WHEN** Reflection sends a documented upstream-unavailable error event after output has started
- **THEN** the backend reports `unavailable` and releases the request without retrying

#### Scenario: Consumer cancels mid-stream

- **WHEN** the consumer cancels or closes the iterator during generation
- **THEN** the response is closed and no further chunks are consumed
