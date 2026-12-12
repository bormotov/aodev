# cli Specification

## Purpose

Defines the `aodev` command-line surface: a way to run a single agent turn or a line-oriented chat
against the composition root, with replies on stdout, colorized diagnostics on stderr and a fixed
color convention.

## Requirements

### Requirement: `aodev run` performs one turn

`aodev run PROMPT` SHALL create one session or continue an existing one, run one turn with the prompt, and write only the reply text to stdout. Without `--session` a new session is created and its ID is printed to stderr. With `--session ID` (or `--last`) the turn continues that session using the current configuration of its referenced agent; `ID` may be a unique prefix. On a continued session `--backend` and `--max-steps` apply to that run only, and `--system-prompt` is rejected with exit code 2. The default maximum step count SHALL be 100 unless explicitly configured. The reply text MUST be written as the backend's text deltas arrive, without waiting for the whole completion. When the turn fails it MUST write the reason and detail to stderr and exit with code 1.

#### Scenario: Successful single turn

- **WHEN** `aodev run "hello"` completes successfully
- **THEN** stdout contains the reply text
- **AND** the exit code is 0

#### Scenario: New session ID is printed to stderr

- **WHEN** `aodev run "hello"` runs without `--session`
- **THEN** stderr contains the new session ID

#### Scenario: Continue by full ID

- **WHEN** `aodev run "hello" --session <id>` continues an existing session
- **THEN** the turn uses the current agent configuration and the session history

#### Scenario: Continue by unique prefix

- **WHEN** `aodev run "hello" --session <prefix>` names exactly one session
- **THEN** the turn continues that session

#### Scenario: Continue with --last

- **WHEN** `aodev run "hello" --last` selects the most recently updated session
- **THEN** the turn continues that session

#### Scenario: Continue rejects --system-prompt

- **WHEN** `aodev run "hello" --session <id> --system-prompt "x"` continues an existing session
- **THEN** the command exits with code 2 and no turn runs

#### Scenario: Failed single turn

- **WHEN** the turn ends with a failure event
- **THEN** stderr contains the failure reason and detail
- **AND** the exit code is 1

#### Scenario: Streaming reply

- **WHEN** the backend emits several text deltas for a turn
- **THEN** each delta is written to stdout as it arrives
- **AND** the concatenation of the written text equals the final reply

#### Scenario: Default maximum steps

- **WHEN** `aodev run` starts a turn without an explicit maximum step setting
- **THEN** the turn allows up to 100 backend calls

### Requirement: `aodev chat` runs one turn per input line

`aodev chat` SHALL read lines from stdin until end of input or an empty line, run one turn per non-empty line in a single session, and share history across those turns. Without `--session` a new session is created; with `--session ID` or `--last` it continues an existing session using the current configuration of its referenced agent. The default maximum step count SHALL be 100 unless explicitly configured. Replies MUST be written to stdout as their text deltas arrive.

#### Scenario: Shared history

- **WHEN** two non-empty lines are entered
- **THEN** two turns run in the same session
- **AND** the second turn's prompt contains the first turn's exchange

#### Scenario: Empty line ends the session

- **WHEN** an empty line is read
- **THEN** no further turns run and the command exits with code 0

#### Scenario: Streamed replies per line

- **WHEN** a line is submitted and the backend streams its reply
- **THEN** that turn's text appears on stdout before the next line is read

#### Scenario: Chat continues an existing session

- **WHEN** `aodev chat --session <id>` runs against an existing session
- **THEN** turns use the current agent configuration and the session's stored history

#### Scenario: Default maximum steps

- **WHEN** `aodev chat` starts a turn without an explicit maximum step setting
- **THEN** the turn allows up to 100 backend calls

### Requirement: Commands accept the documented options

Both `aodev run` and `aodev chat` SHALL accept `--system-prompt`, `--max-steps` (an integer of at
least 1), `--backend ID`, repeatable `--config PATH`, `--data-dir PATH`, `--log-file`, `--log-level`, `--verbose`,
`--show-events`, `--session ID`, `--last`, `--title TEXT`, `--db PATH` and `--ephemeral`. `--backend`
selects a configured backend by its opaque identifier. `--config` supplies explicit file layers in argument order. `--db` sets the session database path and overrides `AODEV_DB` and
`[storage] path`. `--ephemeral` selects the in-memory store instead of the SQLite store. Invalid
values MUST produce the command framework's usage error with exit code 2. `--session`, `--last` and
`--title` are mutually exclusive combinations as documented; `--system-prompt` is rejected with exit
code 2 when continuing a session.

