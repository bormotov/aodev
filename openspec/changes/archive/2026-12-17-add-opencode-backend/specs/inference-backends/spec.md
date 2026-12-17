# Spec Delta

## ADDED Requirements

### Requirement: OpenCode streams chat completions

The `opencode` backend SHALL stream chat completions from the OpenCode inference gateway over its OpenAI-compatible Chat Completions API. It SHALL emit answer text and available reasoning as distinct incremental deltas, and a successful stream SHALL end with exactly one final chunk carrying the finish reason, the provider model identity when supplied, and token counts when reported.

#### Scenario: Streamed text, reasoning and usage

- **WHEN** the gateway streams reasoning, text fragments, a finish reason, a usage frame and the completion marker
- **THEN** reasoning and text are emitted separately in provider order
- **AND** exactly one final chunk carries the finish reason and the reported token counts

### Requirement: OpenCode supports client tool calls

OpenCode SHALL advertise client tool mode, send advertised tool definitions, reconstruct fragmented indexed calls and preserve provider call IDs across assistant calls and tool results. It SHALL expose complete tool calls only after the stream has completed successfully, and the existing agent loop SHALL execute them.

#### Scenario: Interleaved tool calls complete successfully

- **WHEN** the provider interleaves fragments of several indexed calls and ends the stream successfully
- **THEN** the backend emits complete calls in index order and the follow-up request links each tool result to its original call ID

#### Scenario: A stream fails after sending tool fragments

- **WHEN** the provider sends a terminal error or truncates the stream after sending tool fragments
- **THEN** the backend reports the failure and emits neither a tool call nor a successful final chunk

### Requirement: OpenCode requests carry the conversation session

When a completion request carries a conversation identifier, the OpenCode backend SHALL send it as the `x-opencode-session` header on every request of that turn, including requests following tool results. A request without a conversation identifier SHALL send no session header.

#### Scenario: Session header is stable across a tool round trip

- **WHEN** a turn sends a prompt, receives a tool call and sends the tool result back
- **THEN** both requests carry the same `x-opencode-session` value

#### Scenario: No conversation identifier

- **WHEN** a completion request has no conversation identifier
- **THEN** the outgoing request has no session header

### Requirement: OpenCode exposes its model catalog and readiness

OpenCode SHALL serve sorted, deduplicated exact chat model IDs from the gateway model list through the existing backend catalog, omitting entries the gateway marks as non-chat. Readiness SHALL check the configured default's catalog presence and credential acceptance without generating. Each completion SHALL use the effective turn model, then the configured default.

#### Scenario: No default model is configured

- **WHEN** an enabled credentialed OpenCode backend has no default model
- **THEN** model discovery remains available and an agent can generate with an explicitly selected catalog model
- **AND** the readiness check reports the missing default and a completion without any model fails with `model_required` before contacting the gateway

#### Scenario: An enabled entry has a default model

- **WHEN** its credential is accepted and the exact configured model ID appears in the catalog
- **THEN** the readiness check reports success without sending a completion request

#### Scenario: An operator checks or opens the catalog of a disabled entry

- **WHEN** the OpenCode entry is configured-disabled
- **THEN** readiness and catalog responses report unavailability without contacting the gateway

### Requirement: OpenCode failures use shared backend errors

The adapter SHALL classify transport, HTTP and in-stream failures into the shared backend error kinds with safe diagnostics. Each request SHALL make one attempt. Cancellation and iterator closure SHALL promptly release the underlying response.

#### Scenario: Rate limit before or during streaming

- **WHEN** the gateway reports a rate limit in an HTTP response or a terminal streaming error
- **THEN** the backend reports `rate_limited` without retrying or exposing the provider's raw error body

#### Scenario: The gateway rejects the credential

- **WHEN** the gateway answers with an authentication or permission failure
- **THEN** the backend reports `rejected` with a detail that names no credential value

#### Scenario: The stream terminates early

- **WHEN** the stream ends without a valid finish reason and completion marker
- **THEN** the backend reports `bad_response` and emits no successful final chunk

#### Scenario: A streamed completion is cancelled

- **WHEN** the caller cancels or closes the iterator before completion
- **THEN** the response is closed promptly and no more chunks are emitted

## MODIFIED Requirements

### Requirement: Catalog backend checks identify an unset default

A readiness check for an enabled Ollama, Reflection, OpenRouter, or OpenCode backend without a default SHALL report `ok: false` with a detail explaining that the check did not verify the provider or any model. The detail SHALL explain that an agent can select a model from the catalog, or the operator can set a backend default.

#### Scenario: Catalog backend without a default

- **WHEN** a caller checks an enabled catalog backend whose default is unset
- **THEN** the detail identifies the missing default and gives both configuration paths
- **AND** the check makes no provider request and does not imply that the backend or catalog is unavailable

#### Scenario: Configured default cannot be resolved

- **WHEN** a readiness probe determines that the configured default is unavailable in its catalog or metadata lookup
- **THEN** the detail identifies the configured default as the target and tells the operator to verify or change it

#### Scenario: The readiness probe itself fails

- **WHEN** a configured default cannot be checked because the provider is unreachable, rejects credentials, times out, or returns malformed metadata
- **THEN** the detail describes the probe failure where distinguishable and avoids asserting that the selected model is missing

### Requirement: Generation distinguishes a missing model choice

Ollama, Reflection, OpenRouter, and OpenCode SHALL fail with `model_required` if both the effective turn model and backend default are absent. llama.cpp SHALL fail with `model_required` only if the effective turn model and both backend `model_path` and `model` are absent. The failure SHALL identify the applicable source of the required model.

#### Scenario: Catalog backend needs a model for this turn

- **WHEN** neither the agent nor the backend supplies a model
- **THEN** generation fails before contacting the provider and explains that the agent may select a catalog model or inherit a configured backend default

#### Scenario: llama.cpp needs a model source

- **WHEN** an enabled llama.cpp backend has no effective turn model, no `model_path`, and no `model`
- **THEN** its check reports that the operator must set one of those backend options
- **AND** generation fails with `model_required` before loading or downloading a model

#### Scenario: A selected model cannot be used

- **WHEN** the provider reports the selected model missing or inaccessible, or llama.cpp cannot find the selected file or artifact
- **THEN** the failure retains `model_not_found` under the backend's existing resolution rules
- **AND** the detail identifies which model or source to verify, with safe context
- **AND** a generic endpoint, credential, transport, or load failure retains the applicable existing error rather than being reported as a missing model choice

#### Scenario: Apple or stub uses its platform or built-in model

- **WHEN** an Apple Foundation Models or stub backend has no configured model
- **THEN** it can use its normal model without a configuration error
- **AND** an Apple platform, SDK, or availability issue identifies the failing prerequisite instead of asking for a model selection
