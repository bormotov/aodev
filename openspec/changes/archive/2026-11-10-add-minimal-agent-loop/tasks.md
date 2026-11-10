# Tasks

## 1. Dependencies and repository hygiene

- [x] 1.1 Add `loguru` to `aodev-core` and `typer` to `aodev-server` with `uv add --package`, then verify `uv sync` succeeds and `uv run python -c "import loguru, typer"` prints nothing.
- [x] 1.2 Add `logs/` to `.gitignore` and verify `git check-ignore -v logs/aodev.log` reports the new rule.

## 2. Domain model and protocols (`aodev-core`)

- [x] 2.1 Add the domain dataclasses (`Message`, `ToolCall`, `ToolSpec`, `ToolResult`, `Completion`, `CompletionRequest`, `AgentConfig`, `Session`, `MemoryRecord`) and the four-role type, then verify unit tests cover frozen/slots immutability, the four roles, and the `max_steps=8` default.
- [x] 2.2 Add `SessionNotFound` and `ToolNotFound`, the `InferenceBackend`, `SessionStore`, `Memory`, `Tool` and `ToolRegistry` protocols, and `Clock`/`IdGenerator` with `SystemClock` and `Uuid4IdGenerator`; verify unit tests assert a 32-character hex default id, a timezone-aware UTC default time, and that local fakes satisfy each protocol.
- [x] 2.3 Add the event dataclasses, `TurnFailureReason` and the `AgentEvent` union; verify unit tests construct every event type and assert the failure reasons are exactly `backend_error`, `tool_error`, `session_not_found` and `max_steps_exceeded`.

## 3. Core tools and logging (`aodev-core`)

- [x] 3.1 Implement `StubTool` and the in-memory `ToolRegistry` (`get`, `specs`), then verify tests cover lookup by name, listed specs, `ToolNotFound` for unknown names, and result text containing the tool name and received arguments.
- [x] 3.2 Implement `setup_logging(log_file, level, console)` with `logger.remove()`, parent-directory creation, append-mode file sink and an optional stderr sink; verify tests cover replacement on a second call, accumulation across calls, directory creation, silence on stdout, stderr only when console is enabled, absence of prompt text at `INFO`, and rejection of an invalid level.
- [x] 3.3 Document the logging convention in `AGENTS.md` (single setup owner in core, loguru, append mode, option-over-environment precedence, content policy) and verify the documented defaults match `setup_logging`'s defaults.

## 4. Agent loop (`aodev-core`)

- [x] 4.1 Implement prompt construction and the base turn algorithm (session load, user append, single memory recall with limit 3, backend call, assistant append, finish); verify tests assert the full event order, prompt composition (system prompt, one memory system message, history, user message), and multi-turn history growth.
- [x] 4.2 Implement tool-step execution and the `max_steps` bound; verify tests assert sequential execution of multiple calls, assistant plus tool messages in the next prompt, a second backend call, and `TurnFailed(max_steps_exceeded)` at the limit.
- [x] 4.3 Implement failure mapping and cancellation handling; verify tests assert `session_not_found`, `backend_error` with the user message retained, `tool_error`, `max_steps_exceeded`, propagation of `asyncio.CancelledError`, and that no memory write occurs during a successful turn.
- [x] 4.4 Add loop logging with the session and turn ids bound as context and inject clock/identifier dependencies; verify tests assert the log file contains session id, backend step numbers and durations, tool name and turn outcome at `INFO` without prompt text, and that a fixed clock/id generator yields identical ids and event order across two runs.

## 5. Inference stub (`aodev-inference`)

- [x] 5.1 Implement `StubInferenceBackend` with the documented reply format; verify tests assert the backend name, the message count, every `role: content` line verbatim, the no-inference statement, and identical replies for identical requests.
- [x] 5.2 Implement the `/tool <name> <rest>` directive and the post-tool reply; verify tests assert one call named `echo` with `{"raw": "hello world"}` and a normal text reply when the last message has role `tool`.
- [x] 5.3 Add protocol contract tests for `InferenceBackend`, parametrised over implementations, and verify they pass for `StubInferenceBackend` and are written so a real backend can be added to the parameter list.

## 6. Store stubs (`aodev-store`)

- [x] 6.1 Implement `InMemorySessionStore` (`create`, `get`, `append`, `SessionNotFound`) and `StubMemory` (one recall record containing query and limit, no-op `remember`); verify tests cover create/get round trip, ordered appends, unknown-session error, recall echo, and that `remember` writes nothing.
- [x] 6.2 Add protocol contract tests for `SessionStore` and `Memory`, parametrised over implementations, and verify they pass for the in-memory store and stub memory.

## 7. Server composition and CLI (`aodev-server`)

- [x] 7.1 Implement `wiring.py` to build the stub graph and create a session, then verify a test runs one turn through the wiring and receives a stub reply.
- [x] 7.2 Implement the Typer app and `aodev run` with the shared options, one-time logging setup, reply on stdout and failure on stderr; verify `CliRunner` tests assert exit 0 with a reply, exit 1 with reason and detail, exit 2 for `--max-steps 0`, and stdout purity with logging and `--show-events` enabled.
- [x] 7.3 Implement `aodev chat` reading stdin until EOF or a blank line in one session; verify `CliRunner` tests assert two lines share history, a blank line stops the session, EOF stops it, and the exit code is 0.
- [x] 7.4 Wire `AODEV_LOG_FILE`/`AODEV_LOG_LEVEL` and validate `--log-level` in a Typer callback; verify tests assert option-over-environment precedence, environment-over-default precedence, and exit code 2 for an invalid level.
- [x] 7.5 Register the `aodev` console script and verify `uv run aodev --help` and `uv run aodev run "hello"` work from the repository root.
- [x] 7.6 Document the Typer convention and `aodev` commands in `AGENTS.md`, and verify the documented commands match `aodev --help`.

## 8. Integration verification

- [x] 8.1 Run `just py-lint` and `just py-test` and verify both pass.
- [x] 8.2 Run `uv run aodev run "hello"` twice against one `--log-file` and verify stdout carries only the reply, the file accumulates both runs, and no prompt text appears at `INFO`.
- [x] 8.3 Verify package layering by checking that `aodev-core` imports no workspace package, web framework, DB driver or inference SDK, and that the declared dependency directions are unchanged.
- [x] 8.4 Verify `git status` shows only the expected Python packages, `AGENTS.md`, `.gitignore` and this change directory, with no changes under `api/`, `rs/` or `web/`.

## 9. CLI color

- [x] 9.1 Add color helpers and apply them to CLI presentation: replies stay default, service/event lines cyan, failure details red; verify `CliRunner` tests with color forced assert cyan events, red failures and unstyled stdout.
- [x] 9.2 Colorize the loguru console sink by level (`DEBUG`/`INFO` cyan, `WARNING` yellow, `ERROR`/`CRITICAL` red) while keeping the file sink plain; verify a verbose warning is yellow and the log file has no ANSI.
- [x] 9.3 Disable color for non-TTY streams and when `NO_COLOR` is set; verify piped stdout/stderr has no ANSI and output/exit codes are unchanged.
- [x] 9.4 Document the CLI and console-log color conventions in `AGENTS.md`; verify the documented palette matches the implementation and the documented commands still match `aodev --help`.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived specs and change status.
