# Tasks

## 1. Core streaming types, errors and protocol

- [x] 1.1 Add `Usage`, `TextDelta`, `ToolCallChunk`, `Done`, `CompletionChunk`, `BackendStatus` and `BackendConfig` to `aodev_core.domain`; add `Completion.finish_reason`/`usage`, `CompletionRequest.temperature`/`max_tokens` and `AgentConfig.backend_id` with backward-compatible defaults. Verify with `uv run pytest py/packages/core/tests/test_domain.py`.
- [x] 1.2 Add `BackendErrorKind` and `BackendError(kind, detail, status_code=None)` to `aodev_core.errors`. Verify every kind and that `str(error)` stays the human-readable detail in a new `py/packages/core/tests/test_errors.py`.
- [x] 1.3 Add `aodev_core.inference` with `CompletionAccumulator` and `collect_completion`; enforce exactly one final `Done`, reject a chunk after `Done`, and raise `bad_response` when the stream ends without `Done`. Verify with new `py/packages/core/tests/test_inference.py` covering text, tool calls, usage, finish reason and both malformed cases.
- [x] 1.4 Replace `InferenceBackend.complete` with `stream` and add the separate optional `BackendHealth` protocol with `check() -> BackendStatus` in `aodev_core.protocols`. Verify `isinstance` checks for both protocols in `py/packages/core/tests/test_protocols.py`.
- [x] 1.5 Add `ModelDelta(step, text)` to the `AgentEvent` union and `TurnFailed.error_kind` defaulting to `None`. Verify union membership, ordering-independent fields and the default in `py/packages/core/tests/test_events.py`.

## 2. Loop streaming, deltas, failures and cancellation

- [x] 2.1 Update `AgentLoop.run` to consume `backend.stream` inside `contextlib.aclosing`, emit `ModelDelta` per `TextDelta` between `ModelRequested` and `ModelResponded`, aggregate with `CompletionAccumulator`, append the assistant message only after `Done`, set `TurnFailed.error_kind` for `BackendError`, and log finish reason/token counts without per-delta `INFO` records. Verify the existing loop suite still passes after the helper update in 2.2.
- [x] 2.2 Convert the loop test doubles in `py/packages/core/tests/helpers.py` to streaming (`ScriptedBackend` yields chunks derived from scripted `Completion`s; `BlockingBackend` blocks inside `stream`) and update existing loop tests. Verify with `uv run pytest py/packages/core/tests/test_loop.py`.
- [x] 2.3 Add loop tests for delta ordering, `error_kind` on `TurnFailed`, a stream without `Done` producing `bad_response`, and closing the event iterator mid-stream cancelling the backend while the session keeps only the user message. Verify with `uv run pytest py/packages/core/tests/test_loop.py`.
- [x] 2.4 Add a loop logging test asserting the step records carry the finish reason and token counts, that no per-delta `INFO` record exists, and that prompt/response text stays out of `INFO`. Verify with the logging test in `py/packages/core/tests/test_loop.py`.

## 3. Streaming stub backend

- [x] 3.1 Rewrite `StubInferenceBackend` to implement `stream` with deterministic line-by-line text deltas, one tool-call chunk for a `/tool` directive, a final `Done("stop")`, and `check()` returning ready. Verify with `uv run pytest py/packages/inference/tests/test_backend.py`.
- [x] 3.2 Rewrite the inference contract tests to the streaming protocol and parametrise them over the stub. Verify the stream ends with exactly one `Done`, concatenated deltas equal the collected text, and cancellation closes the stream with `uv run pytest py/packages/inference/tests/test_inference_contract.py`.

## 4. Backend configuration, registry and secrets

- [x] 4.1 Add `aodev_server.config` with `ConfigError`, `resolve_config_path` (option → `AODEV_CONFIG` → `./aodev.toml`), `load_backends`, and `LoadedBackends` with `select`/`list`. Verify precedence, default-path fallback to the built-in stub, explicit missing path error, malformed TOML, empty/missing `backends`, missing/empty `id`/`kind`, and duplicate ids in a new `py/packages/server/tests/test_config.py`.
- [x] 4.2 Add `aodev_server.backends` with `BackendRegistry`, `default_registry()` and the `stub`/`ollama` factories; validate kind-specific keys strictly, wrap `ValueError` as `ConfigError`, and resolve `api_key_env` by name without storing or logging the value. Verify known kinds, unknown kind, unknown keys, missing model, invalid timeouts and a missing secret variable in `py/packages/server/tests/test_config.py`.
- [x] 4.3 Add `docs/aodev.example.toml` with the stub and Ollama backends. Verify with `uv run pytest py/packages/server/tests/test_config.py` and `uv run python -c "from aodev_server.config import load_backends; print([b.id for b in load_backends('docs/aodev.example.toml').configs])"`.
- [x] 4.4 Add a configuration logging test asserting the source path (or built-in default) and each resolved id/kind are logged at `INFO`, while a secret value never appears in the log. Verify with the logging test in `py/packages/server/tests/test_config.py`.