#### Scenario: Step limit validation

- **WHEN** `--max-steps 0` is supplied
- **THEN** the command exits with code 2
- **AND** no turn runs

#### Scenario: Event display

- **WHEN** `--show-events` is supplied
- **THEN** one line per turn event is written to stderr
- **AND** `ModelDelta` events appear in the trace between `ModelRequested` and `ModelResponded`
- **AND** stdout still contains only the reply

#### Scenario: Backend selection

- **WHEN** `--backend ollama-local` names a configured backend
- **THEN** the turn runs against that backend
- **AND** an unknown identifier exits with code 2 before any turn runs

#### Scenario: Config path selection

- **WHEN** `--config first.toml --config second.toml` is supplied
- **THEN** both files are applied above the managed source in argument order
- **AND** an option set in both files takes the value from the second file

### Requirement: stdout carries only replies

The commands MUST write only agent reply text to stdout, without adding ANSI styling. Log output,
event display, warnings, progress, backend status and failure details MUST go to stderr, so stdout
can be piped to another program.

#### Scenario: Pipeable output

- **WHEN** a turn runs with logging and event display enabled
- **THEN** stdout contains only the unstyled reply text
- **AND** no log record, event line or ANSI escape appears on stdout

#### Scenario: Backend status stays off stdout

- **WHEN** `aodev backends check ID` reports a result
- **THEN** the result is written to stderr
- **AND** stdout stays empty

### Requirement: CLI output follows a fixed color convention

The commands MUST keep replies and any echoed user input in the terminal's default color. Service
lines written to stderr (event display, progress or status) MUST be cyan, warnings MUST be yellow and
errors or failure details MUST be red. The commands MUST NOT add ANSI styling to stdout.

Color MUST be applied only when the destination stream is an interactive terminal. When output is
redirected or piped, or when `NO_COLOR` is set, the commands MUST write plain text with no ANSI
escapes.

#### Scenario: Reply stays unstyled

- **WHEN** `aodev run "hello"` writes a reply to stdout
- **THEN** the reply contains no ANSI escape sequences
- **AND** stdout contains only the reply text

#### Scenario: Service lines are cyan

- **WHEN** `aodev run "hello" --show-events` writes event lines to an interactive stderr
- **THEN** each event line is cyan

#### Scenario: Failure is red

- **WHEN** a turn fails and the command writes the reason and detail to an interactive stderr
- **THEN** the failure line is red

#### Scenario: Warning is yellow

- **WHEN** a warning is written to stderr
- **THEN** the warning line is yellow

#### Scenario: Piped output stays plain

- **WHEN** stdout or stderr is redirected to a pipe
- **THEN** the output contains no ANSI escape sequences

### Requirement: The command uses the SQLite session store by default

Without further configuration, the command SHALL wire the loop with the stub inference backend, the
SQLite session store, SQLite memory and the deterministic `echo` tool, so a run works offline and
identifies itself as a stub reply. `--ephemeral` selects the in-memory session store and deterministic
stub memory, leaving no session or memory database file behind. When a configuration file exists,
the stub remains available as a configured backend and is not required to be the default selection. The normal CLI turn commands
SHALL also register the workspace tools when the effective configuration enables them. Regular CLI turns SHALL resolve
`memory.path` from the same configuration layers as the server.

#### Scenario: Default wiring

- **WHEN** `aodev run "hello"` runs with no backend configuration
- **THEN** the reply is produced by the stub inference backend
- **AND** the run requires no external service

#### Scenario: The session database is overridden

- **WHEN** `aodev run` or `aodev chat` selects a different session database in the same resolved data directory configuration
- **THEN** memory still uses the effective `memory.path`, falling back to `memory.db` in the resolved data directory when unset

#### Scenario: Ephemeral turns avoid the memory database

- **WHEN** `aodev run` or `aodev chat` runs with `--ephemeral`
- **THEN** it uses deterministic stub memory and leaves any persistent memory database untouched

#### Scenario: The CLI and server share a configured database

- **WHEN** a regular CLI turn and server startup resolve the same memory path from configuration
- **THEN** both use the entries at that location independently of their session database paths

### Requirement: `aodev backends list` lists configured backends

`aodev backends list` SHALL load the same configuration as the turn commands and write one line per
configured backend to stderr, naming its identifier and kind. It MUST NOT start a turn, contact a
backend or require a model. On invalid configuration it MUST exit with code 2 and a clear message.

