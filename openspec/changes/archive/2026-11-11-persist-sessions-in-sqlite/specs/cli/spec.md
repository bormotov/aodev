# Spec Delta

## MODIFIED Requirements

### Requirement: `aodev run` performs one turn

`aodev run PROMPT` SHALL create one session or continue an existing one, run one turn with the
prompt, and write only the reply text to stdout. Without `--session` a new session is created and its
id is printed to stderr. With `--session ID` (or `--last`) the turn continues that session using its
stored agent snapshot; `ID` may be a unique prefix. On a continued session `--backend` and
`--max-steps` apply to that run only, and `--system-prompt` is rejected with exit code 2. The reply
text MUST be written as the backend's text deltas arrive, without waiting for the whole completion.
When the turn fails it MUST write the reason and detail to stderr and exit with code 1.

#### Scenario: Successful single turn

- **WHEN** `aodev run "hello"` completes successfully
- **THEN** stdout contains the reply text
- **AND** the exit code is 0

#### Scenario: New session id is printed to stderr

- **WHEN** `aodev run "hello"` runs without `--session`
- **THEN** stderr contains the new session id

#### Scenario: Continue by full id

- **WHEN** `aodev run "hello" --session <id>` continues an existing session
- **THEN** the turn runs with the session's stored agent snapshot and history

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

### Requirement: `aodev chat` runs one turn per input line

`aodev chat` SHALL read lines from stdin until end of input or an empty line, run one turn per
non-empty line in a single session, and share history across those turns. Without `--session` a new
session is created; with `--session ID` or `--last` it continues an existing session using its stored
agent snapshot. Replies MUST be written to stdout as their text deltas arrive.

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
- **THEN** turns continue that session using its stored agent snapshot

### Requirement: Commands accept the documented options

Both `aodev run` and `aodev chat` SHALL accept `--system-prompt`, `--max-steps` (an integer of at
least 1), `--backend ID`, `--config PATH`, `--log-file`, `--log-level`, `--verbose`,
`--show-events`, `--session ID`, `--last`, `--title TEXT`, `--db PATH` and `--ephemeral`. `--backend`
selects a configured backend by its opaque identifier. `--config` names the backend configuration
file and overrides `AODEV_CONFIG`. `--db` sets the session database path and overrides `AODEV_DB` and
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

- **WHEN** `--config path/to/backends.toml` is supplied
- **THEN** backends are read from that file
- **AND** the default `./aodev.toml` and `AODEV_CONFIG` are ignored

### Requirement: The command uses the SQLite session store by default

Without further configuration, the command SHALL wire the loop with the stub inference backend, the
SQLite session store, the stub memory and the stub tool registry, so a run works offline and
identifies itself as a stub reply. `--ephemeral` selects the in-memory session store instead, which
leaves no database file behind. When a configuration file exists, the stub remains available as a
configured backend and is not required to be the default selection.

## ADDED Requirements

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
