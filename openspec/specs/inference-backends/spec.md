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
configured default model is available locally when a default is set, with a human-readable detail
on failure. A missing default SHALL use the catalog backend readiness diagnostic. The check MUST
NOT load or generate with the model.

#### Scenario: Ready backend

- **WHEN** the server answers and the configured model is present
- **THEN** the readiness check reports success

#### Scenario: Model missing

- **WHEN** the server answers but the configured model is absent
- **THEN** the readiness check reports failure with a detail naming the model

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

### Requirement: The llamacpp backend streams completions in-process

The `llamacpp` kind SHALL load a GGUF model file and stream chat completions as text deltas,
tool-call chunks and a final `Done` chunk, exactly like other streaming backends. The model is
loaded lazily on first request and kept for the process lifetime.

#### Scenario: Streamed text

- **WHEN** the backend streams chat completion tokens
- **THEN** each token fragment becomes one `TextDelta` in order
- **AND** the stream ends with exactly one final `Done` chunk carrying a finish reason

#### Scenario: Tool-call chunks

- **WHEN** the model emits tool calls and `supports_tools` is true
- **THEN** each complete tool call becomes one `ToolCallChunk`

### Requirement: llamacpp failures are classified

The `llamacpp` backend MUST translate failures into the shared backend error kinds: `model_not_found`
for a missing or unreadable model file, `load_failed` for a corrupt file, insufficient memory or
unsupported architecture, `context_length_exceeded` for a prompt that does not fit into `n_ctx`, and
`rejected` when `supports_tools` is false and tool specs are present.

#### Scenario: Missing model

- **WHEN** `model_path` names a file that does not exist
- **THEN** the backend raises `BackendError` of kind `model_not_found`

#### Scenario: Load failure

- **WHEN** the model file is not a valid GGUF model
- **THEN** the backend raises `BackendError` of kind `load_failed`

#### Scenario: Context overflow

- **WHEN** the prompt plus generated tokens would exceed `n_ctx`
- **THEN** the backend raises `BackendError` of kind `context_length_exceeded`

#### Scenario: Tools unsupported

- **WHEN** `supports_tools` is false and a request advertises tool specs
- **THEN** the backend raises `BackendError` of kind `rejected`

### Requirement: Tool support is declared

When `supports_tools` is false and a request carries tool specs, the backend MUST fail with `rejected`
instead of silently dropping the tools. When `true`, calls produced by the model are returned as
`ToolCallChunk`; a model that emits plain text instead simply yields text.

#### Scenario: Tools rejected when unsupported

- **WHEN** `supports_tools` is false and a request advertises tool specs
- **THEN** the backend raises `BackendError` of kind `rejected`
- **AND** its detail says tool calling is not supported

### Requirement: Model name resolution via Hugging Face Hub

The `llamacpp` backend accepts a `model` parameter naming a Hugging Face Hub model (e.g. `meta-llama/Llama-2-7b-chat-hf`). The backend resolves it to a local GGUF file via the HF Hub cache, downloading on first use if not cached.

#### Scenario: Model name resolved from HF cache

- **WHEN** `model` names a Hugging Face Hub model present in the local HF cache
- **THEN** the backend resolves it to the cached GGUF file without downloading

#### Scenario: Model name resolution downloads missing model

- **WHEN** `model` names a Hugging Face Hub model not present in the local HF cache
- **THEN** the backend downloads the model on first use

### Requirement: Cancellation releases the llama.cpp context

Cancelling or closing the chunk iterator MUST stop generation promptly at a token boundary. The
llama.cpp context MUST NOT continue consuming after cancellation.

#### Scenario: Cancel mid-stream

- **WHEN** the consumer stops iterating while tokens are still arriving
- **THEN** the underlying generation is stopped
- **AND** no further chunks are emitted

### Requirement: Ollama reasoning and model identity
The Ollama backend SHALL map separate thinking output to reasoning deltas, expose a `think` backend setting, and report the actual model name when available. It SHALL map only text content into model prompts.

#### Scenario: Ollama returns thinking
- **WHEN** Ollama returns a separate thinking field
- **THEN** the stream includes reasoning deltas and identifies the model when supplied

### Requirement: Existing backends declare capabilities

Stub and Ollama SHALL declare client tool mode; llama.cpp SHALL declare client mode only when
configured to support tools and otherwise none. Each backend SHALL accurately declare
statefulness and usage reporting.

#### Scenario: Tool-disabled llama.cpp
- **WHEN** llama.cpp is configured without tool support
- **THEN** it declares tool mode `none`

#### Scenario: Ollama model rejects tools
- **WHEN** an Ollama model does not support advertised tools
- **THEN** its existing request-time rejection is preserved

### Requirement: Ollama exposes a live model catalog
Ollama model discovery SHALL read the configured instance's `/api/tags` with the backend's credentials and timeouts. It SHALL return distinct model identifiers in stable lexical order, retaining tags and case. Discovery SHALL require neither a configured default model nor a successful readiness check and SHALL perform no model load or generation.

#### Scenario: Catalog is available without a ready default
- **WHEN** the provider lists models and the configured default is absent or unset
- **THEN** discovery returns the listed identifiers
- **AND** readiness still reflects the status of the configured default

#### Scenario: The provider has no models
- **WHEN** Ollama successfully returns an empty model list
- **THEN** discovery succeeds with an empty list

#### Scenario: The catalog cannot be read
- **WHEN** the request fails or the response violates the catalog shape
- **THEN** discovery reports a failure

### Requirement: Ollama uses the selected generation model
Each Ollama completion SHALL use the model bound to the effective turn configuration when present and otherwise use the backend default. The selected model SHALL apply to every completion in the turn without changing the shared backend default.

#### Scenario: Agents on one backend use different models
- **WHEN** concurrent turns on one Ollama backend have different captured model bindings
- **THEN** each request to Ollama carries its own bound identifier, including requests following client tool results

#### Scenario: The captured model has been removed
- **WHEN** Ollama reports that the model requested by an existing session is missing
- **THEN** the turn fails through the existing `model_not_found` path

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
- **AND** readiness reports the missing default and a completion without a model reports `model_required` without contacting Reflection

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
- **AND** the readiness check reports the missing default and a completion without any model fails with `model_required` before contacting OpenRouter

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
