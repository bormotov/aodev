# Design

## Context

See `proposal.md` for motivation. The starting point is an empty scaffold: four Python packages
(`aodev-core`, `aodev-inference`, `aodev-store`, `aodev-server`) with correct dependency edges and a
single `hello()` function each, no tests, and no API contract. The root `pyproject.toml` already
configures pytest with `asyncio_mode = "auto"` and ruff, and `uv` owns the single environment.

Constraints that shape this design:

- `aodev-core` must stay dependency-free apart from the logging library, with no web framework, DB
  driver or inference SDK (AGENTS.md §5).
- The domain must not acquire node or host concepts (AGENTS.md §2).
- Streaming will become part of the HTTP contract later, so the turn must already be an event stream.
- Everything must be verifiable without a model, a network or a database.

## Goals / Non-Goals

**Goals:**

- A deterministic, testable turn pipeline that fixes the domain vocabulary and package layering.
- A CLI that exercises the full stack and is pipeable.
- One logging convention that all future components inherit.

**Non-Goals:**

- Real inference, persistence, retrieval, tools, authentication or HTTP.
- Mapping domain objects to API schemas; that happens in a later, contract-first change.
- Log rotation, retention or structured (JSON) output.
- Concurrency: turns are sequential; parallel tool execution and multiple concurrent turns are out
  of scope.

## Decisions

### Immutable dataclasses in core, no pydantic

Core uses `@dataclass(frozen=True, slots=True)` for domain objects. Core stays free of validation
libraries, and serialisation/validation will live at the HTTP boundary where untrusted input enters.
Alternative considered: pydantic models in core. Rejected because it adds a dependency to the layer
that is supposed to be portable and mechanically re-implementable in Rust.

Domain shapes:

```text
Role          = "system" | "user" | "assistant" | "tool"
Message       = {id, role, content, tool_calls: tuple[ToolCall, ...], tool_call_id: str | None}
ToolCall      = {id, name, arguments: Mapping[str, Any]}
ToolSpec      = {name, description, parameters: Mapping[str, Any]}
ToolResult    = {tool_call_id, content}
Completion    = {content: str | None, tool_calls: tuple[ToolCall, ...]}
CompletionRequest = {messages: tuple[Message, ...], tools: tuple[ToolSpec, ...]}
AgentConfig   = {id, name, system_prompt: str, max_steps: int = 8}
Session       = {id, messages: tuple[Message, ...]}
MemoryRecord  = {id, text}
```

`frozen=True` is shallow: `Mapping` arguments are treated as read-only by convention. Deep-freezing
JSON-like arguments is not worth the friction in the MVP; document it in docstrings.

No timestamps are stored on domain objects in this change. `Clock` is injected for measuring backend
call durations and for any future persistence, without forcing a clock into the store.

### Event-first async generator

`AgentLoop.run(agent, session_id, user_input)` is an async generator of frozen event dataclasses:

```text
TurnStarted    {turn_id, session_id, agent_id}
MemoryRecalled {records: tuple[MemoryRecord, ...]}
ModelRequested {step: int, message_count: int}
ModelResponded {step: int, completion: Completion, duration_ms: int}
ToolCalled     {call: ToolCall}
ToolReturned   {result: ToolResult}
TurnFinished   {message: Message}
TurnFailed     {reason: TurnFailureReason, detail: str}
```

`TurnFailureReason` is a string enum with `backend_error`, `tool_error`, `session_not_found` and
`max_steps_exceeded`. `AgentEvent` is the union of the eight event types. Consumers (CLI now, HTTP
later) never own the loop; they only consume events. Alternative considered: `run()` returns a final
result plus a callback for progress. Rejected because a callback cannot be back-pressured, is awkward
to test, and does not map to server-sent events.

`TurnStarted` is emitted before the session lookup so even an unknown-session failure has a turn
identity. Exactly one terminal event is emitted on every path; the loop `return`s immediately after it.

### Failure semantics and cancellation

The loop catches `Exception` around backend calls, tool resolution/invocation and session lookup. It
never catches `BaseException`, so `asyncio.CancelledError` (a `BaseException` in Python 3.12)
propagates. `SessionNotFound` maps to `session_not_found`; any other store error is not converted and
is considered an infrastructure bug for now (the stub store cannot produce one). Failure detail is a
short `Type: message` string; it is logged at `DEBUG` and printed to stderr by the CLI, never at
`INFO` (content policy).

Messages are appended to the store as they are produced. A failure after the user message keeps that
message in history; a failure after an assistant message keeps both. The store is the single source
of truth for history.

### Turn algorithm

