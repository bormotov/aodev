# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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

### Requirement: Decode JSON-wrapped tool calls from llama.cpp content

For tool-enabled requests, the llama.cpp backend SHALL decode content frames in the form `<tool_call>{...}</tool_call>` when the frame body is a JSON object with a non-empty `name` and an `arguments` object or JSON-encoded object string. A malformed frame SHALL fail the completion without dispatching a tool.

#### Scenario: Dispatch a JSON-wrapped tool call

- **WHEN** a tool-enabled response contains a valid `<tool_call>` JSON frame
- **THEN** the backend emits a typed tool call with the frame's name and decoded arguments
- **AND** the frame is omitted from visible assistant text

#### Scenario: Reject malformed JSON-wrapped tool arguments

- **WHEN** a tool-enabled response contains an invalid JSON frame or arguments value
- **THEN** the backend returns `bad_response` and dispatches no tool
