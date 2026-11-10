# Design

## Context

The previous change (`add-streaming-inference-and-ollama-backend`) introduced the streaming
`InferenceBackend` protocol (`stream` → `AsyncIterator[CompletionChunk]`), `BackendError` with six
kinds, `BackendHealth`, the `BackendRegistry` with `stub` and `ollama` factories, TOML configuration
with `api_key_env` secret indirection, and the Ollama HTTP adapter. Everything is in place for a
second, non-HTTP backend: only the registry kind, configuration parameters and a new adapter are
missing, plus two additive protocol methods/kinds.

## Goals / Non-Goals

**Goals:**

- Add a `llamacpp` backend kind that streams completion chunks through the existing protocol.
- Lazy model loading (first request), one instance per backend id, `aclose()` to release.
- Per-backend generation serialisation so a single llama.cpp context is never used concurrently.
- Cancellation at token boundaries, with failure classification into `BackendError` kinds.
- `llama-cpp-python` as a required dependency of `aodev-inference`, installed by default.
- `backends check ID --load` to load the model and report load time + GPU offload support.

**Non-Goals:**

- Multiple models per process, model swapping, or sharing one loaded instance across backend ids.
- Embeddings, grammar/JSON-constrained output, prompt/KV-cache reuse, speculative decoding.
- GPU memory budgeting, multi-GPU, CUDA builds (the backend may work but is not tested).
- A llama.cpp HTTP server (planned separately as an OpenAI-compatible backend).
- Crashing out-of-process isolation — a native crash terminates the host process, accepted for MVP.

## Decisions

### 1. Lazy model loading, one instance per backend id

The model is loaded on the first completion request and kept for the process lifetime. Listing or
`check` without `--load` never opens the model file. Two backend ids pointing at the same model file
each get their own instance (with a log warning). This avoids eager startup cost and keeps `check`
fast.

Alternative: load eagerly at startup. Rejected — would slow startup and load models that are never
used.

### 2. Required dependency

`llama-cpp-python` is declared as a required dependency of `aodev-inference`, installed by default
with `uv sync`. It is imported lazily only when a `llamacpp` backend is constructed. If missing at
backend creation time, startup fails with a clear message naming the dependency and install
documentation, exit 2.

Alternative: optional extra. Rejected — the savings from optionality are very small; making it
required avoids a fragmented install story.

### 3. Model name resolution via Hugging Face Hub

The `llamacpp` backend accepts either `model_path` (a local GGUF file path) or `model` (a Hugging Face Hub model ID). When `model` is specified, the backend resolves it to a local GGUF file using the Hugging Face Hub cache: if the model is already cached (from a prior `huggingface-cli download` or `transformers` download), it is used directly; otherwise it is downloaded on first use. Model resolution happens lazily — only on the first completion request or `backends check --load`, never at configuration time.

Alternative: require only `model_path` and force users to manage downloads manually. Rejected — requiring users to manually locate and download GGUF files creates friction; supporting Hub model IDs matches how users discover models on Hugging Face.

### 5. Generation serialised with `asyncio.Lock` + worker thread

A single llama.cpp context is not thread-safe. Generations are serialised per backend with an
`asyncio.Lock`; the blocking `llama.cpp` generation runs in a dedicated worker thread and tokens are
handed to the event loop through an `asyncio.Queue`. The event loop is never blocked.

Alternative: run generation in a thread pool executor per request. Rejected — concurrent contexts on
the same model file would waste memory and could conflict.

### 6. Cancellation at token boundaries

Cancelling the stream sets a cancel flag checked between tokens, then closes the generator. Latency
is at most one token; long prompt evaluation before the first token may not be interruptible. The
lock is released only after the worker has actually stopped, so a following request never overlaps a
cancelled one.

Alternative: interrupt mid-evaluation. Rejected — llama.cpp does not support safe interruption mid
-eval.

### 7. Two new `BackendError` kinds

`load_failed` (corrupt file, insufficient memory, unsupported architecture) and
`context_length_exceeded` (prompt does not fit `n_ctx`). `timeout` and `unavailable` do not apply to
an in-process backend.

Alternative: reuse existing kinds. Rejected — load failure and context overflow are distinct from
network/timeout failures and callers need to distinguish them.

### 8. `InferenceBackend.aclose()` added to the protocol

Async, idempotent, default no-op for stateless backends. The Ollama backend closes its HTTP client;
the llama.cpp backend releases its model. The registry closes all created backends at shutdown.

Alternative: a separate `BackendCloseable` protocol. Rejected — `aclose()` on the backend itself is
simpler and matches the existing pattern where `BackendHealth` is separate only because readiness is
genuinely optional, while closing is universally applicable.

### 9. Configuration parameters

`model_path` (required, `~` expanded, relative resolved against config file directory) or `model`
(Hugging Face Hub model ID, resolved via HF cache), optional `n_ctx`, `n_gpu_layers` (default:
offload everything), `n_batch`, `n_threads`, `seed`, `chat_format` (default: model-embedded
template), `supports_tools` (default `false`), `verbose` (default `false`).

Alternative: `n_gpu_layers` default 0 (CPU only). Rejected — on Apple Silicon, Metal offload is the
main reason to use llama.cpp; "offload everything" gives the best out-of-box experience.

### 10. Tool support is model- and template-dependent

When `supports_tools` is false and tools are advertised, fail with `rejected`. When true, model
emitted calls become `ToolCallChunk`; plain-text models simply yield text.

Alternative: always try tool calling and parse failures. Rejected — silent drops or parse errors are
worse than an explicit `rejected`.

## Risks / Trade-offs

- [No crash isolation] A native crash inside llama.cpp terminates the whole host process, which an
  out-of-process backend such as Ollama avoids. Acceptable for the single-host MVP; argues for
  running in-process backends as separate workers in the cluster design.
- [Memory] Model weights live in the same process. Mitigation: lazy loading, `check` never loads by
  default.
- [Installation fragility] Native builds and wheel availability vary by platform and Python version.
  Mitigation: documentation, GPU-offload report in `check --load`.
- [Cancellation limits] Interruption happens at token boundaries only; long prompt evaluation may
  block cancellation for its duration.
- [Behavioural differences] The same model can behave differently here and under Ollama (chat
  templates, sampling defaults, tool-call formats). Mapping is isolated in one module and must be
  verified against current `llama-cpp-python` documentation during implementation.

## Migration Plan

1. Add `llama-cpp-python` as a required dependency of `aodev-inference`.
2. Create `aodev_inference/llamacpp/` package (`mapping.py`, `config.py`, `backend.py`).
3. Add `llamacpp` factory to `BackendRegistry` in `aodev_server/backends.py`.
4. Add `aclose()` to `InferenceBackend` in `aodev_core/protocols.py`; add `load_failed` and
   `context_length_exceeded` to `BackendErrorKind` in `aodev_core/errors.py`.
5. Add `backends check --load` to the CLI in `aodev_server/cli.py`.
6. Add `docs/` install note, `.gitignore` entries (`*.gguf`, `models/`), `AGENTS.md` updates.
7. Add unit tests with a fake model factory; add llama.cpp to protocol contract tests; add optional
   integration test marked `integration` and `llamacpp`.

Rollback: revert the change.

## Open Questions

- Whether `n_gpu_layers` should default to "all" (proposed: yes, for best Apple Silicon experience
  out of the box).
- Whether token usage should be computed with an extra tokenization pass (proposed: no, only report
  what the library provides).
- Load eagerly at startup or lazily on first use (proposed: lazily).
