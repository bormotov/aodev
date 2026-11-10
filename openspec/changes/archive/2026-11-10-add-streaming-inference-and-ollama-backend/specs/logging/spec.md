# Spec Delta

## MODIFIED Requirements

### Requirement: The loop records each step of a turn

The loop MUST log, with the session identifier bound as context, the start and end of each turn, every
backend request and response with its step number, duration, finish reason and reported token counts,
every tool call and result, and every failure reason. Streamed text deltas MUST NOT produce one record
each at `INFO`; when logged at all they MUST be `DEBUG` records.

#### Scenario: Tool turn is traceable

- **WHEN** a turn performs a tool step and finishes
- **THEN** the log contains the session identifier, the backend step numbers and durations, the tool
  name, and the turn outcome
- **AND** no prompt or tool-argument text appears at `INFO` level

#### Scenario: Streamed step is traceable

- **WHEN** a step is served by a streamed completion
- **THEN** the log contains one request record and one response record for that step at `INFO`
- **AND** the response record carries the finish reason and token counts when reported
- **AND** it does not contain one record per text delta

#### Scenario: Failure kind is logged

- **WHEN** a turn fails because of a backend error
- **THEN** the failure record names the failure reason and the backend error kind
- **AND** it does not contain prompt or response text

## ADDED Requirements

### Requirement: Backend records identify the backend and model

Backend-related records at `INFO` MUST carry the backend identifier, the backend kind and the model
name when the backend has one, in addition to durations, token counts and outcomes. Prompt text,
response text and tool arguments MUST remain `DEBUG`-only. A resolved secret MUST never appear in a
record at any level.

#### Scenario: Streamed turn logs metadata

- **WHEN** a streamed turn completes at `INFO` level
- **THEN** the records contain the backend identifier, kind, model, duration and token counts
- **AND** they contain no prompt or response text

#### Scenario: Secret is never logged

- **WHEN** a backend resolves a secret from an environment variable
- **THEN** no record at any level contains the secret value

### Requirement: Configuration loading is traceable without leaking secrets

Startup MUST log which configuration source was used (the path or the built-in default) and each
resolved backend identifier and kind at `INFO`. It MUST NOT log resolved secret values, and a missing
secret variable MUST be reported by name only.

#### Scenario: Configuration source is logged

- **WHEN** a configuration file is loaded
- **THEN** the log names the file path and the backend identifiers it resolved
- **AND** no secret value appears

#### Scenario: Built-in default is logged

- **WHEN** no configuration file exists and the built-in default is used
- **THEN** the log says the built-in default was used
- **AND** it names the stub backend
