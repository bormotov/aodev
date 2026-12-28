default:
    @just --list

sync:
    uv sync
    uv run aodev-devtools docs build

# Install the optional Apple Foundation Models SDK (macOS, Apple Silicon).
# Plain `uv sync` drops this extra again; re-run it after syncing.
sync-apple-fm:
    uv sync --all-packages --extra apple-fm
    uv run aodev-devtools docs build

# Compile the built-in documentation memory artifact from repository Markdown.
docs-memory:
    uv run aodev-devtools docs build

# Fail when the generated documentation artifact is stale or missing.
docs-memory-check:
    uv run aodev-devtools docs check

# Build distributable Python packages after compiling the documentation artifact.
py-build: docs-memory
    uv build

# Build and validate the single end-user release wheel.
release-wheel:
    uv run aodev-devtools release-wheel

up *args: web-build
    uv run aodev-devtools up --ui-build-done {{args}}

dev *args:
    uv run aodev-devtools dev {{args}}

py-test:
    uv run pytest

py-test-integration:
    uv run pytest -m integration

py-lint:
    uv run ruff check .
    uv run ruff format --check .

# Ensure the product version is valid SemVer and all shipped manifests match.
version-check:
    uv run aodev-devtools version check

# Start the Python HTTP API server (aodev serve).
serve:
    uv run aodev serve --log-file logs/aodev.log --log-level INFO --verbose

# Black-box contract tests against a running server:
#   CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 just conformance
conformance:
    uv run --package aodev-conformance pytest api/conformance

# Run the conformance suite against a locally-started Python server:
#   just conformance-py
conformance-py:
    CONFORMANCE_TOKEN=test-token AODEV_CONFORMANCE_OPENSPEC=1 uv run python scripts/conformance_py.py

# Lint the API contract (openapi.yaml, schemas, examples).
api-lint:
    uv run --package aodev-devtools aodev-devtools api lint

web-install:
    cd web && pnpm install --frozen-lockfile

web-gen:
    cd web && pnpm gen

web-gen-check:
    cd web && pnpm gen:check

web-dev:
    cd web && pnpm dev

web-build:
    cd web && pnpm build

web-test:
    cd web && pnpm test

web-lint:
    cd web && pnpm lint

web-e2e:
    cd web && pnpm e2e

web-shots:
    cd web && node scripts/web-shots.mjs

rs-test:
    cargo test --workspace

rs-lint:
    cargo fmt --all --check
    cargo clippy --workspace --all-targets -- -D warnings

