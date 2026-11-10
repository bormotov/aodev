# cli Specification

## Purpose

Defines the `aodev` command-line surface: a way to run a single agent turn or a line-oriented chat
against the composition root, with replies on stdout, colorized diagnostics on stderr and a fixed
color convention.

## Requirements

### Requirement: `aodev run` performs one turn

`aodev run PROMPT` SHALL create one session, run one turn with the prompt, and write only the final
reply to stdout. When the turn fails it MUST write the reason and detail to stderr and exit with
code 1.

#### Scenario: Successful single turn

- **WHEN** `aodev run "hello"` completes successfully
- **THEN** stdout contains the final reply
- **AND** the exit code is 0

#### Scenario: Failed single turn

- **WHEN** the turn ends with a failure event
- **THEN** stderr contains the failure reason and detail
- **AND** the exit code is 1

### Requirement: `aodev chat` runs one turn per input line

`aodev chat` SHALL read lines from stdin until end of input or an empty line, run one turn per
non-empty line in a single session, and share history across those turns. Replies MUST go to stdout.

#### Scenario: Shared history

- **WHEN** two non-empty lines are entered
- **THEN** two turns run in the same session
- **AND** the second turn's prompt contains the first turn's exchange

#### Scenario: Empty line ends the session

- **WHEN** an empty line is read
- **THEN** no further turns run and the command exits with code 0

### Requirement: Commands accept the documented options

Both commands SHALL accept `--system-prompt`, `--max-steps` (an integer of at least 1),
`--backend-name`, `--log-file`, `--log-level`, `--verbose` and `--show-events`. Invalid values MUST
produce the command framework's usage error with exit code 2.

#### Scenario: Step limit validation

- **WHEN** `--max-steps 0` is supplied
- **THEN** the command exits with code 2
- **AND** no turn runs

#### Scenario: Event display

- **WHEN** `--show-events` is supplied
- **THEN** one line per turn event is written to stderr
- **AND** stdout still contains only the reply

### Requirement: stdout carries only replies

The commands MUST write only agent replies to stdout, without adding ANSI styling. Log output, event
display, warnings and failure details MUST go to stderr, so stdout can be piped to another program.

#### Scenario: Pipeable output

- **WHEN** a turn runs with logging and event display enabled
- **THEN** stdout contains only the unstyled reply text
- **AND** no log record, event line or ANSI escape appears on stdout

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
identifies itself as a stub reply.

#### Scenario: Default wiring

- **WHEN** `aodev run "hello"` runs with no backend configuration
- **THEN** the reply is produced by the stub inference backend
- **AND** the run requires no external service
