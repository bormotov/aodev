# Spec Delta

## MODIFIED Requirements

### Requirement: Normal log levels never contain prompt or tool content

Records at `INFO` and above MUST carry only identifiers, counts, step numbers, durations and
outcomes. Message content, prompts and tool arguments MUST appear only at `DEBUG` level.

#### Scenario: Prompt text stays out of info records

- **WHEN** a turn runs with a distinctive prompt at `INFO` level
- **THEN** the log file does not contain that prompt text
- **AND** it contains the session identifier and turn outcome instead

## ADDED Requirements

### Requirement: Backend records identify the backend, model and GPU offload

Backend-related records at `INFO` MUST carry the backend identifier, model file name, load time,
`n_ctx`, `n_gpu_layers`, GPU offload support, generation duration and tokens per second when the
backend reports them. Prompt text, response text and tool arguments MUST remain `DEBUG`-only. A
resolved secret MUST never appear in a record at any level. Native library output MUST NOT reach
stdout; it is suppressed by default and redirected to the log at `DEBUG` where the library allows.

#### Scenario: Streamed turn logs metadata

- **WHEN** a streamed turn completes at `INFO` level
- **THEN** the records contain the backend identifier, model file name, load time, `n_ctx`,
  `n_gpu_layers`, GPU offload support, duration and token counts
- **AND** they contain no prompt or response text

#### Scenario: Native library output is suppressed

- **WHEN** a native inference backend runs with `verbose` false
- **THEN** no native library output appears on stdout
- **AND** where the library allows, native output is redirected to the log at `DEBUG`