```text
emit TurnStarted
session = store.get(session_id)                 # SessionNotFound -> TurnFailed(session_not_found)
store.append(session_id, [user_message])
records = memory.recall(user_input, limit=3)     # exactly once per turn
emit MemoryRecalled(records)
steps = 0
loop:
    if steps == agent.max_steps: emit TurnFailed(max_steps_exceeded); return
    steps += 1
    prompt = [system prompt] + [memory system message] + session.messages
    emit ModelRequested(steps, len(prompt))
    completion = backend.complete(CompletionRequest(prompt, tools.specs()))  # errors -> backend_error
    emit ModelResponded(steps, completion, duration)
    store.append(session_id, [assistant_message(completion)])
    if not completion.tool_calls: emit TurnFinished(assistant_message); return
    for call in completion.tool_calls:          # sequential, in order
        emit ToolCalled(call)
        tool = tools.get(call.name)             # ToolNotFound -> tool_error
        result = tool.invoke(call)              # errors -> tool_error
        emit ToolReturned(result)
        store.append(session_id, [tool_message(result)])
```

The prompt is rebuilt from the store on every backend call, so tool messages and assistant messages
appear in the next prompt without a second in-memory history. The system prompt is omitted when empty;
the memory system message is omitted when no records were recalled.

`max_steps` counts backend calls. A turn with `max_steps=1` that returns a tool call fails on the
next loop iteration with `max_steps_exceeded`, which is the intended definition of the limit.

### Protocols, not ABCs

The loop depends on `typing.Protocol` definitions: `InferenceBackend.complete`, `SessionStore`
(`create`, `get`, `append`), `Memory` (`recall`, `remember`), `Tool` (`spec`, `invoke`) and
`ToolRegistry` (`get`, `specs`). Protocols keep stubs and future adapters free of an inheritance
relationship with core, and make the loop testable with tiny local fakes. Alternative considered:
ABCs. Rejected as unnecessary coupling for a single implementation each.

`Tool.invoke(call)` receives the whole `ToolCall`, so a tool can copy `call.id` into its
`ToolResult`; the loop does not stamp ids. `ToolRegistry.get` raises `ToolNotFound`.

`Clock.now() -> datetime` and `IdGenerator.new_id() -> str` are small protocols with
`SystemClock` (timezone-aware UTC) and `Uuid4IdGenerator` (`uuid4().hex`) defaults. Tests inject fixed
implementations, which makes ids, durations and event order deterministic.

### Stub placement

- `aodev-inference.StubInferenceBackend` — the only inference implementation.
- `aodev-store.InMemorySessionStore`, `StubMemory` — the only store/memory implementations.
- `aodev-core.StubTool`, `ToolRegistry` — tools are core abstractions with no other owner, and a
  registry is pure in-memory logic. Keeping them in core avoids making `aodev-server` the home of
  reusable test doubles.

The stub backend's reply is exactly the format in the proposal. Its `/tool` branch triggers only when
the last message is a user message matching `/tool <name> <rest>`; `rest` may be empty. Tool-call ids
are deterministic (`stub-call-1`) so repeated requests produce identical replies. The stub memory
returns one record whose text contains the received query and limit. The stub tool's result text
contains its name and the received arguments.

### CLI composition

`aodev-server` is the composition root. `wiring.py` builds the stub graph (backend, in-memory store,
memory, default tool registry) and a session id; `cli.py` holds the Typer app and presentation only.
The console script is `aodev = "aodev_server.cli:app"`.

Both commands share an options bundle: `--system-prompt` (default empty), `--max-steps` (default 8,
minimum 1), `--backend-name` (default `stub`), `--log-file` (default `logs/aodev.log`),
`--log-level` (default `INFO`), `--verbose`, `--show-events`. Environment fallbacks use Typer's
`envvar=` for `AODEV_LOG_FILE` and `AODEV_LOG_LEVEL`, which gives option-over-environment precedence
for free. An invalid level is rejected in a Typer callback with `typer.BadParameter`, producing exit
code 2; a `ValueError` from loguru would produce exit code 1 and is therefore not relied on.

`aodev run` creates a session, consumes the event stream, prints the `TurnFinished` message to stdout,
and exits 0. On `TurnFailed` it prints `reason: detail` to stderr and raises `typer.Exit(1)`.
`aodev chat` generates one session id, reads stdin line by line, stops at EOF or a blank line, and
prints each reply. `--show-events` writes one concise line per event to stderr.

### CLI color and presentation

Color is presentation-only and uses Typer's `secho`/`style` helpers, so no new dependency is added.
`cli.py` keeps one helper per channel: replies use `typer.echo` (terminal default, stdout), service
lines such as `--show-events` use cyan, warnings use yellow and failure details use red, all on
stderr. No command currently emits its own warning; `WARNING` console records cover the yellow
channel.

