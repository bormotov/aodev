# Verification — 2026-11-13

- Launcher task 3.3 is partially complete: `just up` (including `--rebuild`)
  and `just dev` were started with `--no-open` and a conformance server on
  macOS, and devtools tests and lint passed. These launcher checks used Node
  26.13.0 rather than the project's pinned 24.22.1.
- Linux was unavailable. Later, on Linux, run `just up --no-open -- --conformance`
  and `just dev --no-open -- --conformance`, verify readiness and shutdown, and
  run `uv run pytest devtools/tests`, `uv run ruff check devtools` and
  `uv run ruff format --check devtools`. Then update task 3.3's status.
- Browser end-to-end tests: 5 passed against a token-protected deterministic
  server using Google Chrome on macOS.
- Python: 493 tests passed with `NO_COLOR` unset, including both live inference
  integration tests. With the environment's `NO_COLOR=1`, the two tests that
  expect forced ANSI colors fail; the other 490 pass.
- Python lint: `ruff check .` and `ruff format --check .` passed after model
  generation was updated to use the project Ruff configuration. The generator
  preserves long schema descriptions and `just api-lint` confirms that all
  committed models match fresh generation.
- API lint: `just api-lint` passed.
- WebUI: 38 unit tests passed; lint, build and generated-type checks passed.
  The available Node version was 26.13.0, while `web/.node-version` pins
  24.22.1. pnpm 11.25.0 warned about the version mismatch.
- Conformance: authenticated deployment 27 passed; unauthenticated deployment
  26 passed and the authentication-specific test was skipped as expected.