#### Scenario: Listing backends

- **WHEN** the configuration declares a stub and an Ollama backend
- **THEN** the command lists both identifiers with their kinds
- **AND** the exit code is 0

#### Scenario: Listing with the default configuration

- **WHEN** no configuration file exists
- **THEN** the command lists the built-in stub, Ollama, llama.cpp and Apple Foundation Models entries
- **AND** the exit code is 0

### Requirement: `aodev backends check` reports backend readiness

`aodev backends check ID` SHALL run the selected backend's readiness check and write a human-readable
result to stderr. It MUST exit with code 0 when the backend reports ready and code 1 when it does not.
An unknown identifier MUST exit with code 2.

#### Scenario: Ready backend

- **WHEN** the selected backend reports ready
- **THEN** stderr contains a success detail
- **AND** the exit code is 0

#### Scenario: Unready backend

- **WHEN** the selected backend reports a failure such as a missing model
- **THEN** stderr contains the failure detail
- **AND** the exit code is 1

#### Scenario: Unknown identifier

- **WHEN** the identifier does not name a configured backend
- **THEN** the command exits with code 2
- **AND** no readiness check runs

#### Scenario: No default on a catalog backend

- **WHEN** a user checks an enabled catalog backend with no configured default
- **THEN** stderr explains that the check verifies the backend default and that an HTTP agent can select a catalog model
- **AND** stderr tells the operator to set `model` in that backend's configuration to check the default
- **AND** the exit code is 1

### Requirement: `backends check` can load the model

`aodev backends check ID --load` SHALL load the model for a `llamacpp` backend and report load time
and whether GPU offload is supported. Without `--load`, the model is never loaded. For backends that
do not load models, `--load` has no effect.

#### Scenario: Check with load for llamacpp

- **WHEN** `backends check ID --load` runs against a `llamacpp` backend
- **THEN** the model is loaded and load time is reported
- **AND** GPU offload support is reported
- **AND** the exit code is 0 when loading succeeds

#### Scenario: Check without load never loads

- **WHEN** `backends check ID` runs against a `llamacpp` backend
- **THEN** no model file is opened

### Requirement: Standalone runs explain how to supply a missing model

When a CLI turn fails with `model_required`, `aodev run` and `aodev chat` SHALL identify which backend configuration option can satisfy the requirement.

#### Scenario: A new standalone turn has no model

- **WHEN** a new `run` or `chat` session selects an enabled Ollama, Reflection, or OpenRouter backend without a default
- **THEN** the error tells the user to set `model` for that backend in the effective configuration

#### Scenario: A standalone llama.cpp turn lacks a source

- **WHEN** a standalone turn selects llama.cpp without either source option
- **THEN** the error tells the user to set `model_path` to a GGUF file or `model` to a Hugging Face model ID

### Requirement: `hf cache list` lists Hugging Face cache models

`aodev hf cache list` SHALL list models present in the Hugging Face Hub cache (model IDs, file sizes, paths), mirroring the output of the native `hf cache list` command. It MUST NOT start a turn, contact a backend, or require a model.

#### Scenario: Listing cached models

- **WHEN** `hf cache list` runs with cached Hugging Face models
- **THEN** stderr contains one line per cached model with model ID, size, and path
- **AND** the exit code is 0

#### Scenario: Empty cache

- **WHEN** `hf cache list` runs with no cached Hugging Face models
- **THEN** stderr contains an empty or informational message
- **AND** the exit code is 0

### Requirement: `aodev sessions list` lists stored sessions
`aodev sessions list` SHALL write a table of stored sessions to stdout: id, title, agent, message
count and last update, newest-updated first, with optional limit, agent filter and JSON output.

#### Scenario: List sessions

- **WHEN** `aodev sessions list` runs against a database with sessions
- **THEN** stdout contains one line per session with id, title, agent, message count and last update

#### Scenario: List with limit and agent filter

- **WHEN** `aodev sessions list --limit N --agent ID` is run
- **THEN** at most N sessions belonging to the agent are listed

#### Scenario: List as JSON

- **WHEN** `aodev sessions list --json` is run
- **THEN** stdout contains a JSON array mirroring the session summary fields

### Requirement: `aodev sessions show` displays a session's contents
`aodev sessions show ID` SHALL write the session header and its messages to stdout; long content is
truncated unless `--full`, and tool calls and tool results are summarised. JSON output is available
with `--json`.

