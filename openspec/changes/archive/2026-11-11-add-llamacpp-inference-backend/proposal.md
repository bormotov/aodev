# Proposal

## Why

The first real backend, Ollama, talks to a separate server over HTTP. The project also needs inference that runs inside the Python process: no extra server to install or keep running, direct control over the model file, and good use of Apple Silicon through Metal. `llama-cpp-python` provides this.

A second, non-HTTP implementation is also the test of the streaming protocol introduced by the previous change: if streaming, cancellation, errors and configuration only make sense for HTTP, this change will expose it before the API contract freezes those shapes.

## What Changes

### Backend (`aodev-inference`), NEW

- `LlamaCppBackend`, kind `llamacpp`, built on `llama-cpp-python` and its chat-completion API with streaming. Parameters: `model_path` (required GGUF file; `~` expanded, relative paths resolved against the config file's directory) or `model` (Hugging Face Hub model ID, e.g. `meta-llama/Llama-2-7b-chat-hf`, resolved to a local GGUF file via HF cache and downloaded if missing), optional `n_ctx`, `n_gpu_layers` (default: offload everything), `n_batch`, `n_threads`, `seed`, `chat_format` (default: template embedded in the model file), `supports_tools` (default `false`), `verbose` (default `false`).
- `llama-cpp-python` is a required dependency of `aodev-inference`, installed by default with `uv sync`. The library is imported lazily, only when a `llamacpp` backend is created. If missing, startup fails with a clear message naming the dependency and install documentation, with exit code 2. Tests never require a model, but do require the library.
- Model loaded lazily on first request, kept for process lifetime, one instance per backend id. Listing or checking backends does not load a model unless asked to. `aclose()` releases it.
- A single llama.cpp context is not safe for concurrent use. Generations on one backend are serialised (`asyncio.Lock`); the blocking generation runs in a dedicated worker thread and tokens are handed to the event loop through a queue.
- Cancellation sets a cancel flag checked between tokens, then closes the generator. Cancellation latency is at most one token; long prompt evaluation before the first token may not be interruptible.
- Mapping isolated in one module; streamed chunks become `TextDelta`, `ToolCallChunk` and `Done`. Token usage reported only when the library provides it.
- When `supports_tools` is `false` and a request carries tool specs, the backend fails with `rejected`. When `true`, calls are returned as `ToolCallChunk`.
- Errors map onto `BackendError` kinds: missing model file → `model_not_found`; failed load → new kind `load_failed`; prompt does not fit `n_ctx` → new kind `context_length_exceeded`. `timeout` and `unavailable` do not apply.
- Logging follows project policy: `INFO` records carry backend id, model file name, load time, `n_ctx`, `n_gpu_layers`, GPU offload support, generation duration and tokens per second; never prompt or response text. Native library output suppressed by default.

### Protocol (`aodev-core`), MODIFIED

- `InferenceBackend` gains `aclose()` (async, idempotent, default no-op for stateless backends).
- `BackendError.kind` gains `load_failed` and `context_length_exceeded`.

### Configuration and CLI

- `[[backends]]` entries with `kind = "llamacpp"` supported by the registry; `docs/aodev.example.toml` gets an example entry.
- `aodev backends check ID` verifies the model file exists and is readable. New `--load` flag also loads the model and reports load time and GPU offload support; without `--load` it never loads.
- New `aodev hf cache list` command lists models in the Hugging Face cache (model names, file sizes, paths), mirroring native `hf cache list`.

### Tests

- A seam for creating the llama.cpp model object lets tests inject a fake, so no library and no model are needed: streamed text, tool-call output, cancellation at a token boundary, serialisation of concurrent requests, no overlap after cancellation, missing file, load failure, context overflow, `supports_tools = false` rejection, `aclose()` releasing the model.
- Protocol contract tests parametrised over stub, Ollama (fake server) and llama.cpp (fake model).
- Optional integration test marked `integration` and `llamacpp`, runs a real small GGUF model; skipped unless `AODEV_LLAMACPP_MODEL` is set, excluded from default `pytest` run.
- HF cache listing tests verify `hf cache list` output matches native `hf cache list`.
- Model name resolution tests verify HF Hub model ID resolves to a cached or downloaded GGUF file.

### Repo and docs

- `docs/` note on installing `llama-cpp-python` on Apple Silicon: prebuilt Metal wheel or source build with `CMAKE_ARGS="-DGGML_METAL=on"`; arm64-native Python required; verify GPU offload is active. `.python-version` and `requires-python` must not move beyond what wheels support without checking first.
- `.gitignore`: add `*.gguf` and `models/`; model files never committed.
- `AGENTS.md`: document `llama-cpp-python` as a required dependency and `llamacpp` marker.

## Capabilities

### New Capabilities

- `llamacpp-backend`: An in-process llama.cpp inference backend kind streaming completion chunks through the existing streaming protocol, with lazy model loading, per-backend serialisation, cancellation and failure classification.
- `hf-cache`: Hugging Face Hub cache listing tooling — `aodev hf cache list` shows cached models usable for inference, mirroring native `hf cache list`.

### Modified Capabilities

- `agent-loop`: Protocol gains `aclose()` on `InferenceBackend`; `BackendError.kind` gains `load_failed` and `context_length_exceeded`.
- `backend-config`: `llamacpp` kind added to the registry; new configuration parameters (`model_path`, `model`, `n_ctx`, `n_gpu_layers`, `n_batch`, `n_threads`, `seed`, `chat_format`, `supports_tools`, `verbose`). `model` accepts a Hugging Face Hub model ID resolved via HF cache. `llama-cpp-python` is a required dependency.
- `cli`: `backends check ID` gains `--load` flag to load the model and report load time and GPU offload support. New `aodev hf cache list` command.
- `inference-backends`: New `llamacpp` backend kind added alongside `stub` and `ollama`.
- `logging`: Native library output suppression and GPU offload reporting added to backend logging conventions.

## Impact

- Modified capabilities: `inference-backends`, `backend-config`, `agent-loop`, `cli`, `logging`.
- New capabilities: `llamacpp-backend`, `hf-cache`.
- Affected code: `py/packages/{core,inference,server}`, `docs/`, `AGENTS.md`, `.gitignore`, `aodev-inference` package metadata (`llama-cpp-python` as a required dependency).
- Breaking: none beyond additive protocol changes (`aclose`, new error kinds). The API contract is not affected.

## Non-Goals

Multiple models per process or model swapping, embeddings, grammar/JSON-constrained output, KV-cache reuse, speculative decoding, GPU memory budgeting, multi-GPU, serving the model to other processes, and a llama.cpp HTTP server (planned as a separate OpenAI-compatible backend).