Color is applied only when the target stream is a TTY. Typer strips ANSI for pipes and redirects,
and the CLI disables styling when `NO_COLOR` is set. This keeps stdout and stderr pipeable and keeps
the existing "stdout carries only replies" guarantee. No `--color`/`--no-color` option is added in
this change.

The loguru console sink uses a level-aware format: `DEBUG`/`INFO` cyan, `WARNING` yellow,
`ERROR`/`CRITICAL` red. The file sink keeps the plain `LOG_FORMAT` and never receives ANSI markup.
`setup_logging` remains the only sink owner and exposes a `colorize` override for tests; production
uses automatic TTY detection and honours `NO_COLOR`.

### Logging

`aodev_core.logging.setup_logging(log_file, level, console, colorize)` is the only sink owner:

1. `logger.remove()` — removes loguru's import-time default stderr handler and any previous setup.
2. Create the parent directory of the log file.
3. `logger.add(path, level=level, mode="a", encoding="utf-8", colorize=False, backtrace=False,
   diagnose=False)`.
4. Add a stderr sink only when `console=True`, using the level-aware console format and automatic
   color detection (`colorize=None`), so redirected stderr stays plain.

Because loguru installs a default stderr handler when it is imported, the "no output on import"
guarantee comes from library modules never logging at import and from `setup_logging` removing the
default handler before a command runs. Entry points call `setup_logging` exactly once; a second call
replaces the configuration.

The loop logs with `logger.contextualize(session_id=..., turn_id=...)`: turn start/end/failure, each
backend request/response with step and duration, and each tool call/result. `INFO` carries ids, counts,
steps, durations and outcomes; `DEBUG` may carry content. Failure detail is logged at `DEBUG` only.

### Dependencies

- `loguru` → `aodev-core`: single-process, low-ceremony sink management with `remove()` for
  deterministic reconfiguration, which the stdlib handler API makes verbose.
- `typer` → `aodev-server`: declared CLI convention for every Python component, with built-in
  env-var support, option validation and a test runner.

### Testing strategy

- Loop tests use local fake backend/store/memory/tool implementations plus `StubTool`, a fixed clock
  and a counting id generator. They assert the full event sequence, prompt composition, tool step,
  step limit, each failure reason, partial history, memory read-only behaviour and cancellation.
- Stub tests assert the reply contains every prompt message verbatim, the backend name, the memory
  query/limit, and the tool name/arguments, and that repeated calls are identical.
- Contract tests live with each implementation package and import only the protocol from core plus
  that package's implementation; they are parametrised so real implementations can be added later.
  This avoids cross-member test imports in `aodev-core`.
- Logging tests use `tmp_path`, call `setup_logging` twice to prove replacement and append, capture
  `stderr`, and run an import in a subprocess to prove no file or output appears.
- CLI tests use `typer.testing.CliRunner` with `env={}`, `input=` for chat and `tmp_path` log files,
  asserting stdout/stderr separation and exit codes 0, 1 and 2. Color assertions force color with
  `CliRunner(..., color=True)`, while pipeability tests leave color disabled and assert no ANSI
  escapes. Log-color tests pass `colorize=True` to `setup_logging` and assert the file sink stays
  plain.

## Risks / Trade-offs

- **Event and message shapes harden early** → They stay internal to Python until the API change, which
  will be written against them; changing them later is a spec delta, not a silent refactor.
- **Stubs drift from real component behaviour** → Protocol contract tests parametrised over
  implementations; real adapters must pass the same tests when added.
- **`frozen=True` is shallow for mapping arguments** → Documented convention; tool arguments are
  treated as immutable JSON-like data. Deep freezing can be added without changing the protocol.
- **Loguru's global logger leaks between tests** → `setup_logging` always calls `logger.remove()`;
  tests call it per test and use unique paths.
- **Content policy depends on developer discipline** → A test runs a turn with a distinctive prompt at
  `INFO` and asserts the text is absent from the file.
- **Memory failures are unspecified** → The stub cannot fail, so no failure reason is invented now;
  a later change can add `memory_error` with its own spec delta.
- **"Tool" collides with the `tools/` dev-tooling directory** → Names are qualified in prose; renaming
  the directory is a separate change.
- **Tool execution is sequential** → Correct and deterministic for the MVP; parallel execution is a
  later optimisation that does not change the event contract.

## Migration Plan

Greenfield: no data or API migration. Implement in dependency order (core → inference/store → server),
then wire the CLI. Rollback is reverting the commit; the only runtime artefact is the git-ignored
`logs/` directory.

## Open Questions

- Should the loop call `Memory.remember` after a turn, and who decides what is memorable? Deferred;
  the write operation exists in the protocol but is unused.
- Log rotation and retention for long-running deployments? Deferred; append-only is enough for now.
- Should the `tools/` dev-tooling directory be renamed to avoid the "tool" collision? Separate change.