#### Scenario: Show a session

- **WHEN** `aodev sessions show ID` is run
- **THEN** stdout contains the session header and its messages

#### Scenario: Show with full content

- **WHEN** `aodev sessions show ID --full` is run
- **THEN** long message content is not truncated

#### Scenario: Show unknown session

- **WHEN** `aodev sessions show ID` names an unknown or ambiguous session
- **THEN** the command exits with code 2

### Requirement: `aodev sessions rename` changes a session's title
`aodev sessions rename ID TITLE` SHALL set the session's title and exit with code 0.

#### Scenario: Rename a session

- **WHEN** `aodev sessions rename ID TITLE` is run
- **THEN** the session's title is TITLE and the exit code is 0

#### Scenario: Rename unknown session

- **WHEN** `aodev sessions rename ID TITLE` names an unknown or ambiguous session
- **THEN** the command exits with code 2

### Requirement: `aodev sessions delete` removes a session
`aodev sessions delete ID` SHALL ask for confirmation before deleting unless `--yes` is given, then
remove the session and its messages and exit with code 0.

#### Scenario: Delete with confirmation

- **WHEN** `aodev sessions delete ID` is run and confirmation is given
- **THEN** the session and its messages are removed and the exit code is 0

#### Scenario: Delete with --yes

- **WHEN** `aodev sessions delete ID --yes` is run
- **THEN** the session is removed without prompting and the exit code is 0

#### Scenario: Delete unknown session

- **WHEN** `aodev sessions delete ID` names an unknown or ambiguous session
- **THEN** the command exits with code 2

### Requirement: `aodev sessions export` writes a session to stdout or a file
`aodev sessions export ID [--format json|markdown] [-o FILE]` SHALL write the session in the
requested format to stdout by default, or to FILE when `-o` is given.

#### Scenario: Export as JSON to stdout

- **WHEN** `aodev sessions export ID --format json` is run
- **THEN** stdout contains a JSON rendering of the session

#### Scenario: Export as markdown to a file

- **WHEN** `aodev sessions export ID --format markdown -o FILE` is run
- **THEN** FILE contains a markdown rendering of the session

#### Scenario: Export unknown session

- **WHEN** `aodev sessions export ID` names an unknown or ambiguous session
- **THEN** the command exits with code 2

### Requirement: `aodev db info` reports database details
`aodev db info` SHALL write the database path, schema version, file size, session count and message
count to stdout and exit with code 0.

#### Scenario: Db info

- **WHEN** `aodev db info` is run
- **THEN** stdout contains the database path, schema version, file size, session count and message count
- **AND** the exit code is 0

### Requirement: Exit codes and stream separation
Commands exit 0 on success, 1 on runtime failure and 2 on usage error including an unknown or
ambiguous session reference. Data goes to stdout; diagnostics and the new session id go to stderr.

#### Scenario: Usage error exits 2

- **WHEN** a command is invoked with an unknown session reference
- **THEN** the command exits with code 2

#### Scenario: Diagnostics on stderr

- **WHEN** a command writes diagnostics or a new session id
- **THEN** they appear on stderr, not stdout

### Requirement: `aodev serve` starts the HTTP API server

`aodev serve` SHALL start the HTTP server and serve until interrupted. It SHALL accept `--host`, `--port`, repeatable `--config PATH`, `--data-dir PATH`, `--config-no-save`, `--db`, `--log-file`, `--log-level`, `--verbose` and `--conformance`. Values SHALL resolve through the managed configuration source order. The command SHALL work with no arguments. Invalid configuration, an unusable database or an unsafe bind MUST exit with code 2 before the server accepts requests.

#### Scenario: Server starts and answers
- **WHEN** `aodev serve` starts successfully
- **THEN** the API answers `getInfo` on the bound address
- **AND** the command runs until interrupted

#### Scenario: Option overrides the file
- **WHEN** `--port` is supplied and the file configures another port
- **THEN** the server binds the option's port

#### Scenario: Configuration failure exits 2
- **WHEN** a configuration source is invalid
- **THEN** the command exits with code 2
- **AND** no socket is bound

### Requirement: The server shares composition with the CLI
`aodev serve` SHALL use the same backend configuration, session store, tool registry, clock and identifier generation as `aodev run` and `aodev chat`, so a database written by one command is readable by the other.

#### Scenario: Shared database
- **WHEN** a session is created through the server and the database is inspected with `aodev sessions show`
- **THEN** the same session and its messages are returned

