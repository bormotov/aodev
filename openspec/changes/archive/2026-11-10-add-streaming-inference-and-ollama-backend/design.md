# Design

## Context

See `proposal.md` for motivation and `specs/` for the required behaviour. This design starts from the
walking skeleton delivered by `add-minimal-agent-loop`:

- `aodev_core` owns immutable domain objects (`Message`, `Completion`, `CompletionRequest`,
  `AgentConfig`, ...), structural protocols (`InferenceBackend`, `SessionStore`, `Memory`,
  `ToolRegistry`), the typed event stream and `AgentLoop.run`.
- `aodev_core` depends only on `loguru`; it must not acquire a web framework, HTTP client or I/O.
- `aodev_inference` holds adapters; today it contains only `StubInferenceBackend`, which implements
  `complete`.
- `aodev_server` is the composition root: `wiring.build_stub_graph` hard-codes the stub backend and
  `cli.py` exposes `aodev run` / `aodev chat` with `--backend-name`.
- The turn is already an async generator of events, but the backend call is a single `await` and no
  event is emitted while the model is producing text.
- `httpx` is in the workspace dev group but is not yet a runtime dependency of any member.
- `pyproject.toml` already enables `asyncio_mode = "auto"` and `testpaths = ["py", "tools"]`.

Constraints that shape the approach:

- The domain and the protocol must stay node- and host-agnostic (AGENTS.md §2).
- Backends must be testable without a model or network; the default run must stay offline.
- Streaming, cancellation and failure classification are the point of the change, so they need
  first-class representations, not ad-hoc callbacks.
- Configuration is a composition-root concern; `aodev_core` must not read files or environment
  variables.

## Goals / Non-Goals

**Goals:**

- One streaming contract that both the stub and a real HTTP backend satisfy, with a shared collector
  so callers that need an aggregated completion do not duplicate accumulation logic.
- Deterministic, offline tests for every protocol rule, including cancellation and failure kinds.
- A configuration and registry layer that selects a backend by opaque id and fails fast on invalid
  input, without introducing a node dimension.
- An Ollama adapter whose HTTP and format details are isolated from the loop and from the config
  layer.
- A CLI that streams replies and can inspect/check backends.

**Non-Goals:**

- Retries, fallback between backends, rate limiting, scheduling or placement.
- Streaming partial tool-call arguments, reasoning/thinking output, multimodal input, embeddings or
  structured-output constraints.
- The HTTP API contract, `api/`, `api/conformance/`, `rs/`, `web/` and `tools/`.
- Model lifecycle management beyond `keep_alive` and readiness checking.
- Per-agent model overrides; the model lives in the backend configuration.

## Decisions

### 1. Streaming is an `AsyncIterator[CompletionChunk]`, not a callback or queue

`InferenceBackend` exposes:

```python
async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]: ...
```

`CompletionChunk` is a union of three frozen dataclasses in `aodev_core.domain`:

- `TextDelta(text: str)`
- `ToolCallChunk(call: ToolCall)` — a complete call; partial arguments are out of scope
- `Done(finish_reason: str = "stop", usage: Usage | None = None)`

`Usage(prompt_tokens: int = 0, completion_tokens: int = 0)` is a frozen dataclass. `Completion`
gains `finish_reason: str = "stop"` and `usage: Usage | None = None`; `CompletionRequest` gains
`temperature: float | None = None` and `max_tokens: int | None = None`. All new fields have defaults,
so existing constructions in tests and the loop keep working.

**Why an async iterator:** it gives natural backpressure (the producer advances only when the
consumer asks), maps directly onto `httpx`'s async streaming and onto an async generator in the loop,
and supports cancellation through `aclose()`. A callback would need its own queue and error channel;
an `asyncio.Queue` would add a task per request and make "exactly one `Done`" harder to enforce.

`finish_reason` stays an opaque string rather than an enum. Ollama reports `stop`, `length` and other
backend-specific values; the HTTP contract may later constrain the vocabulary. The loop and CLI pass
it through unchanged.

`check()` is **not** part of `InferenceBackend`. A separate `@runtime_checkable BackendHealth` protocol
declares `async def check(self) -> BackendStatus`, and the CLI uses `isinstance(backend, BackendHealth)`.
This keeps the streaming protocol minimal and makes readiness genuinely optional. `BackendStatus` is a
frozen dataclass with `ok: bool` and `detail: str = ""`.

### 2. A shared accumulator and collector enforce the stream invariants

