# CLI Delta

## MODIFIED Requirements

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

### Requirement: The command uses the SQLite session store by default

Without further configuration, the command SHALL wire the loop with the stub inference backend, the
SQLite session store, the stub memory and the deterministic `echo` tool, so a run works offline and
identifies itself as a stub reply. `--ephemeral` selects the in-memory session store instead, which
leaves no database file behind. When a configuration file exists, the stub remains available as a
configured backend and is not required to be the default selection. The normal CLI turn commands
SHALL also register the workspace tools when the effective configuration enables them.

#### Scenario: Default wiring

- **WHEN** `aodev run "hello"` runs with no backend configuration
- **THEN** the reply is produced by the stub inference backend
- **AND** the run requires no external service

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

## ADDED Requirements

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
