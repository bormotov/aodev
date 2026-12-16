# Development commands and testing

Run from the repository root. Use `just --list` to check available recipes.

## Setup and checks

```sh
just sync          # uv sync and documentation build
just sync-apple-fm # uv sync --all-packages --extra apple-fm (Apple Foundation Models SDK)
just up            # build and serve the UI and API
just dev           # run the API and Vite development server
just api-lint      # validate the contract and generated system description
uv run --package aodev-devtools aodev-devtools api gen-system-info  # regenerate the installed description
just docs-memory   # compile the built-in documentation memory artifact
just docs-memory-check  # fail when the generated documentation artifact is stale
just py-build      # compile documentation, then uv build
just py-test       # uv run pytest
just py-test-integration  # uv run pytest -m integration
just py-lint       # uv run ruff check . && uv run ruff format --check .
just rs-test       # cargo test --workspace
just rs-lint       # cargo fmt --all --check && cargo clippy --workspace --all-targets -- -D warnings
```

`just up` and `just dev` accept `--no-open`, `--port`, repeatable `--config`, `--db` and server arguments after `--`; `up` also accepts `--rebuild`. Set `AODEV_VITE_PORT` to change the Vite port.

## Conformance profiles

Run `just conformance-py` for an isolated authenticated server with OpenSpec fixtures.
For an existing test server use `CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 just conformance`.
The following examples start their own local fixtures. Use disposable test credentials.

```sh
CONFORMANCE_TOKEN=test-token AODEV_CONFORMANCE_MEMORY=1 uv run python scripts/conformance_py.py  # authenticated isolated Memory conformance
CONFORMANCE_TOKEN=test-token AODEV_CONFORMANCE_RESTART_CHECK=1 uv run python scripts/conformance_py.py  # Memory conformance plus HTTP persistence check across restart
AODEV_CONFORMANCE_REFLECTION=1 uv run python scripts/conformance_py.py  # authenticated conformance with a deterministic Reflection fixture
AODEV_CONFORMANCE_OPENROUTER=1 uv run python scripts/conformance_py.py  # OpenRouter conformance across a restart with a local fixture
AODEV_CONFORMANCE_CONFIG_SEED=1 uv run python scripts/conformance_py.py  # tolerate-and-seed conformance on a disposable regular server with a missing kind and opaque entries
```

For change plans, start the fixture in one terminal and run the HTTP tests in another.
Stop the fixture after the tests.

```sh
AODEV_E2E_CHANGE_PLANS=1 CONFORMANCE_TOKEN=test-token uv run python scripts/conformance_py.py --serve-authenticated 8000  # authenticated server with the authorized deterministic plan proposer used by the WebUI end-to-end suite
CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 CONFORMANCE_TOKEN=test-token CONFORMANCE_CHANGE_PLAN_AGENT_ID=plan-proposer uv run --package aodev-conformance pytest api/conformance/tests/test_change_plans.py  # change-plan conformance against that server
```

## CLI examples

```sh
uv run aodev run "hello"           # one turn against the default stub backend
uv run aodev chat                  # one turn per stdin line
uv run aodev backends list         # list configured backends (id<TAB>kind) to stderr
uv run aodev backends check stub   # check a backend's readiness
uv run aodev backends check llamacpp --load  # load model and report GPU offload
uv run aodev run "hello" --backend stub --config ./aodev.toml  # explicit backend and config
```

## Local model integration tests

Live llama.cpp tests use a 16384-token context by default. Set
`AODEV_TEST_LLAMACPP_N_CTX` to a positive integer to override it, or to
`0` to use the model metadata context. Negative and malformed values are rejected.

```sh
AODEV_TEST_LLAMACPP_N_CTX=8192 uv run pytest py/packages/inference/tests/integration/test_llamacpp_live.py
```

`just py-test` can include live tests. For a run without integration tests use
`uv run pytest -m 'not integration'`. Select individual live tests by path because
the streaming tests use only the general integration marker.

```sh
# llama.cpp defaults to HF model google/gemma-4-12B-it-qat-q4_0-gguf. Override with AODEV_LLAMACPP_MODEL.
uv run pytest -m integration py/packages/inference/tests/integration/test_llamacpp_live.py
# Gemma 4 workspace tool round trip through the server composition.
uv run pytest -m 'integration and llamacpp' py/packages/server/tests/integration/test_llamacpp_workspace_smoke.py
# Ollama defaults to http://localhost:11434 and model gemma4:12b. Override with AODEV_OLLAMA_URL / AODEV_OLLAMA_MODEL.
uv run pytest -m integration py/packages/inference/tests/integration/test_ollama_live.py
```
