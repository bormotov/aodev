# Python development

- Everything is managed with **uv from the repository root**: `uv sync`, `uv run ...`, `uv add --package <member> ...`.
  Never use bare `pip` or hand-activated virtualenvs. The Python version is pinned in `.python-version`.
- The root `pyproject.toml` is a virtual workspace root (`package = false`). Members: `py/packages/*`,
  `devtools`, `api/conformance`. One lock, one `.venv`, shared dev dependency group
  (pytest, ruff, httpx) defined in the root.
- Runtime dependencies belong to the member that needs them (`uv add --package aodev-server <dep>`),
  never to the root. The root only carries the dev group.
- Inter-member dependencies are declared in the member's own `pyproject.toml` with
  `[tool.uv.sources] aodev-core = { workspace = true }`.
- Dependency direction (strict): `server` -> `core`, `inference`, `store`; `inference` and `store`
  -> `core`; `core` -> nothing in this repo. `core` must not import a web framework, a DB driver,
  or an inference SDK. `devtools` may depend on any member; no member depends on `devtools`.
- Deploying one component: `uv sync --package aodev-server --frozen`.
- Target: a single host, including Apple Silicon (arm64 macOS) and Linux.
- The agent loop lives in `core` and talks to the outside world only through small interfaces
  (protocols/ABCs) for inference, tools, memory and storage. This keeps the MVP testable without a
  model and makes a later Rust port mechanical.
- Async by default for anything that does I/O. Type hints everywhere.
- Linting and formatting: `ruff`, configured in the root `pyproject.toml`. A static type checker has
  not been selected yet; choose one via an ADR before adding it to the dev group.
- Use Typer for CLI entry points.
- Keep the MVP minimal. Do not build abstractions for cluster concerns in Python.

## Logging and failure reporting

- Logging: all Python components log through **loguru**. `aodev_core.logging.setup_logging(log_file,
  level, console, colorize)` is the only place that configures sinks; each entry point calls it once
  at startup, and calling it again replaces the previous configuration. Library modules only do
  `from loguru import logger` and never add, remove or configure sinks. The file sink appends to
  `aodev.log` in the platform user state/log directory at `INFO` by default; `AODEV_LOG_FILE` and
  `AODEV_LOG_LEVEL` override the defaults, and command-line options override the environment.
  Nothing is written to stdout, and a stderr sink exists only when verbose output is requested. The
  console sink colors `DEBUG`/`INFO` cyan, `WARNING` yellow and `ERROR`/`CRITICAL` red when stderr is
  a terminal; `NO_COLOR` disables that, and the file sink is always plain with no ANSI escapes.
  `INFO` and above carry ids, counts, steps, durations and outcomes only, with sanitized values
  allowed in configuration audit records. Disk Skill discovery additionally emits one `INFO` record
  per valid candidate with its full canonical absolute path, ID, normalized name, scope origin and
  source layout; it excludes descriptions, bodies and raw frontmatter. Message, prompt and tool-
  argument text is `DEBUG`-only.
- Server error reporting: once the HTTP server configures logging, every failed operation produces
  exactly one single-line `ERROR` record through those sinks. A record identifies `component`,
  `operation`, the safe failure `kind` or HTTP `status`, and applicable backend, request, session
  and turn IDs. External diagnostics (provider status, code, type, safe message or native SDK error
  class) stay on the same line, normalized to one physical line and bounded; resolved secrets,
  message content, prompts, tool arguments and raw payloads are redacted or omitted. Reporting
  boundaries mark a failure so wrapping layers and the framework bridge do not duplicate it, while
  independent retries and cleanup failures each keep their own record. Ordinary control signals
  such as iterator exhaustion and requested cancellation produce no error record. The standalone
  CLI keeps its existing levels and warning behaviour outside the server runtime.

## Component references

Read [storage instructions](packages/store/AGENTS.md) for persistence changes.
See [the reference index](../docs/architecture.md) for CLI, configuration, memory,
workspace tools and server behaviour. Run `just py-lint` and `just py-test`.