A new `aodev_core.inference` module contains:

- `CompletionAccumulator`: `add(chunk)` validates that no chunk follows `Done`, accumulates text and
  tool calls, and remembers the `Done` chunk; `completion()` raises
  `BackendError(BAD_RESPONSE, "stream ended without Done")` if no final chunk arrived.
- `collect_completion(chunks)`: consumes a chunk stream and returns the aggregated `Completion`.

The loop cannot call `collect_completion` directly because it must emit `ModelDelta` as text arrives.
It uses the same `CompletionAccumulator` inline: add each chunk, yield `ModelDelta` for a `TextDelta`,
break on `Done`, then call `completion()`.

Rules enforced in one place:

- Exactly one `Done`, and it is last. A chunk after `Done` is `bad_response`.
- A stream that ends without `Done` is `bad_response`.
- `Completion.content` is the concatenated text, or `None` when no text arrived. This preserves the
  existing loop behaviour (`completion.content or ""`) and the distinction between a tool-only reply
  and an empty text reply.
- `Completion.tool_calls` preserves the order in which `ToolCallChunk`s arrived.

**Alternative considered:** make each backend implement both `stream` and `complete`. Rejected: it
duplicates accumulation and gives two places for the invariants to drift. The collector is a plain
function over the protocol, so a backend cannot accidentally bypass it.

### 3. `BackendError` carries a machine-readable kind

`aodev_core.errors` gains:

```python
class BackendErrorKind(StrEnum):
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    MODEL_NOT_FOUND = "model_not_found"
    REJECTED = "rejected"
    SERVER_ERROR = "server_error"
    BAD_RESPONSE = "bad_response"


class BackendError(RuntimeError):
    kind: BackendErrorKind
    detail: str
    status_code: int | None
```

`str(error)` is the human-readable detail; the kind is never parsed from text. The loop catches
`BackendError` separately from other exceptions. `TurnFailed` gains
`error_kind: BackendErrorKind | None = None`; it is set only for a classified backend error. Other
exceptions still become `backend_error` with no kind, preserving the existing behaviour for bugs and
unexpected adapter failures.

### 4. The loop streams, emits deltas, and closes the backend stream on cancellation

`AgentLoop.run` changes in three places:

1. It wraps the backend stream in `contextlib.aclosing(...)` and iterates it. For each `TextDelta` it
   yields `ModelDelta(step, text)` before adding the chunk to the accumulator. `ModelResponded` is
   emitted only after the stream ends, carrying the aggregated completion and the total duration.
2. It appends the assistant message only after a complete `Done`. A cancelled or failed stream never
   appends partial assistant text; the user message appended at the start of the turn stays.
3. It lets `asyncio.CancelledError` and `GeneratorExit` propagate. Both are `BaseException`
   subclasses, so the existing `except Exception` does not swallow them; `aclosing` closes the inner
   stream as the exception unwinds.

The consumer contract is "close the iterator you started". `async for` does this on `break`; a task
cancellation does it via the exception path. Tests call `aclose()` explicitly to assert that the
backend stream is closed and that the session contains only the user message.

**Alternative considered:** buffer the whole completion and emit deltas at the end. Rejected: it
would not test streaming, cancellation or first-token latency, which is the purpose of the change.

`ModelDelta` is a frozen dataclass with `step: int` and `text: str`, added to the `AgentEvent` union
between `ModelRequested` and `ModelResponded`. `ModelResponded` remains unchanged apart from the new
completion fields, so consumers that ignore deltas keep working.

### 5. Configuration is a pure `BackendConfig` plus a composition-root loader

`aodev_core.domain` gains:

```python
@dataclass(frozen=True, slots=True)
class BackendConfig:
    id: str
    kind: str
    params: Mapping[str, Any] = field(default_factory=dict)
```

`AgentConfig` gains `backend_id: str = "stub"`. The loop only uses `backend_id` for logging; the
composition root injects the actual backend. Ids are opaque strings; no node, host or path
convention is implied.

The loader, registry and factories live in `aodev_server`, the composition root:

- `aodev_server/config.py`: `ConfigError`, `LoadedBackends`, `resolve_config_path`,
  `load_backends`.
- `aodev_server/backends.py`: `BackendRegistry`, the `stub` and `ollama` factories, and
  `default_registry()`.

