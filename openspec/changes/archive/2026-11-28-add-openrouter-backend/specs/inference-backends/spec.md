# Spec Delta

## ADDED Requirements

### Requirement: OpenRouter streams chat completions

OpenRouter SHALL provide stateless streamed chat completions. It SHALL emit answer and available textual reasoning as distinct incremental deltas. A successful stream SHALL emit exactly one final chunk with its finish reason, provider model identity and token counts when reported.

#### Scenario: OpenRouter sends a final usage frame

- **WHEN** OpenRouter sends SSE keepalive comments, output deltas, a finish reason, an accounting frame repeating that reason, and the completion marker
- **THEN** output deltas retain their order and the final chunk carries the reported token usage

### Requirement: OpenRouter supports client tool calls

OpenRouter SHALL advertise client tool mode, send tool definitions when supplied, and preserve provider call IDs across assistant calls and tool results. The backend SHALL expose complete tool calls only after the entire stream has completed successfully. The agent loop SHALL continue to execute the advertised tools.

#### Scenario: Interleaved tool calls complete successfully

- **WHEN** the provider interleaves fragments of several indexed calls and ends the stream successfully
- **THEN** the backend emits complete calls in index order and the follow-up request links each tool result to its original call ID

#### Scenario: A stream fails after sending tool fragments

- **WHEN** the provider sends a terminal error or truncates the stream after sending tool fragments
- **THEN** the backend reports the failure and emits neither a tool call nor a successful final chunk

### Requirement: OpenRouter exposes models and readiness

OpenRouter SHALL serve sorted, deduplicated provider model IDs through the existing backend catalog. Each completion SHALL use the effective turn model, then the configured default. Readiness SHALL check credentials and the configured default's catalog presence without generating.

#### Scenario: No default model is configured

- **WHEN** an enabled credentialed OpenRouter backend has no default model
- **THEN** model discovery remains available and an agent can generate with an explicitly selected catalog model
- **AND** the readiness check reports the missing default and a completion without any model fails with `model_not_found` before contacting OpenRouter

#### Scenario: An enabled entry has a default model

- **WHEN** its credential is accepted and the exact configured model ID appears in the catalog
- **THEN** the readiness check reports success without sending a completion request

#### Scenario: An operator checks or opens the catalog of a disabled entry

- **WHEN** the OpenRouter entry is configured-disabled
- **THEN** readiness and catalog responses report unavailability without contacting OpenRouter

### Requirement: OpenRouter failures use shared backend errors

The adapter SHALL classify transport, HTTP, and in-stream failures using the shared backend error kinds and safe diagnostics. Each request SHALL make one attempt. Cancellation and iterator closure SHALL promptly release the underlying response.

#### Scenario: Rate limit before or during streaming

- **WHEN** the provider reports a rate limit in an HTTP response or a terminal streaming error
- **THEN** the backend reports `rate_limited` without retrying or exposing the provider's raw error body

#### Scenario: A streamed completion is cancelled

- **WHEN** the caller cancels or closes the iterator before completion
- **THEN** the response is closed promptly and no more chunks are emitted
