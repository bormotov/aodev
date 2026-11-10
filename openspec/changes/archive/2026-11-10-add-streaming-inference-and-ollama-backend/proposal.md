# Proposal

## Why

The agent loop currently runs against a non-streaming stub. A stub cannot reveal what real inference
demands of our abstractions: token streaming, tool-call formats, failure modes (connection refused,
timeouts, missing model), cancellation mid-generation, and how backends are configured and selected.
Those shapes will be frozen by the HTTP API contract soon, so they must be validated against a real
backend first.

Ollama over HTTP is the lowest-friction first real backend: it runs as a separate process, adds no
native dependencies to this repository, and handles model management itself. An in-process backend
(llama.cpp) is deliberately a separate, following change.

## What Changes

### Inference protocol (`aodev-core`) — BREAKING, internal

- `InferenceBackend` has one required method, `stream(request) -> AsyncIterator[CompletionChunk]`,
  replacing `complete`. A helper in core collects a chunk stream into a `Completion`, so backends do
  not implement both.
- `CompletionChunk` is one of: `TextDelta(text)`, `ToolCallChunk(call)` (a complete `ToolCall`;
  streaming of partial tool-call arguments is out of scope), and exactly one final
  `Done(finish_reason, usage)`. `usage` (prompt and completion token counts) is optional.
- `CompletionRequest` carries the messages, the tool specs, and the optional sampling parameters
  `temperature` and `max_tokens`. `Completion` gains `finish_reason` and optional `usage`.
- `BackendError` gains a machine-readable `kind`: `unavailable` (connection refused, DNS), `timeout`,
  `model_not_found`, `rejected` (HTTP 4xx), `server_error` (HTTP 5xx), `bad_response` (malformed or
  truncated stream).
- Optional `check()` returns `BackendStatus(ok, detail)`, a cheap readiness probe used by the CLI.

### Loop and events (`aodev-core`)

- New event `ModelDelta(step, text)`, emitted for every text delta between `ModelRequested` and
  `ModelResponded`. `ModelResponded` still carries the full aggregated completion, so existing
  consumers keep working.
- `TurnFailed` with reason `backend_error` additionally carries `error_kind` (the
  `BackendError.kind`).
- Cancellation: cancelling or closing the event iterator mid-generation cancels the backend stream
  and releases its connection promptly. Partial assistant text is not appended to the session; the
  user message already appended stays.
- The stub backend is updated to stream (deterministic split of its reply into several deltas), so the
  streaming paths of the loop are tested without any network.

### Backend registry and configuration (`aodev-core` types, `aodev-server` wiring)

- A backend is a named resource: `BackendConfig(id, kind, params)`. `AgentConfig` refers to a backend
  by `backend_id`. No node or host concept is introduced; ids are opaque strings.
- Configuration lives in a TOML file with `[[backends]]` entries (`id`, `kind`, plus kind-specific
  keys). Path: `--config` / `AODEV_CONFIG`, default `./aodev.toml`. If the file is absent, a built-in
  default exposes only the stub backend, so the project still runs out of the box.
- Secrets are never stored in the file: a key is referenced by the name of an environment variable
  (`api_key_env`). Secrets are never logged.
- `BackendRegistry` maps `kind` to a factory. Initial kinds: `stub`, `ollama`. An unknown kind or
  invalid parameters fail at startup with a clear message and exit code 2.

### Ollama backend (`aodev-inference`)

- `OllamaBackend`, kind `ollama`, talks to Ollama's native chat API over HTTP with `httpx` (async,
  streamed newline-delimited JSON). Parameters: `base_url` (default `http://127.0.0.1:11434`),
  `model`, `connect_timeout`, `read_timeout` (maximum idle time between chunks; default long enough
  to cover model loading), optional `keep_alive`, and an `options` table passed through to the model.
- Message and tool mapping: roles, assistant tool calls, tool results and tool specs are converted to
  and from Ollama's format in one isolated module. Tool-call ids that the server does not provide are
  generated through the injected `IdGenerator`.
- Failures are mapped to the `BackendError` kinds above; a missing model yields `model_not_found`.
  No retries and no fallback to another backend in this change.
- `check()` verifies that the server answers and that the configured model is available locally.
- Logging follows the project policy: `INFO` records carry backend id, model, durations and token
  counts, never prompt or response text; text appears at `DEBUG` only.

### CLI (`aodev-server`)

- `--backend ID` replaces `--backend-name` on `aodev run` and `aodev chat`; `--config PATH` is added.
- Text deltas are printed to stdout as they arrive. With `--show-events` the event trace on stderr
  includes `ModelDelta` lines.
- New commands: `aodev backends list` (configured ids and kinds) and `aodev backends check ID` (runs
  `check()`, exit code 0 if ok, otherwise 1).