`load_backends(config: Path | None)` resolves the path with the precedence **option → `AODEV_CONFIG`
→ `./aodev.toml`**. It reads the file with `tomllib` (stdlib, Python ≥ 3.12), validates the top-level
shape, and builds every backend eagerly through the registry. Eager construction validates kinds and
parameters at startup and makes `backends list` and `backends check` share exactly the same code path
as a turn.

Path resolution distinguishes the default from an explicit selection:

- default path missing → built-in configuration with one `stub` backend (offline default);
- `--config` or `AODEV_CONFIG` path missing → `ConfigError` naming the path, exit 2. Silently
  substituting the stub would hide a typo.

Configuration errors (`tomllib.TOMLDecodeError`, missing `backends`, non-list entries, missing or
empty `id`/`kind`, duplicate ids, unknown kinds, unknown or invalid kind-specific keys, missing secret
variables) all become `ConfigError`. The CLI catches it, writes a red message to stderr and exits 2.
This is separate from a turn failure, which exits 1.

**Alternative considered:** a config schema library (pydantic, msgspec). Rejected for this change:
the schema is small, `tomllib` is stdlib, and the project already avoids adding dependencies without
a concrete need.

### 6. Factories own kind-specific validation; the registry only maps kinds

`BackendRegistry` maps a kind string to a factory `Callable[[BackendConfig], InferenceBackend]`.
`default_registry()` registers exactly `stub` and `ollama`. An unknown kind raises `ConfigError`
naming the kind and the known kinds; there is no fallback.

- `stub` factory: allowed key `name` (non-empty string, defaults to the backend id). Builds
  `StubInferenceBackend(name)`.
- `ollama` factory: allowed keys `base_url`, `model`, `connect_timeout`, `read_timeout`,
  `keep_alive`, `options`, `api_key_env`. It resolves `api_key_env` (see below), parses the rest with
  `OllamaParams.from_mapping` in `aodev_inference.ollama.config`, and builds `OllamaBackend`.
  `OllamaParams` raises `ValueError` with a precise message; the factory wraps it in `ConfigError`
  naming the backend id.

Strict key validation is deliberate: a typo such as `modle` should fail at startup, not silently run
against a default model.

### 7. Secrets are resolved once, by name, and never stored in config or logs

`api_key_env` is a string naming an environment variable. The Ollama factory reads the variable at
startup, passes the value to the backend as a private field, and never puts it in `BackendConfig`,
`params`, log records, events or error messages. A missing variable raises `ConfigError` naming the
variable only. The value is used as an `Authorization: Bearer <secret>` header when set.

The stub does not accept `api_key_env`; it has no secret to resolve.

### 8. The Ollama adapter isolates transport, mapping and classification

`aodev_inference.ollama` is a package:

- `mapping.py` — pure functions: domain messages/tool specs → Ollama JSON, Ollama JSON → domain
  chunks. No I/O, no `httpx`, fully unit-testable.
- `config.py` — `OllamaParams` parsing and validation.
- `backend.py` — `OllamaBackend`, HTTP transport, error classification and logging.

**Request mapping.** `POST {base_url}/api/chat` with `stream: true`. Messages become
`{"role", "content", "tool_calls", "tool_name", "tool_call_id"}` as applicable. Tool results are
mapped to role `tool`; the mapper builds an index of `tool_call_id → tool name` from earlier assistant
messages and includes `tool_name`, because Ollama associates tool results by name/position rather than
by the domain call id. The domain id is also carried as `tool_call_id` for traceability; Ollama
ignores unknown fields. Tool specs become
`{"type": "function", "function": {"name", "description", "parameters"}}`.

**Options.** Configured `options` are defaults. `request.temperature` overrides
`options.temperature`; `request.max_tokens` overrides `options.num_predict`. `keep_alive` is sent only
when configured. This is the one place the new sampling fields are used; the CLI does not expose them
yet.

**Response mapping.** `response.aiter_lines()` is decoded as newline-delimited JSON. Each
`message.content` fragment becomes a `TextDelta`; each `message.tool_calls[]` entry becomes a
`ToolCallChunk`. A tool call without an `id` gets one from the injected `IdGenerator`
(`Uuid4IdGenerator` by default), so the resulting call is linkable to its tool result. A line with
`done: true` yields `Done(done_reason or "stop", usage)` where `usage` is built from
`prompt_eval_count`/`eval_count` when either is present, then returns. A stream that ends without
`done` is `bad_response`.