## 5. Ollama adapter

- [x] 5.1 Add `httpx` as a runtime dependency of `aodev-inference` with `uv add --package aodev-inference httpx`; verify `uv sync` and `uv run python -c "import httpx"` succeed.
- [x] 5.2 Add `aodev_inference/ollama/mapping.py` with pure request/response mapping: roles, assistant tool calls, tool results with a `tool_call_id → tool_name` index, and tool specs. Verify round-trip, tool-result linking and tool-spec mapping in new `py/packages/inference/tests/test_ollama_mapping.py`.
- [x] 5.3 Add `aodev_inference/ollama/config.py` with `OllamaParams.from_mapping` validating `base_url`, `model`, `connect_timeout`, `read_timeout`, `keep_alive` and `options`, with a 300 s default read timeout. Verify defaults, accepted values and each rejection in `py/packages/inference/tests/test_ollama_config.py`.
- [x] 5.4 Add `aodev_inference/ollama/backend.py` streaming NDJSON over `httpx`, merging configured `options` with request `temperature`/`max_tokens`, generating missing tool-call ids through `IdGenerator`, classifying failures into the six kinds, and implementing `check()` against `/api/tags`. Verify text stream, tool call, generated id, options merge, auth header, 404/model-not-found, 4xx, 5xx, connection refused, read timeout, truncated stream, cancellation closing the response, readiness success/failure and no retry in new `py/packages/inference/tests/test_ollama_backend.py`.
- [x] 5.5 Add the Ollama implementation to the protocol contract parameterisation using a fake `httpx.MockTransport` server. Verify `uv run pytest py/packages/inference/tests/test_inference_contract.py`.
- [x] 5.6 Add `py/packages/inference/tests/integration/test_ollama_live.py` marked `integration` and skipped unless `AODEV_OLLAMA_URL` and `AODEV_OLLAMA_MODEL` are set; register the marker in the root `pyproject.toml` and add a `py-test-integration` recipe to `justfile`. Verify the default run reports it skipped and `uv run pytest -m integration` collects it.

## 6. Wiring, CLI and documentation

- [x] 6.1 Replace `build_stub_graph` with `build_graph(backends, backend_id, ...)` using `LoadedBackends`, set `AgentConfig.backend_id`, and keep the in-memory store/memory/stub tool composition. Verify `py/packages/server/tests/test_wiring.py` runs a stub turn and selects a non-default backend id.
- [x] 6.2 Replace `--backend-name` with `--backend` and add `--config` on `run` and `chat`; catch `ConfigError` and exit 2 with a red stderr message; stream `ModelDelta` text to stdout without double-printing `TurnFinished`; keep `--show-events` on stderr. Verify streaming, config error exit 2, unknown backend exit 2, event display and pipeable stdout in `py/packages/server/tests/test_cli.py`.
- [x] 6.3 Add the nested `aodev backends list` and `aodev backends check ID` commands with stderr-only output and exit codes 0/1/2 as specified. Verify listing, default stub listing, ready/unready checks, unknown id and empty stdout in `py/packages/server/tests/test_cli.py`.
- [x] 6.4 Update `AGENTS.md` with the backend configuration convention, `aodev.toml`/`docs/aodev.example.toml`, secrets via `api_key_env`, the `integration` marker and the new commands; update the `justfile` command list. Verify the documented commands run as written: `uv run aodev backends list`, `uv run aodev run "hello"` and `uv run pytest -m integration`.

## 7. Integration verification

- [x] 7.1 Run `uv run pytest -q`, `uv run ruff check .` and `uv run ruff format --check .`; all pass with the integration test skipped by default.
- [x] 7.2 Manually verify `uv run aodev run "hello"`, `uv run aodev chat`, `--show-events`, `--backend stub`, `aodev backends list`, `aodev backends check stub`, a missing `--config` path exiting 2 and an invalid `aodev.toml` exiting 2.
- [x] 7.3 Confirm no changes under `api/`, `api/conformance/`, `rs/`, `web/` or `tools/`, and that dependency directions still hold (`core` imports no web/DB/inference SDK; `server` → `core`, `inference`, `store`).

## Workflow follow-up

- Archive the change after review and sync the six capability deltas into the main specs.
- Verify `openspec validate --specs` and the archived change status after archiving.