#### Scenario: Same backend configuration
- **WHEN** the configuration declares a backend and both the CLI and the server use it
- **THEN** both resolve the same backend identifier and kind

### Requirement: Conformance mode is self-contained
`aodev serve --conformance` SHALL use a temporary database, expose the contract's `conformance` backend, disable authentication, and refuse a non-loopback bind. It MUST leave no database file behind when it stops.

#### Scenario: Conformance mode starts
- **WHEN** `aodev serve --conformance` starts on loopback
- **THEN** the `conformance` backend is listed and usable without credentials
- **AND** no persistent database file is left after shutdown

#### Scenario: Conformance mode refuses a public bind
- **WHEN** `aodev serve --conformance` is asked to bind a non-loopback address
- **THEN** the command exits with code 2
- **AND** no socket is bound

### Requirement: Session inspection controls reasoning visibility
`sessions show` SHALL hide reasoning by default and reveal it with `--reasoning`. With `--full`, assistant messages SHALL display available generation metadata. JSON output SHALL represent typed parts and generation metadata.

#### Scenario: Explicit reasoning display
- **WHEN** a stored assistant message contains reasoning and the user selects `--reasoning`
- **THEN** reasoning is shown; without the flag it is hidden

### Requirement: Session exports preserve message parts
JSON export SHALL include typed parts and generation metadata; Markdown export SHALL include reasoning in a quoted block.

#### Scenario: Export reasoning
- **WHEN** a session with reasoning is exported to Markdown
- **THEN** reasoning appears in a quoted block

### Requirement: Token management
`aodev token` SHALL print the effective token to stdout; `--url` SHALL print its login URL and `--rotate` SHALL replace the persistent local token. Configuration and database selection SHALL match the server. Rotation of an environment-provided token SHALL fail with guidance to update that environment variable.

#### Scenario: Rotate local credential
- **WHEN** `aodev token --rotate` is run for a local token
- **THEN** a new token replaces the old one and is printed

### Requirement: Login URL on server startup
The server SHALL print a login URL containing the token in a URL fragment on startup and `aodev serve --open` SHALL open it in the browser. When authentication is disabled the URL SHALL contain no token.

#### Scenario: Open login URL
- **WHEN** `aodev serve --open` starts successfully
- **THEN** the browser opens the printed login URL

### Requirement: Apple backend readiness details

`aodev backends check ID` SHALL show the Apple backend's availability outcome and the reported
reason when unavailable.

#### Scenario: Apple Intelligence unavailable
- **WHEN** the Apple model is unavailable and the user checks its backend
- **THEN** the command reports the availability reason

### Requirement: Session views and exports expose message authors

Human-readable session views and Markdown exports SHALL identify the author of each message by a known label or by kind and id. JSON session views and exports SHALL include the author identity in each message and preserve its role and other existing fields.

#### Scenario: Inspect a tool result

- **WHEN** a user views a session that contains a tool result
- **THEN** the result identifies its author and the text view retains the reply-to-call reference

#### Scenario: Export authored history

- **WHEN** a user exports a session
- **THEN** JSON includes the author of each message and Markdown identifies each message's author

### Requirement: Config-consuming commands share bootstrap inputs

Product commands that consume application configuration SHALL accept repeatable `--config PATH` and `--data-dir PATH` and use the same resolver. Only regular `serve` SHALL save managed configuration. Conformance startup and CLI commands that consume settings for other purposes SHALL leave the managed configuration and backups untouched.

#### Scenario: Token and server select the same settings

- **WHEN** the operator supplies the same data directory and config layers to `serve` and `token`
- **THEN** both use the same database and token settings under the same environment
- **AND** token inspection leaves the managed configuration untouched

#### Scenario: Conformance startup

- **WHEN** `aodev serve --conformance` starts
- **THEN** the conformance backend and storage profile are used
- **AND** the managed configuration and backups remain untouched

### Requirement: Runnable commands share platform path resolution

Every product command that reads configuration or persistent state SHALL use the shared platform-aware directory resolver. This includes `run`, `chat`, `serve`, backend and session commands, token and database commands, and packaged or development launchers that start the server.

#### Scenario: CLI and server share defaults
- **WHEN** a CLI command and the server run for the same user without path overrides
- **THEN** they read the same managed configuration and persistent databases

#### Scenario: Launcher uses user defaults
- **WHEN** a launcher starts the server without a data path override
- **THEN** the server uses the same platform directories as a direct `aodev serve` invocation