**Transport and timeouts.** A client is created per stream (`async with httpx.AsyncClient(...)`) and
the response is consumed inside `client.stream(...)`. This guarantees that closing or cancelling the
iterator releases the connection, at the cost of a new connection per step; no retries or keep-alive
pool are needed for the MVP. `httpx.Timeout(connect=connect_timeout, read=read_timeout, ...)` gives
the required "maximum idle time between chunks" semantics. `connect_timeout` defaults to 5 s;
`read_timeout` defaults to 300 s to cover cold model loading. A test-only `transport` parameter
accepts `httpx.MockTransport`; it is not part of the config surface.

**Classification.** The mapping is:

| Condition | Kind |
|---|---|
| `httpx.ConnectError`, DNS/network failure | `unavailable` |
| connect timeout | `timeout` (detail says "connect timeout") |
| read timeout | `timeout` (detail says "read timeout") |
| HTTP 404, or an Ollama error saying the model is not found | `model_not_found` |
| other HTTP 4xx | `rejected` |
| HTTP 5xx | `server_error` |
| malformed JSON, missing `done`, stream cut | `bad_response` |
| other transport/protocol failure | `unavailable` or `bad_response` by type |

Error bodies are truncated before being included in the detail; headers and the API key are never
included. No retry and no fallback: the first classified failure is raised.

**Readiness.** `check()` issues `GET /api/tags` (with the auth header when configured), confirms a
2xx response, and looks for the configured model. Exact matches and the implicit `:latest` tag are
accepted; a tag mismatch is not. It returns `BackendStatus` rather than raising, so the CLI can report
a failure with exit code 1. It never loads or generates with the model.

### 9. The stub streams deterministically

`StubInferenceBackend.stream` keeps the existing reply text and tool-directive behaviour, but yields
it as chunks:

- normal reply: `TextDelta` per line of the reply (the reply has several lines, so several deltas),
  then `Done("stop")`;
- tool directive: one `ToolCallChunk(ToolCall(id="stub-call-1", ...))`, then `Done("stop")`;
- after a tool result: the normal line-by-line reply.

Splitting by line is deterministic, produces several deltas without random sizes, and keeps the
existing reply text assertions valid. `check()` returns ready with a stub-specific detail.

### 10. The CLI streams and exposes backend inspection

`aodev run` and `aodev chat` replace `--backend-name` with `--backend ID` and add `--config PATH`.
`--config` has no Typer `envvar`; `load_backends` reads `AODEV_CONFIG` itself so it can distinguish an
explicit path from the default (decision 5).

`_run_turn` writes `ModelDelta.text` to stdout with `typer.echo(..., nl=False)` as it arrives. It
prints the aggregated `TurnFinished.message.content` only when no delta was written, so a backend that
follows the protocol never double-prints. It writes a newline at the end of a streamed reply if the
last delta did not end with one, keeping `chat` turns separated. On `TurnFailed` it writes the reason,
detail and, when present, `error_kind` to stderr in red and exits 1. `--show-events` continues to use
the generic dataclass formatter, so `ModelDelta` appears automatically.

A nested Typer app provides:

- `aodev backends list` — loads the same configuration and writes `id<TAB>kind` per backend to stderr;
  exit 0, or 2 on `ConfigError`.
- `aodev backends check ID` — selects the backend, calls `check()` when it implements `BackendHealth`,
  writes a success (cyan) or failure (red) detail to stderr, and exits 0 or 1; an unknown id or bad
  config exits 2.

Both commands configure logging with the defaults (file sink, no console) before loading, so config
logging never leaks to stderr. They do not start a turn.

### 11. Logging follows the existing policy with backend metadata

The loop keeps its `session_id`/`turn_id` context and adds `backend_id` (from `AgentConfig`) to its
records. It logs one `model requested` and one `model responded` record per step, the latter with
duration, finish reason, tool-call count and token counts when reported. It does not log one record
per text delta at `INFO`.

`OllamaBackend` logs at `INFO`: stream start (backend id, kind, model, message/tool counts), stream
done (duration, finish reason, token counts) and stream failure (kind, duration). Prompt text,
response text and tool arguments are `DEBUG`-only. The resolved API key is never logged at any level.
`load_backends` logs the configuration source (path or built-in default) and each resolved id/kind.

### 12. Testing strategy

- **Core unit tests** for chunks, `Usage`, `CompletionAccumulator`/`collect_completion`, every
  `BackendErrorKind`, `BackendStatus`, `ModelDelta` ordering, `TurnFailed.error_kind`, a stream
  without `Done`, a chunk after `Done`, and closing the event iterator.
