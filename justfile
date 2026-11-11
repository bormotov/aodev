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

# Black-box contract tests against a running server:
#   CONFORMANCE_BASE_URL=http://127.0.0.1:8000 just conformance
conformance:
    uv run --package aodev-conformance pytest api/conformance

# Lint the API contract (openapi.yaml, schemas, examples).
api-lint:
    uv run --package aodev-tools aodev-tools api lint

rs-test:
    cargo test --workspace

rs-lint:
    cargo fmt --all --check
    cargo clippy --workspace --all-targets -- -D warnings

