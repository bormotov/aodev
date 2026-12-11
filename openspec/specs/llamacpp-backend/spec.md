# llamacpp-backend Specification

## Purpose
Defines an in-process llama.cpp inference backend kind that streams completion chunks through the existing streaming protocol, with lazy model loading, per-backend serialisation, cancellation and failure classification.

## Requirements

### Requirement: The llamacpp backend streams completion chunks

The `llamacpp` kind SHALL load a GGUF model file and stream chat completions as text deltas, tool-call chunks and a final `Done` chunk, exactly like other streaming backends. Structured tool calls SHALL support object arguments and JSON object arguments split across deltas. Calls SHALL retain provider IDs when present and receive one generated ID per call otherwise.

#### Scenario: Streamed text

- **WHEN** the backend streams chat completion tokens
- **THEN** each token fragment becomes one `TextDelta` in order
- **AND** the stream ends with exactly one final `Done` chunk carrying a finish reason

#### Scenario: Tool-call chunks

- **WHEN** the model emits tool calls and `supports_tools` is true
- **THEN** each complete tool call becomes one `ToolCallChunk`
- **AND** partial tool-call arguments are not streamed

#### Scenario: Interleaved structured deltas

- **WHEN** one completion streams fragments for multiple indexed calls
- **THEN** the adapter emits the assembled calls in index order before the terminal chunk

### Requirement: Model loading is lazy

The backend MUST NOT load a model at configuration time or during `backends list`. It SHALL load the selected model on the first completion request and keep it loaded for subsequent requests using that model. When a request selects a different model, the backend SHALL release the previously loaded native model before loading the newly selected model.

#### Scenario: Listing does not load

- **WHEN** `backends list` runs against a `llamacpp` backend
- **THEN** no model file is opened and no native library is initialised

#### Scenario: First request loads

- **WHEN** the first completion request arrives for a `llamacpp` backend
- **THEN** the selected model file is loaded and kept for subsequent requests using that model

#### Scenario: Switching agent models releases the previous model

- **WHEN** a serialized completion request selects a different model from the one currently loaded
- **THEN** the backend releases the previously loaded model before loading the newly selected model

### Requirement: Model can be specified by Hugging Face Hub name

The `model` parameter accepts a Hugging Face Hub model ID (e.g. `meta-llama/Llama-2-7b-chat-hf`) and resolves it to a local GGUF file via the Hugging Face Hub cache. If the model is not yet cached, it is downloaded on first use.

#### Scenario: Model name resolution from cache

- **WHEN** `model` names a Hugging Face Hub model already present in the HF cache
- **THEN** the backend resolves it to the cached GGUF file without downloading

#### Scenario: Model name resolution downloads missing model

- **WHEN** `model` names a Hugging Face Hub model not present in the HF cache
- **THEN** the backend downloads the model on first use and resolves it to a local GGUF file

#### Scenario: Missing HF Hub model

- **WHEN** `model` names a Hugging Face Hub model that does not exist
- **THEN** the backend fails with an error naming the model

### Requirement: Agent model selection overrides the llama.cpp backend default

The llama.cpp backend SHALL use a non-null model identifier supplied with a completion request in preference to its configured `model` or `model_path`. A request identifier MAY append `:QUANT` to a Hugging Face repository ID to select the GGUF file whose filename ends with that quantization. When no request model is supplied, it SHALL use the configured backend source with existing precedence and behavior.

#### Scenario: Generate with an agent-specific Hub model

- **WHEN** a completion request supplies an explicit Hugging Face model ID to a llama.cpp backend
- **THEN** the backend resolves that ID through the Hugging Face cache or downloads its GGUF on first use
- **AND** the completion uses the resolved model

#### Scenario: Generate with the backend default

- **WHEN** a completion request supplies no model identifier
- **THEN** the backend uses its configured `model_path` or `model` according to existing precedence

#### Scenario: Agent-specific model cannot be resolved

- **WHEN** a completion request's explicit model identifier cannot be found or accessed
- **THEN** the backend returns the existing classified model resolution failure for that identifier

#### Scenario: Select a GGUF quantization from a Hub repository

- **WHEN** a completion request supplies a repository ID with a `:QUANT` suffix
- **THEN** the backend selects a cached or downloadable GGUF file whose filename ends with that quantization
- **AND** it reports a model-not-found failure when the repository has no matching GGUF file

### Requirement: Context size defaults to the model metadata

When `n_ctx` is omitted or zero, the llama.cpp backend SHALL use the context length declared by the loaded model's metadata. A positive configured `n_ctx` SHALL remain an explicit context limit.

#### Scenario: Use model metadata by default

- **WHEN** a llama.cpp backend loads a model without an explicit positive `n_ctx`
- **THEN** it uses the context length declared by that model's metadata

#### Scenario: Override the model context length

- **WHEN** a llama.cpp backend is configured with a positive `n_ctx`
- **THEN** it uses that configured context limit instead of the metadata value

### Requirement: Model loading failures are classified

A missing or unreadable model file MUST raise `model_not_found`. A corrupt file, insufficient memory or unsupported architecture MUST raise `load_failed`.

#### Scenario: Missing model file

- **WHEN** `model_path` names a file that does not exist
- **THEN** the backend raises `BackendError` of kind `model_not_found`
- **AND** its detail names the missing file

#### Scenario: Corrupt model file

