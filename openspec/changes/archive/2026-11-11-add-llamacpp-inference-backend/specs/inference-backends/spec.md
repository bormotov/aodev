# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
