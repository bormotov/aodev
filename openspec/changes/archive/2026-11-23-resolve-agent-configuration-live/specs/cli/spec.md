# Spec Delta

## MODIFIED Requirements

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
