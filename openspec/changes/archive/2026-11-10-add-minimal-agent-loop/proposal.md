# Proposal

## Why

The repository is a scaffold: the Python packages exist and are wired together, but there is no
executable behaviour, no domain vocabulary and no agreed layering. Before real inference backends,
persistence or the HTTP API are built, the project needs a walking skeleton: the smallest end-to-end
agent loop that fixes what a session, agent, memory, inference backend and tool are, how the packages
depend on each other, and how the components log and expose a CLI. Every external dependency is
replaced by a stub that reports what it received, so behaviour is deterministic and can be verified
without a model.

## What Changes

- **Domain and loop (`aodev-core`)**: immutable, dependency-free dataclasses for messages, tool calls,
  tool specs and results, completions, completion requests, agent config, sessions and memory records;
  async protocols for the inference backend, session store, memory, tool and tool registry. IDs are
  opaque strings; no node or host concept appears anywhere.
- **Event-first turns**: `AgentLoop.run(agent, session_id, user_input)` returns an async iterator of
  typed events and exactly one terminal event (`TurnFinished` or `TurnFailed`). The loop loads the
  session, appends the user message, recalls memory once, builds the prompt, then alternates backend
  calls and tool executions until a text reply arrives or `max_steps` is exceeded. Streaming is part
  of the future API contract, so the CLI (and later the HTTP layer) is a plain consumer of the event
  stream rather than the owner of the loop.
- **Failures are events, not exceptions**: backend errors, tool errors, unknown sessions and exceeded
  step limits end the turn with `TurnFailed`; cancellation still propagates. Messages are appended as
  they happen, so a failed turn keeps its partial history.
- **Deterministic core**: time and identifiers come only from injected `Clock` and `IdGenerator`
  objects (UTC now and `uuid4().hex` by default).
- **Stub components**: a stub inference backend, in-memory session store, stub memory and stub tool
  registry that accept the protocol arguments and reply with text describing what they received,
  including a `/tool <name> <rest>` convention that drives a tool step deterministically.
- **CLI (`aodev-server`)**: a Typer-based `aodev` console script with `aodev run PROMPT` (one session,
  one turn) and `aodev chat` (one turn per stdin line, shared history). Replies go to stdout; failures
  go to stderr with exit code 1; usage errors use exit code 2. Options cover system prompt, step limit,
  backend name, log file/level, verbose and event display.
- **Colorized CLI output**: replies and any echoed user input keep the terminal's default color;
  service lines (events, progress) are cyan, warnings yellow and errors red. Color is applied only to
  an interactive terminal and is disabled by `NO_COLOR`, so piped stdout/stderr stays plain; log files
  never contain ANSI escapes.
- **Logging**: all Python components log through loguru. A single setup function in core configures an
  append-mode file sink (default `logs/aodev.log`), with CLI options overriding environment variables;
  library modules never configure sinks. Info-level records carry ids, counts, steps and durations,
  never message, prompt or tool-argument text (that is debug-only).
- **Repo conventions**: ignore `logs/`; document the logging and Typer conventions in `AGENTS.md`.

No HTTP API, persistence, real inference, real memory or real tools are introduced. This change does
not touch the API contract.

## Capabilities

### New Capabilities

- `agent-loop`: domain vocabulary and protocol contracts, the turn algorithm, the typed event stream,
  terminal-failure semantics, and injected clock/id determinism.
- `stub-components`: deterministic stub implementations of the inference backend, session store,
  memory and tools that echo their inputs for verification without external services.
- `cli`: the `aodev` command-line surface — commands, options, output streams, color conventions,
  exit codes and event display.
- `logging`: loguru-based logging conventions — setup ownership, append-mode file output,
  option/environment precedence, console color versus plain file output, and the content policy for
  log levels.

### Modified Capabilities

None. The project has no existing specs.

## Impact

- **Code**: `py/packages/core`, `py/packages/inference`, `py/packages/store`, `py/packages/server`.
- **Docs/config**: `AGENTS.md` (logging and Typer conventions), `.gitignore` (`logs/`).
- **Dependencies**: `loguru` for `aodev-core`, `typer` for `aodev-server`. Both are justified by the
  logging and CLI conventions above.
- **Tests**: pytest suites for the loop (turn algorithm, event order, tool steps, step limit, errors,
  multi-turn history), the stubs (verbatim prompt echo and own-argument reporting), protocol contract
  tests parametrised over implementations, logging (append across runs, no import-time sinks, no prompt
  text at info level) and the CLI via Typer's test runner, including the color convention (cyan service
  lines, yellow warnings, red errors, unstyled stdout, plain log files).
- **Unaffected**: `api/`, `api/conformance/`, `rs/`, `web/`, `tools/`. The domain shapes are chosen to
  map onto the future API resources while staying node-agnostic.
