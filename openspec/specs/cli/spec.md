# cli Specification

## Purpose

Defines the `aodev` command-line surface: a way to run a single agent turn or a line-oriented chat
against the composition root, with replies on stdout, colorized diagnostics on stderr and a fixed
color convention.

## Requirements

### Requirement: `aodev run` performs one turn

`aodev run PROMPT` SHALL create one session, run one turn with the prompt, and write only the reply
text to stdout. The reply text MUST be written as the backend's text deltas arrive, without waiting
for the whole completion. When the turn fails it MUST write the reason and detail to stderr and exit
with code 1.

#### Scenario: Successful single turn

- **WHEN** `aodev run "hello"` completes successfully
- **THEN** stdout contains the reply text
- **AND** the exit code is 0

#### Scenario: Failed single turn

- **WHEN** the turn ends with a failure event
- **THEN** stderr contains the failure reason and detail
- **AND** the exit code is 1

#### Scenario: Streaming reply

- **WHEN** the backend emits several text deltas for a turn
- **THEN** each delta is written to stdout as it arrives
- **AND** the concatenation of the written text equals the final reply

### Requirement: `aodev chat` runs one turn per input line

`aodev chat` SHALL read lines from stdin until end of input or an empty line, run one turn per
non-empty line in a single session, and share history across those turns. Replies MUST be written to
stdout as their text deltas arrive.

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

### Requirement: Commands accept the documented options

Both `aodev run` and `aodev chat` SHALL accept `--system-prompt`, `--max-steps` (an integer of at
least 1), `--backend ID`, `--config PATH`, `--log-file`, `--log-level`, `--verbose` and
`--show-events`. `--backend` selects a configured backend by its opaque identifier. `--config` names
the backend configuration file and overrides `AODEV_CONFIG`. Invalid values MUST produce the command
framework's usage error with exit code 2.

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

- **WHEN** `--config path/to/backends.toml` is supplied
- **THEN** backends are read from that file
- **AND** the default `./aodev.toml` and `AODEV_CONFIG` are ignored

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

### Requirement: The command uses the stub composition by default

Without further configuration, the command SHALL wire the loop with the stub inference backend, the
in-memory session store, the stub memory and the stub tool registry, so a run works offline and
identifies itself as a stub reply. When a configuration file exists, the stub remains available as a
configured backend and is not required to be the default selection.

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
- **THEN** the command lists the built-in stub backend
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
