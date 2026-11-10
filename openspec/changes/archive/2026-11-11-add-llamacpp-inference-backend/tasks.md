# Tasks

## 1. Protocol and error kinds (core)

- [x] 1.1 Add `aclose()` to `InferenceBackend` protocol in `aodev_core.protocols` (async, idempotent, default no-op). Verify `isinstance` checks in `py/packages/core/tests/test_protocols.py`.
- [x] 1.2 Add `load_failed` and `context_length_exceeded` to `BackendErrorKind` in `aodev_core.errors`. Verify every kind and that `str(error)` stays the detail in `py/packages/core/tests/test_errors.py`.

## 2. Required dependency and package metadata

- [x] 2.1 Add `llama-cpp-python` as a required dependency of `aodev-inference`. Verify `uv sync` installs it and `uv run python -c "import llama_cpp"` succeeds.

## 3. Llama.cpp adapter (aodev-inference)

- [x] 3.1 Add `aodev_inference/llamacpp/mapping.py` with pure message/tool-call/tool-spec/tool-result mapping to domain chunks (`TextDelta`, `ToolCallChunk`, `Done`). Verify round-trip and tool-result linking in `py/packages/inference/tests/test_llamacpp_mapping.py`.
- [x] 3.2 Add `aodev_inference/llamacpp/config.py` with `LlamaCppParams.from_mapping` validating `model_path` (required), `n_ctx`, `n_gpu_layers`, `n_batch`, `n_threads`, `seed`, `chat_format`, `supports_tools`, `verbose`. Verify defaults, accepted values and each rejection in `py/packages/inference/tests/test_llamacpp_config.py`.
- [x] 3.3 Add `aodev_inference/llamacpp/backend.py` with `LlamaCppBackend`: lazy model loading via a factory seam, `asyncio.Lock` serialisation, worker thread + queue for token handoff, cancellation at token boundaries, error classification into the six relevant kinds, `check()` verifying model file exists/readable, `aclose()` releasing the model. Never imports `llama_cpp` at module level. Verify text stream, tool call, generated id, cancellation, serialisation, missing file, load failure, context overflow, `supports_tools=false` rejection, `aclose()` in `py/packages/inference/tests/test_llamacpp_backend.py` using a fake model factory.

## 4. Registry and configuration (aodev-server)

- [x] 4.1 Add `llamacpp` factory to `BackendRegistry` in `aodev_server/backends.py`, validating kind-specific keys strictly, wrapping `ValueError` as `ConfigError`, and resolving `model_path` (expand `~`, resolve relative to config dir). Verify known kind, unknown keys, missing `model_path`, invalid parameters in `py/packages/server/tests/test_config.py`.
- [x] 4.2 Add `docs/` entry to `docs/aodev.example.toml` for the `llamacpp` backend. Add `*.gguf` and `models/` to `.gitignore`. Verify `load_backends('docs/aodev.example.toml')` loads the example file.

## 5. CLI (`aodev_server/cli.py`)

- [x] 5.1 Add `--load` flag to `aodev backends check ID`. Verify loading reports load time and GPU offload support; without `--load` the model is never loaded; unknown id exits 2; missing model file exits 1. Verify in `py/packages/server/tests/test_cli.py`.

## 6. Contract and integration tests

- [x] 6.1 Add llama.cpp (fake model factory) to the protocol contract parameterisation in `py/packages/inference/tests/test_inference_contract.py`. Verify `uv run pytest py/packages/inference/tests/test_inference_contract.py` passes with all three implementations.
- [x] 6.2 Add optional integration test `py/packages/inference/tests/integration/test_llamacpp_live.py` marked `integration` and `llamacpp`, skipped unless `AODEV_LLAMACPP_MODEL` is set. Verify default run reports it skipped and `uv run pytest -m integration -m llamacpp` collects it. Register both markers in root `pyproject.toml`.

## 7. HF cache tooling and model name resolution

- [x] 7.1 Add `hf_cache.py` module listing Hugging Face cache models (mirroring `hf cache list` output). Verify output format matches native `hf cache list` in `py/packages/server/tests/test_hf_cache.py`.
- [x] 7.2 Add `hf cache list` CLI command to `aodev_server/cli.py`. Verify output to stderr and exit code 0 in `py/packages/server/tests/test_cli.py`.
- [x] 7.3 Add `model` parameter to `LlamaCppParams.from_mapping` accepting HF Hub model ID, resolved via HF cache. Verify model name resolution and download-on-miss in `py/packages/inference/tests/test_llamacpp_config.py` and `py/packages/inference/tests/test_llamacpp_backend.py`.

## 8. Documentation

- [x] 8.1 Add `docs/llamacpp-install.md` note on installing `llama-cpp-python` on Apple Silicon (Metal wheel or `CMAKE_ARGS="-DGGML_METAL=on"`, arm64-native Python, verify GPU offload).
- [x] 8.2 Add `docs/hf-cache.md` note on Hugging Face cache usage with `aodev hf cache list` and `model` parameter.
- [x] 8.3 Update `AGENTS.md`: document `llama-cpp-python` as a required dependency; document `llamacpp` marker. Update `justfile` command list. Verify `uv run pytest -m integration` and documented commands run as written.

## 9. Integration verification

- [x] 9.1 Run `uv run pytest -q`, `uv run ruff check .` and `uv run ruff format --check .`; all pass with integration tests skipped by default.
- [x] 9.2 Confirm no changes under `api/`, `api/conformance/`, `rs/`, `web/` or `tools/`, and dependency directions still hold.

## Workflow follow-up

- Archive the change after review and sync the delta specs into the main specs.
- Verify `openspec validate --specs` and the archived change status after archiving.