### Tests

- Protocol contract tests, parametrised over implementations (stub, and Ollama against a fake server):
  a stream ends with exactly one `Done`; the concatenated deltas equal the collected completion text;
  cancellation stops the stream; every failure surfaces as a `BackendError` with a `kind`.
- Ollama backend against a fake server (`httpx` mock transport or a small local app) producing
  streamed JSON lines: text stream, tool call, 404 for a missing model, connection refused, idle
  timeout, stream cut mid-response, cancellation closing the connection.
- Loop tests for `ModelDelta` ordering, cancellation without persisting partial text, and `error_kind`
  on `TurnFailed`.
- One optional integration test against a real Ollama, marked `integration` and skipped unless
  `AODEV_OLLAMA_URL` and `AODEV_OLLAMA_MODEL` are set; excluded from the default `pytest` run.

### Repo and docs

- `docs/aodev.example.toml` with the stub and Ollama backends; `.gitignore`: add `aodev.toml`.
- `AGENTS.md`: backend configuration convention, secrets via environment variables, the `integration`
  test marker.
- Dependencies: `httpx` becomes a runtime dependency of `aodev-inference`; TOML is parsed with the
  standard library (`tomllib`).

## Capabilities

### New Capabilities

- `backend-config`: named backend resources, the TOML configuration file, environment and option
  precedence, secret indirection through environment variables, the kind-to-factory registry, and
  startup validation of unknown kinds or invalid parameters.
- `inference-backends`: the real Ollama HTTP adapter — request and response mapping, streaming
  transport, failure-kind mapping, cancellation, readiness checking, and its logging policy.

### Modified Capabilities

- `agent-loop`: the inference protocol becomes streaming, `CompletionRequest` gains sampling
  parameters, `Completion` gains finish reason and usage, `BackendError` gains a kind, a `ModelDelta`
  event is added, backend failures carry `error_kind`, and cancellation releases the backend stream
  without persisting partial text.
- `stub-components`: the stub inference backend streams its reply as deterministic text deltas
  instead of returning one completion.
- `cli`: `--backend` and `--config` replace `--backend-name`, replies stream to stdout as deltas
  arrive, event display includes `ModelDelta`, and the `backends list` / `backends check` commands are
  added.
- `logging`: backend records add backend id, model, durations and token counts at `INFO`, while prompt
  and response text remain `DEBUG`-only.

## Follow-up Changes

- **`add-llamacpp-inference-backend`**: in-process inference through `llama-cpp-python`, built with
  Metal on Apple Silicon. It is separate on purpose because its risk profile differs: a native build
  that must be an optional dependency extra; blocking calls that need a worker thread; cancellation
  of a running generation; a context that is not safe for concurrent use and so needs serialised
  access; model load and unload lifecycle and memory use; chat-template and tool-calling differences
  between models; GGUF file management. It plugs into the protocol and configuration defined here,
  and being a second, non-HTTP implementation it will confirm that the protocol is not shaped by
  HTTP.
- An OpenAI-compatible HTTP backend (reaches llama.cpp server, vLLM, LM Studio, `mlx-lm` server and
  cloud providers), reusing this change's HTTP plumbing.

## Non-Goals

Retries, fallbacks, rate limiting and scheduling across backends; embeddings; multimodal input;
structured-output constraints; token counting beyond what the backend reports; streaming of partial
tool-call arguments; the HTTP API and its contract; any `node` dimension.

## Impact

- **Code**: `py/packages/core` (domain, errors, protocols, events, loop), `py/packages/inference`
  (stub streaming and Ollama adapter), `py/packages/server` (config loading, wiring, CLI).
- **Docs/config**: `docs/aodev.example.toml`, `AGENTS.md`, `.gitignore`.
- **Dependencies**: `httpx` for `aodev-inference`; `tomllib` from the standard library.
- **Breaking, internal to Python only**: `InferenceBackend.complete` is removed in favour of
  `stream`; `--backend-name` is replaced by `--backend`. The API contract is not affected.
- **Unaffected**: `api/`, `api/conformance/`, `rs/`, `web/`, `tools/`.

## Risks and Open Questions

- Ollama's native API and its tool-calling and reasoning ("thinking") output evolve. The mapping is
  isolated in one module, and its details must be verified against current Ollama documentation
  during implementation.
- Reasoning/thinking output: proposed to ignore it in this change and revisit with the API contract.
- Where the model name lives: proposed in the backend configuration only, with no per-agent override
  yet.
- First-token latency while a model loads can be long on a cold start; the default `read_timeout`
  must be generous, and the error detail must say which timeout fired.
- Event and chunk shapes harden further here; they remain internal until the API change.