- **Protocol contract tests** parametrised over the stub and Ollama against a fake transport: stream
  ends with exactly one `Done`; concatenated deltas equal the collected text; cancellation closes the
  stream; every failure is a `BackendError` with a kind.
- **Ollama unit tests** with `httpx.MockTransport` and an `httpx.AsyncByteStream` that yields NDJSON
  lines: text stream, tool call, generated id, options merge, 404/model-not-found, 4xx, 5xx,
  connection refused, read timeout, truncated stream, cancellation. A small local
  `asyncio.start_server` fake covers real idle-timeout enforcement and connection release if the
  mock cannot exercise the timeout path; otherwise the timeout classification is tested by raising
  `httpx.ReadTimeout` from the mock stream and the live integration test covers the real path.
- **Loop tests** use a streaming `ScriptedBackend` that converts scripted `Completion`s into chunks,
  so existing scenarios stay readable; new tests cover deltas, cancellation without partial
  persistence and error kinds.
- **Server tests** for config precedence, default fallback, explicit missing path, malformed TOML,
  duplicate ids, unknown kind, missing/invalid params, missing secret variable, strict unknown keys,
  wiring and the new CLI commands. `CliRunner` covers streaming stdout, event display, exit codes and
  stderr-only diagnostics.
- **Integration test** marked `integration`, skipped unless `AODEV_OLLAMA_URL` and
  `AODEV_OLLAMA_MODEL` are set. It runs a real streamed prompt and asserts text plus one `Done`.
  The marker is registered in the root `pyproject.toml`; `just py-test-integration` runs it
  explicitly, and the default `pytest` run reports it as skipped.

## Risks / Trade-offs

- **Ollama's native API drifts** (tool-call shape, `done_reason`, thinking output) → the mapping is
  isolated in `aodev_inference/ollama/mapping.py` and its tests pin the shapes we rely on. Verify
  against current Ollama documentation during implementation.
- **A per-stream `AsyncClient` adds connection setup per step** → acceptable for a local MVP; a
  shared client with an explicit `aclose()` lifecycle can be introduced later without changing the
  protocol.
- **A read timeout cannot distinguish "model loading" from "server stuck"** → the default is
  deliberately generous (300 s), the detail names the timeout that fired, and `check()` gives a fast
  readiness signal.
- **Streaming means partial text can reach stdout before a failure** → the loop never persists
  partial assistant text, and the CLI writes the failure to stderr and exits 1. Consumers that
  require atomic output can ignore deltas and use `TurnFinished`.
- **Async-generator cancellation depends on consumers closing the iterator** → the loop uses
  `aclosing`, tests assert closure, and `async for`/task cancellation are the supported paths. A
  consumer that abandons the iterator without closing it relies on GC, which is documented as
  unsupported.
- **Strict config validation may reject a future Ollama option** → the allowed key set is explicit
  and easy to extend; strictness prevents silent misconfiguration.
- **Secrets can still leak through explicit `--show-events` text or `DEBUG` logs** → the policy is
  that secrets are never in events or logs; tool arguments and prompt text are user data, shown only
  when explicitly requested. The API key itself is never part of a message or event.
- **`finish_reason` as a free string may diverge across backends** → it is opaque until the HTTP
  contract defines a vocabulary; tests assert only the values we produce.

## Migration Plan

This is an internal, breaking change with no external deployment. Do it in one change, in this order:

1. Core: chunk/usage types, `BackendError` kinds, accumulator/collector, protocol, events, loop.
2. Stub: stream the existing reply.
3. Config/registry: `BackendConfig`, `AgentConfig.backend_id`, TOML loader, registry, factories.
4. Ollama: mapping, params, backend, classification, readiness.
5. Server: wiring, CLI options, streaming output, `backends` commands.
6. Docs/config: example TOML, `.gitignore`, `AGENTS.md`, test marker.

Rollback is a revert of the change. The default path stays offline: with no `aodev.toml`, only the
stub backend is exposed, so `aodev run "hello"` continues to work. `--backend-name` is removed; the
only in-repo callers are the CLI and its tests, which are updated in the same change.

## Open Questions

- Reasoning/thinking output: ignored for now; revisit with the HTTP API contract.
- Per-agent model override: not supported; the model lives in the backend configuration.
- Whether `finish_reason` should become a closed enum: defer until the API contract defines the
  vocabulary.