- **WHEN** `model_path` names a file that is not a valid GGUF model
- **THEN** the backend raises `BackendError` of kind `load_failed`

### Requirement: Generations are serialised per backend

A single llama.cpp context is not safe for concurrent use. Generations on one backend MUST be serialised so concurrent requests wait their turn and never overlap.

#### Scenario: Concurrent requests wait

- **WHEN** two completion requests arrive for the same backend at the same time
- **THEN** the second waits for the first to finish before starting
- **AND** no two generations run simultaneously on one context

#### Scenario: No overlap after cancellation

- **WHEN** a cancelled generation has fully stopped
- **THEN** a following request starts only after the cancelled worker has released the lock

### Requirement: Cancellation stops generation at a token boundary

Cancelling or closing the chunk iterator MUST stop generation promptly. Cancellation latency is at most one token; long prompt evaluation before the first token may not be interruptible.

#### Scenario: Cancel mid-stream

- **WHEN** the consumer closes the stream while tokens are still arriving
- **THEN** no further chunks are emitted and the worker stops
- **AND** cancellation takes at most one token boundary

### Requirement: Tool support is declared

When `supports_tools` is false and a request carries tool specs, the backend MUST fail with `rejected` instead of silently dropping the tools.

#### Scenario: Tools rejected when unsupported

- **WHEN** `supports_tools` is false and a request advertises tool specs
- **THEN** the backend raises `BackendError` of kind `rejected`
- **AND** its detail says tool calling is not supported

### Requirement: Context overflow is classified

A prompt that does not fit into `n_ctx` MUST raise `context_length_exceeded`.

#### Scenario: Prompt too long

- **WHEN** the prompt plus generated tokens would exceed `n_ctx`
- **THEN** the backend raises `BackendError` of kind `context_length_exceeded`

### Requirement: Backend logging omits prompt and response text

Backend records at `INFO` MUST carry backend id, model file name, load time, `n_ctx`, `n_gpu_layers`, GPU offload support, generation duration and tokens per second only. Prompt text, response text and tool arguments MUST appear only at `DEBUG` level. Native library output MUST NOT reach stdout.

#### Scenario: Metadata logged at info

- **WHEN** a streamed turn completes at `INFO` level
- **THEN** the records contain backend id, model file name, load time, `n_ctx`, `n_gpu_layers`, GPU offload support, duration and tokens per second
- **AND** they contain no prompt or response text

### Requirement: `aclose` releases the model

The backend MUST expose `aclose()` that releases the loaded model. After `aclose()`, no further chunks can be produced from that backend instance.

#### Scenario: Release on close

- **WHEN** `aclose()` is called on a backend with a loaded model
- **THEN** the model is released and subsequent requests fail or reload

### Requirement: llama.cpp reports model identity
The backend SHALL report the model file name in completion metadata and SHALL treat inline reasoning markers as ordinary text in this change.

#### Scenario: Completion model
- **WHEN** llama.cpp completes a model call
- **THEN** the completion identifies the model file name

### Requirement: Gemma 4 tool-call frames are recognized

For a recognized Gemma 4 chat template and a request with advertised tools, the adapter SHALL translate complete model tool-call frames into typed calls if the provider exposes the frames as response content. It SHALL preserve surrounding text and prevent duplicate dispatch when the same call is also represented in structured deltas.

#### Scenario: Tool frame split across chunks

- **WHEN** a Gemma 4 response streams a complete tool-call frame across multiple chunks
- **THEN** its name and arguments arrive as one typed call
- **AND** the frame is absent from assistant text

#### Scenario: Plain text is displayed

- **WHEN** a reply contains ordinary prose, JSON without a tool-call frame, or markers outside the supported template or tool-enabled request
- **THEN** that text is not dispatched as a tool call

### Requirement: Malformed tool-call responses fail before dispatch

An invalid, incomplete or ambiguous tool-call response SHALL fail with backend error kind `bad_response`. Tool arguments SHALL decode to an object. Error details SHALL omit raw arguments.

#### Scenario: Incomplete tool call

- **WHEN** generation ends with an incomplete tool-call frame or incomplete structured arguments
- **THEN** no tool in that completion is dispatched and the turn reports `bad_response`

### Requirement: Decode JSON-wrapped tool calls from llama.cpp content

For tool-enabled requests, the llama.cpp backend SHALL decode content frames in the form `<tool_call>{...}</tool_call>` when the frame body is a JSON object with a non-empty `name` and an `arguments` object or JSON-encoded object string. A malformed frame SHALL fail the completion without dispatching a tool.

#### Scenario: Dispatch a JSON-wrapped tool call

- **WHEN** a tool-enabled response contains a valid `<tool_call>` JSON frame
- **THEN** the backend emits a typed tool call with the frame's name and decoded arguments
- **AND** the frame is omitted from visible assistant text

#### Scenario: Reject malformed JSON-wrapped tool arguments

- **WHEN** a tool-enabled response contains an invalid JSON frame or arguments value
- **THEN** the backend returns `bad_response` and dispatches no tool

### Requirement: Tool results continue the llama.cpp turn

The backend SHALL represent prior assistant calls and the corresponding tool results in the next model request, preserving their association. Execution SHALL use the agent loop and its existing registry and turn limits.

#### Scenario: Workspace call and continuation

- **WHEN** a model calls an available workspace tool
- **THEN** the agent emits and stores the call and its result with the same identifier
- **AND** the next generation receives the result and can produce the final reply
