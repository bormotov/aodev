default:
    @just --list

sync:
    uv sync

py-test:
    uv run pytest

py-test-integration:
    uv run pytest -m integration

py-lint:
    uv run ruff check .
    uv run ruff format --check .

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
    uv run python scripts/conformance_py.py

# Lint the API contract (openapi.yaml, schemas, examples).
api-lint:
    uv run --package aodev-tools aodev-tools api lint

rs-test:
    cargo test --workspace

rs-lint:
    cargo fmt --all --check
    cargo clippy --workspace --all-targets -- -D warnings

